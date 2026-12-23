"""A platform over HTTP, played: one small server that answers as Prometheus (its API and the PromQL the code writes, computed
from functions of the time) and as OpenSearch (its mappings, searches and aggregations, on documents in memory). The real
drivers (promagg, osagg) are connected to it, through real databases of Superset: what a first installation does on a large
platform is run whole, offline. `late`: seconds each answer takes; `refuse(path, body)`: an error (status, text) to answer."""
from __future__ import annotations

import datetime as dt
import fnmatch
import json
import math
import re
import statistics
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, unquote, urlparse

import played

UNIT = {"ms": 0.001, "s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800, "y": 31536000}
AGGS = {"sum": sum, "avg": statistics.fmean, "min": min, "max": max, "count": len, "group": lambda v: 1.0,
        "stddev": lambda v: statistics.pstdev(v)}
TOKEN = re.compile(r"""\s*(?:(?P<str>"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(?P<dur>\d+(?:ms|[smhdwy])(?:\d+[smhd])*)|(?P<num>\d+\.?\d*(?:e[+-]?\d+)?|\.\d+|NaN\b|[+-]?Inf\b)
|(?P<name>[a-zA-Z_:][\w:]*)|(?P<op>=~|!~|!=|==|>=|<=|[-+*/%^(){}\[\],:=<>@]))""", re.X)


def secs(text):
    return sum(float(n) * UNIT[u] for n, u in re.findall(r"(\d+)(ms|[smhdwy])", text))


class PromQL:
    """The PromQL the code and the dashboards of the tests write: selectors, *_over_time, rate, aggregations by / without, topk,
    quantiles of histograms, arithmetic and comparisons, `or`, label_replace, subqueries, offset."""

    def __init__(self, series, expr):
        self.series = series
        self.tokens = [(m.lastgroup, m.group(m.lastgroup)) for m in TOKEN.finditer(expr)]
        if "".join(t for _k, t in self.tokens) != re.sub(r"\s+(?=(?:[^\"']*[\"'][^\"']*[\"'])*[^\"']*$)", "", expr):
            raise ValueError(f"parse error in {expr!r}")
        self.i = 0
        self.tree = self.level(0)
        if self.i < len(self.tokens):
            raise ValueError(f"parse error: unexpected {self.tokens[self.i][1]!r}")

    def peek(self):
        return self.tokens[self.i][1] if self.i < len(self.tokens) else None

    def take(self, want=None):
        if self.i >= len(self.tokens) or (want and self.tokens[self.i][1] != want):
            raise ValueError(f"parse error: {want or 'more'} expected at {self.peek()!r}")
        self.i += 1
        return self.tokens[self.i - 1]

    ORDER = (("or",), ("and", "unless"), ("==", "!=", ">", "<", ">=", "<="), ("+", "-"), ("*", "/", "%"), ("^",))

    def level(self, n):
        if n == len(self.ORDER):
            return self.unary()
        left = self.level(n + 1)
        while self.peek() in self.ORDER[n]:
            op, flag = self.take()[1], False
            if self.peek() == "bool":
                flag = bool(self.take())
            match = None
            if self.peek() in ("on", "ignoring"):
                match = (self.take()[1], self.names())
                if self.peek() in ("group_left", "group_right"):
                    self.take()
                    if self.peek() == "(":
                        self.names()
            left = ("bin", op, flag, match, left, self.level(n + 1))
        return left

    def unary(self):
        if self.peek() == "-":
            self.take()
            return ("bin", "*", False, None, ("num", -1.0), self.unary())
        return self.after(self.atom())

    def after(self, node):
        while self.peek() in ("[", "offset", "@"):
            what = self.take()[1]
            if what == "[":
                w = secs(self.take()[1])
                step = None
                if self.peek() == ":":
                    self.take()
                    step = secs(self.take()[1]) if self.peek() != "]" else 60
                self.take("]")
                node = ("range", node, w, step)
            elif what == "offset":
                node = ("offset", node, secs(self.take()[1]))
            else:
                node = ("at", node, float(self.take()[1]))
        return node

    def names(self):
        self.take("(")
        out = []
        while self.peek() != ")":
            if self.peek() == ",":
                self.take()
                continue
            out.append(self.take()[1])
        self.take(")")
        return out

    def atom(self):
        kind, text = self.take()
        if text == "(":
            node = self.level(0)
            self.take(")")
            return node
        if kind == "num":
            return ("num", float(text))
        if kind == "str":
            return ("str", json.loads('"' + text[1:-1].replace('\\"', '"').replace('"', '\\"') + '"') if "\\" not in text else text[1:-1].replace("\\\\", "\\"))
        if text == "{":
            self.i -= 1
            return ("select", self.matchers(None))
        if kind != "name":
            raise ValueError(f"parse error at {text!r}")
        if self.peek() in ("by", "without") or (self.peek() == "(" and text in (*AGGS, "topk", "bottomk", "quantile", "count_values")):
            how = (self.take()[1], self.names()) if self.peek() in ("by", "without") else None
            args = self.args()
            if self.peek() in ("by", "without"):
                how = (self.take()[1], self.names())
            return ("agg", text, how, args)
        if self.peek() == "(":
            return ("call", text, self.args())
        return ("select", self.matchers(text))

    def args(self):
        self.take("(")
        out = []
        while self.peek() != ")":
            if self.peek() == ",":
                self.take()
                continue
            out.append(self.level(0))
        self.take(")")
        return out

    def matchers(self, name):
        out = [("__name__", "=", name)] if name else []
        if self.peek() == "{":
            self.take()
            while self.peek() != "}":
                if self.peek() == ",":
                    self.take()
                    continue
                label, op = self.take()[1], self.take()[1]
                out.append((label, op, self.atom()[1]))
            self.take("}")
        return out

    # ---- values
    def at(self, t):
        got = self.value(self.tree, t)
        return [({}, got)] if isinstance(got, float) else got

    def points(self, node, t):
        """[(labels, [(time, value)])] of a range: the samples a minute apart, or the subquery's steps."""
        _r, inner, w, step = node
        while inner[0] == "offset":
            inner, t = inner[1], t - inner[2]
        if step is None:
            n = max(2, min(12, int(w // 60)))
            return [(ls, [(x, v) for x in (t - w + w * i / n for i in range(n + 1)) if (v := fn(x)) is not None], fn) for ls, fn in self.series(inner[1])]
        kept = {}
        x = t - w + step
        while x <= t + 1e-6:
            for ls, v in self.value(inner, x):
                kept.setdefault(tuple(sorted(ls.items())), []).append((x, v))
            x += step
        return [(dict(k), pts, None) for k, pts in kept.items()]

    def value(self, node, t):
        kind = node[0]
        if kind == "num":
            return node[1]
        if kind == "select":
            return [(ls, v) for ls, fn in self.series(node[1]) if (v := fn(t)) is not None]
        if kind == "offset":
            return self.value(node[1], t - node[2])
        if kind == "at":
            return self.value(node[1], node[2])
        if kind == "bin":
            return self.binary(node, t)
        if kind == "agg":
            return self.aggregate(node, t)
        if kind == "call":
            return self.call(node[1], node[2], t)
        raise ValueError(f"expected an instant vector, got {kind}")

    def aggregate(self, node, t):
        _k, fn, how, args = node
        rows = self.value(args[-1], t)
        groups = {}
        for ls, v in rows:
            key = {k: x for k, x in ls.items() if (k in how[1] if how[0] == "by" else k not in how[1] and k != "__name__")} if how else {}
            groups.setdefault(tuple(sorted(key.items())), []).append((ls, v))
        out = []
        for key, some in groups.items():
            if fn in ("topk", "bottomk"):
                out += sorted(some, key=lambda x: x[1], reverse=fn == "topk")[:int(self.value(args[0], t))]
            elif fn == "quantile":
                vs = sorted(v for _l, v in some)
                out.append((dict(key), vs[min(len(vs) - 1, int(self.value(args[0], t) * len(vs)))]))
            else:
                out.append((dict(key), float(AGGS[fn]([v for _l, v in some]))))
        return out

    def call(self, fn, args, t):
        bare = lambda ls: {k: v for k, v in ls.items() if k != "__name__"}  # noqa: E731
        if fn in ("time", "scalar", "vector"):
            if fn == "time":
                return float(t)
            got = self.value(args[0], t)
            return [({}, got)] if fn == "vector" else (got[0][1] if len(got) == 1 else math.nan)
        if fn in ("rate", "irate", "increase", "delta", "deriv", "changes", "resets", "present_over_time") or fn.endswith("_over_time"):
            rng = next(a for a in args if a[0] == "range")
            out = []
            for ls, pts, _f in self.points(rng, t):
                vs = [v for _x, v in pts]
                if len(vs) < (2 if fn in ("rate", "irate", "increase", "delta", "deriv") else 1):
                    continue
                up = sum(b - a if b >= a else b for a, b in zip(vs, vs[1:]))
                held = pts[-1][0] - pts[0][0] or 1
                v = {"rate": up / held, "irate": up / held, "increase": up / held * rng[2], "delta": vs[-1] - vs[0], "deriv": (vs[-1] - vs[0]) / held, "changes": sum(a != b for a, b in zip(vs, vs[1:])),
                     "resets": sum(b < a for a, b in zip(vs, vs[1:])), "avg_over_time": statistics.fmean(vs), "max_over_time": max(vs), "min_over_time": min(vs), "sum_over_time": sum(vs),
                     "count_over_time": len(vs), "last_over_time": vs[-1], "present_over_time": 1, "stddev_over_time": statistics.pstdev(vs)}.get(fn)
                if fn == "quantile_over_time":
                    v = sorted(vs)[min(len(vs) - 1, int(args[0][1] * len(vs)))]
                if v is None:
                    raise ValueError(f"unknown function {fn}")
                out.append((ls if fn == "last_over_time" else bare(ls), float(v)))
            return out
        if fn == "histogram_quantile":
            q, groups, out = self.value(args[0], t), {}, []
            for ls, v in self.value(args[1], t):
                groups.setdefault(tuple(sorted((k, x) for k, x in ls.items() if k not in ("le", "__name__"))), []).append((float(ls["le"].replace("+Inf", "inf")), v))
            for key, bs in groups.items():
                bs.sort()
                total, low, before = bs[-1][1], 0.0, 0.0
                for le, v in bs:
                    if v >= q * total and total:
                        out.append((dict(key), low if le == math.inf else low + (le - low) * ((q * total - before) / (v - before or 1))))
                        break
                    low, before = le, v
            return out
        if fn == "label_replace":
            _v, dst, repl, src, rx = args[0], *(a[1] for a in args[1:])
            out = []
            for ls, v in self.value(args[0], t):
                m = re.fullmatch(rx, ls.get(src, ""))
                new = re.sub(r"\$(\d)", lambda x, m=m: m.group(int(x.group(1))), repl) if m else None
                out.append(({**ls, dst: new} if m and new else {k: x for k, x in ls.items() if not (m and k == dst)}, v))
            return out
        if fn == "absent":
            return [] if self.value(args[0], t) else [({}, 1.0)]
        one = {"abs": abs, "ceil": math.ceil, "floor": math.floor, "round": round, "sort": None, "sort_desc": None, "clamp_min": lambda v: max(v, args[1][1]), "clamp_max": lambda v: min(v, args[1][1])}
        if fn not in one:
            raise ValueError(f"unknown function {fn}")
        rows = self.value(args[0], t)
        return sorted(rows, key=lambda x: x[1], reverse=fn == "sort_desc") if one[fn] is None else [(bare(ls), float(one[fn](v))) for ls, v in rows]

    @staticmethod
    def math(op, a, b):
        if op in ("/", "%") and b == 0:
            return math.nan if a == 0 or op == "%" else math.inf
        return {"+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b, "/": lambda: a / b, "%": lambda: a % b, "^": lambda: a ** b, ">": lambda: a > b, "<": lambda: a < b,
                ">=": lambda: a >= b, "<=": lambda: a <= b, "==": lambda: a == b, "!=": lambda: a != b}[op]()

    def binary(self, node, t):
        _b, op, flag, match, l, r = node
        a, b = self.value(l, t), self.value(r, t)
        test = op in self.ORDER[2]
        if isinstance(a, float) and isinstance(b, float):
            return float(self.math(op, a, b))
        if isinstance(a, float) or isinstance(b, float):
            out = []
            for ls, v in (b if isinstance(a, float) else a):
                got = self.math(op, a, v) if isinstance(a, float) else self.math(op, v, b)
                if test and not flag:
                    if got:
                        out.append((ls, v))
                else:
                    out.append(({k: x for k, x in ls.items() if k != "__name__"}, float(got)))
            return out
        key = (lambda ls: tuple(sorted((k, x) for k, x in ls.items() if k != "__name__" and (match is None or (k in match[1]) == (match[0] == "on")))))
        right = {key(ls): v for ls, v in b}
        if op == "or":
            have = {key(ls) for ls, _v in a}
            return a + [(ls, v) for ls, v in b if key(ls) not in have]
        if op in ("and", "unless"):
            return [(ls, v) for ls, v in a if (key(ls) in right) == (op == "and")]
        out = []
        for ls, v in a:
            if key(ls) in right:
                got = self.math(op, v, right[key(ls)])
                if test and not flag:
                    if got:
                        out.append((ls, v))
                else:
                    out.append(({k: x for k, x in ls.items() if k != "__name__"}, float(got)))
        return out


class Metrics:
    """{name: {"type", "help", "unit", "series": [labels], "at": f(labels, time)}}; the names of a big platform cost nothing until read."""

    def __init__(self, held):
        self.held = held

    def select(self, matchers):
        name = next((v for k, op, v in matchers if k == "__name__" and op == "="), None)
        rx = [(k, op, re.compile(v) if "~" in op else v) for k, op, v in matchers]

        def fits(op, v, have):
            return (bool(v.fullmatch(have)) if "~" in op else have == v) != op.startswith("!")

        def ok(ls):
            return all(fits(op, v, ls.get(k, "")) for k, op, v in rx)

        listed = next((v for k, op, v in matchers if k == "__name__" and op == "=~" and re.fullmatch(r"[\w:|]+", v)), None)
        some = [name] if name else [n for n in listed.split("|") if n in self.held] if listed else [
            n for n in self.held if all(fits(op, v, n) for k, op, v in rx if k == "__name__")]
        out = []
        for n in some:
            m = self.held.get(n)
            for ls in (m or {}).get("series") or []:
                full = {"__name__": n, **ls}
                if ok(full):
                    out.append((full, lambda t, f=m["at"], ls=ls: f(ls, t)))
        return out


class Platform:
    def __init__(self, metrics=None, indices=None, mappings=None, late=0.0, refuse=None):
        self.metrics, self.indices, self.mappings = Metrics(metrics or {}), indices or {}, mappings or {}
        self.late, self.refuse, self.asked = late, refuse, []
        self.search = played.OpenSearch(self.indices)
        platform = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def answer(self):
                n = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(n) if n else b""
                if self.headers.get("Content-Encoding") == "gzip":
                    import gzip

                    raw = gzip.decompress(raw)
                url = urlparse(self.path)
                status, body = platform.handle(self.command, unquote(url.path), parse_qsl(url.query), raw)
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)

            do_GET = do_POST = do_DELETE = do_HEAD = answer

        class Server(ThreadingHTTPServer):
            daemon_threads, request_queue_size = True, 128

        self.server = Server(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    # ---- requests
    def handle(self, method, path, query, raw):
        self.asked.append((method, path))
        if self.late:
            time.sleep(self.late)
        said = self.refuse(path, raw.decode("utf-8", "replace")) if self.refuse else None
        if said:
            return said[0], {"status": "error", "error": said[1]}
        try:
            return self.prometheus(path, query + parse_qsl(raw.decode())) if path.startswith("/api/v1/") else self.opensearch(method, path, dict(query), json.loads(raw) if raw else {})
        except (ValueError, KeyError, AssertionError) as ex:
            return 400, {"status": "error", "error": f"{type(ex).__name__}: {ex}"}

    @staticmethod
    def _time(text):
        try:
            return float(text)
        except ValueError:
            return dt.datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()

    def prometheus(self, path, fields):
        one = dict(fields)
        good = lambda data: (200, {"status": "success", "data": data})  # noqa: E731
        held = self.metrics.held
        text = lambda v: "+Inf" if v == math.inf else "NaN" if v != v else repr(v)  # noqa: E731
        if path == "/api/v1/query":
            t = self._time(one["time"])
            got = PromQL(self.metrics.select, one["query"])
            if got.tree[0] == "range":                                               # the samples themselves
                return good({"resultType": "matrix", "result": [{"metric": ls, "values": [[x, text(v)] for x, v in pts]} for ls, pts, _f in got.points(got.tree, t)]})
            return good({"resultType": "vector", "result": [{"metric": ls, "value": [t, text(v)]} for ls, v in got.at(t)]})
        if path == "/api/v1/query_range":
            a, b, step = self._time(one["start"]), self._time(one["end"]), float(one["step"]) if re.fullmatch(r"[\d.]+", one["step"]) else secs(one["step"])
            q, rows = PromQL(self.metrics.select, one["query"]), {}
            for i in range(int((b - a) // step) + 1):
                for ls, v in q.at(a + i * step):
                    rows.setdefault(tuple(sorted(ls.items())), []).append([a + i * step, text(v)])
            return good({"resultType": "matrix", "result": [{"metric": dict(k), "values": v} for k, v in rows.items()]})
        match = [PromQL(self.metrics.select, v).tree[1] for k, v in fields if k == "match[]"]
        some = lambda: [ls for m in match for ls, _f in self.metrics.select(m)]  # noqa: E731
        most = int(one.get("limit") or 0) or None
        if path == "/api/v1/metadata":
            return good({n: [{k: m.get(k) or "" for k in ("type", "help", "unit")}] for n, m in held.items() if m.get("type") and one.get("metric", n) == n})
        if path == "/api/v1/labels":
            return good(sorted({k for ls in some() for k in ls}))
        if path == "/api/v1/series":
            return good(some()[:most])
        if path == "/api/v1/status/buildinfo":
            return good({"version": "3.1.0"})
        m = re.fullmatch(r"/api/v1/label/(.+)/values", path)
        if m:
            if m.group(1) == "__name__" and not match:
                return good(sorted(held))
            rows = some() if match else [ls for x in held.values() for ls in x.get("series") or []]
            return good(sorted({ls[m.group(1)] for ls in rows if ls.get(m.group(1))})[:most])
        return 404, {"status": "error", "error": "not found"}

    def _named(self, target):
        return [n for n in {**self.indices, **self.mappings} if any(fnmatch.fnmatchcase(n, p) for p in target.split(","))]

    def opensearch(self, method, path, query, body):
        if path == "/":
            return 200, {"version": {"number": "2.19.0", "distribution": "opensearch"}}
        if path.startswith("/_resolve/index/"):
            return 200, {"indices": [{"name": n, "attributes": ["open"]} for n in self._named(path.rsplit("/", 1)[1])], "aliases": [], "data_streams": []}
        if path.endswith("/_mapping"):
            return 200, {n: {"mappings": {"properties": self.mappings.get(n) or self.mappings.get(re.sub(r"[-_.]\d[\d.-]*$", "", n)) or self.guess(self.indices.get(n) or [])}} for n in self._named(path.split("/")[1])}
        if path.endswith("/_search"):
            target = path.split("/")[1]
            if not self._named(target) and "*" not in target:
                return 404, {"error": {"type": "index_not_found_exception", "reason": f"no such index [{target}]"}, "status": 404}
            res = self.search.search(target, body)
            docs = [(n, d) for n in self._named(target) for d in self.indices.get(n) or [] if played.matches(body.get("query") or {"match_all": {}}, d)]
            for s in reversed(body.get("sort") or []):
                (f, how), = s.items() if isinstance(s, dict) else [(s, "asc")]
                docs.sort(key=lambda x, f=f: str(played._get(x[1], f) or ""), reverse=(how.get("order") if isinstance(how, dict) else how) == "desc")
            size = body.get("size", 10)
            res["hits"]["hits"] = [{"_index": n, "_id": str(i), "_source": d, "fields": {k: [v] for k, v in d.items()}, "sort": [i]} for i, (n, d) in enumerate(docs[:size])]
            return 200, {"took": 1, "timed_out": False, "_shards": {"total": 1, "successful": 1, "failed": 0}, **res}
        if path == "/_cluster/settings":
            return 200, {"defaults": {"search.max_buckets": "65535"}}
        return 404, {"error": {"type": "not_played", "reason": f"{method} {path}"}, "status": 404}

    @staticmethod
    def guess(docs):
        out = {}
        for d in docs[:50]:
            for k, v in d.items():
                out.setdefault(k, {"type": "boolean"} if isinstance(v, bool) else {"type": "long"} if isinstance(v, int) else {"type": "double"} if isinstance(v, float) else
                               {"type": "date"} if re.match(r"\d{4}-\d\d-\d\dT", str(v)) else {"type": "keyword"})
        return out

    # ---- its two databases in Superset
    def databases(self, prefix="played"):
        from superset.extensions import db
        from superset.models.core import Database

        made = []
        for name, uri in ((f"{prefix}-metrics", f"promagg://127.0.0.1:{self.port}/"), (f"{prefix}-logs", f"osagg://127.0.0.1:{self.port}/")):
            one = db.session.query(Database).filter_by(database_name=name).first() or Database(database_name=name)
            one.set_sqlalchemy_uri(uri)
            one.expose_in_sqllab = True
            db.session.add(one)
            made.append(one)
        db.session.commit()
        return [d.id for d in made]
