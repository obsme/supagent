"""(0.19.1) What the question asks for and the form has no word for, worked out by the program: so many per name on average, a rate at its peak, the records older than so long, what is
left of a capacity, how close it is to its limit. The data were there; the answer was the nearest figure, with "was not calculated" at best.

One place, just before the figures are read, whatever found them: the LLM, a figure of the team, the answer before. The form of the LLM stays as short as it was."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import replace
from typing import Any

from superset.extensions import db

from supagent.knowledge.words import norm
from supagent.light import asking, finder, form, kpis, ops, proof, several
from supagent.light import measures as M
from supagent.light.window import Window, only_now

_EACH = re.compile(r"\b(?:per|by|for each|for every|each|every|par|pour chaque|chaque)\s+(?:the\s+|l[ea]s?\s+)?([a-z][\w-]+)(?=(?:\s+([a-z][\w-]+))?)")
_A_TIME = {"second", "seconde", "minute", "hour", "heure", "day", "jour", "week", "semaine", "month", "mois", "year", "an"}
_LEFT = re.compile(r"\b(?:left|remain(?:s|ing)?|(?:still )?(?:free|available)|unused|spare|reste\w*|restant\w*|disponibles?|libres?)\b")
_ENOUGH = re.compile(r"\b(?:ok|okay|fine|enough|alright|good|assez|suffisan\w*|suffi\w*|ca va)\b")      # of what is used and what there is: is it near the end?
_HOW_FULL = re.compile(r"\bhow (?:full|busy|loaded|saturated)\b|\btaux (?:d'occupation|d'utilisation|de remplissage)\b|\b(?:occupancy|utili[sz]ation)\b")
_NEAR = re.compile(r"\bout of\b|\b(?:run|runs|ran|running|went) (?:out|low|short) of\b|\ba court d|\b(?:close|closest|near|nearest|nearly|almost|approach\w*|proches?|presque|pres)\b.{0,30}\b(?:limite?s?|max(?:imum)?|capacit\w*|full|quotas?|plafond|plein\w*|satur\w*)\b")


def _card(ident: Any) -> tuple[Any, asking.Card | None]:
    """The object that is read, and its source."""
    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    head = db.session.query(KObject).filter_by(source_id=o.source_id, kind="index", name=o.parent).first() if o is not None and o.kind == "field" else o
    return o, asking.card_of(head) if head is not None else None


def _only(t: Any) -> tuple[int, list[str], dict[str, Any]] | None:
    """The one figure that is asked, when nothing else is: no second one, no other date, no line for each hour, no operation."""
    p = t.plan
    if t.cards or len(t.measures) != 1 or p is not None and (p.asks or p.formulas or p.share or str(p.by)[:1] == "@"):
        return None
    ident, by, how = t.measures[0]
    return int(ident), list(by or []), dict(M.form_of(how))


def _name(t: Any, how: dict[str, Any], said: str = "") -> str:
    """What the figure is called, without the words of the calculation."""
    name = str((t.plan.names[0] if t.plan is not None and t.plan.names else "") or how.get("called") or "")
    for x in said.split():
        name = re.sub(rf"(?<!\w){re.escape(x)}(?!\w)", " ", name, flags=re.I)
    return " ".join(name.split())


def _planned(t: Any, q: str, plan: several.Plan, measures: list[Any]) -> None:
    old = t.plan
    plan.other, plan.even = (old.other, old.even) if old is not None else (None, True)
    t.plan, t.measures, t.said, t.question = plan, measures, ", ".join(plan.names), t.question or q


def _nouns(m: re.Match[str]) -> list[str]:
    """"per robot yesterday": robot; "per error category": both words, when a field is named by both."""
    two = [f"{m.group(1)} {m.group(2)}"] if m.group(2) else []
    return [*(w for w in two if finder.stem(m.group(2)) in _FIELD_WORDS), m.group(1)]


_FIELD_WORDS = {finder.stem(w) for w in "category type name class code level team line region zone provider job".split()}


def _per_name(t: Any, q: str, french: bool) -> bool:
    """"Failed jobs per server on average": all of them over the servers there are, those that had none too. One number, no list of servers; "by region" too: one for each region."""
    text, one = norm(q), _only(t)
    if one is None or (m := proof.on_average(text)) is None:
        return False
    ident, by, how = one
    o, card = _card(ident)
    if card is None or card.kind != "index" or how.get("agg") not in (None, "count", "sum") or how.get("part"):
        return False
    held = [next(((x.group(0).startswith("by "), w, f) for w in _nouns(x) if (f := asking.naming(w, card) or asking.split_in(f"by {w}", card))), None) for x in _EACH.finditer(text) if x.group(1) not in _A_TIME]
    some = sorted((x for x in held if x is not None), key=lambda x: x[0])      # ("per server by region": over the servers, a line for each region)
    if not some or any(x is None for x in held):               # ("per operator", and no field names the operators: said, not another average)
        return False
    _by_word, noun, field = some[0]
    split = next((f for _b, _w, f in some if f != field), "")
    if field in card.keys or field not in card.idents or by and by[0] not in (field, split):
        return False
    of_all = [c for c in how.get("only") or [] if not kpis.is_state(c)]
    name = re.sub(rf"\s*\b(?:number of|nombre de|(?:per|by|each|par|chaque)\s+{re.escape(noun)})(?!\w)", " ", _name(t, how, m), flags=re.I).strip() or ("enregistrements" if french else "records")
    whole = noun if noun.endswith(("s", "x")) else f"{noun}s"
    rows = [split] if split else []
    plan = several.Plan([name, whole], split, [(f"{name} {'par' if french else 'per'} {noun}", "A / B")], french=french)
    _planned(t, q, plan, [(ident, rows, {**{k: v for k, v in how.items() if k != "called"}, "agg": how.get("agg") or "count"}), (card.idents[field], rows, {"agg": "distinct", "only": of_all, "part": []})])
    return True


def _of_each_record(t: Any, q: str) -> None:
    """"Average number of items per order", of the orders: over all of them, and no list of 40 orders with 3 items each. (The LLM splits it by ORDER_ID.)"""
    one = _only(t)
    if one is None or not one[1] or one[2].get("agg") != "avg" or proof.on_average(norm(q)) is None:
        return
    ident, by, how = one
    _o, card = _card(ident)
    if card is not None and card.kind == "index" and by[0] in card.keys:      # (known by its number of values: SERVER_ID, of servers that come back, is none)
        t.measures = [(ident, by[1:], how)]
        if t.plan is not None:
            t.plan.by, t.plan.top = (by[1] if by[1:] else ""), 0


def _rate(t: Any, q: str, french: bool) -> bool:
    """"Requests per second at the peak": the fullest minute (light.ops.at_peak). A counter says its own rate."""
    one = _only(t)
    if one is None or one[1] or (m := proof.a_rate(norm(q))) is None or t.plan is not None and t.plan.other is not None:
        return False
    ident, _by, how = one
    o, card = _card(ident)
    if card is None or how.get("agg") not in (None, "count") or how.get("part"):
        return False
    if card.kind == "metric":
        if card.metric_type != "counter" or not re.search(r"second|[rqt]ps", m):
            return False
        t.measures = [(ident, [], {**how, "agg": "per_second"})]
        return True
    if o is None or o.kind != "index":
        return False
    _planned(t, q, several.Plan([_name(t, how, m) or ("enregistrements" if french else "records")], asks="at_peak", french=french), [(ident, [], {**how, "agg": "count"})])
    return True


def _capacity(t: Any, q: str, now: dt.datetime, french: bool) -> bool:
    """"How many are left?", "which one is close to its limit?": of what is used and of what there is, two levels that the source holds under names that go together."""
    from supagent.light import window as W
    from supagent.models import KObject

    text = norm(q)
    left, near = _LEFT.search(text), _NEAR.search(text)
    enough = not left and not near and _ENOUGH.search(text) is not None
    near = near or enough or asking.meant_limit(q, "%") is not None or _HOW_FULL.search(text)      # ("is POOL_3 full?", "are the pools saturated?": the same two levels)
    if not (left or near) or t.cards or not t.measures or t.plan is not None and (t.plan.asks or t.plan.other or str(t.plan.by)[:1] == "@"):
        return False
    some = [(int(i), list(by or []), dict(M.form_of(how)), db.session.get(KObject, int(i))) for i, by, how in t.measures]
    if any(o is None or o.kind != "metric" or o.metric_type != "gauge" or how.get("resource") or how.get("part") for _i, _by, how, o in some):
        return False
    pair = next(((x, there) for x in some if (there := ops.capacity_of(x[3])) is not None), None)
    if pair is None or any(x[3].name not in (pair[0][3].name, pair[1].name) for x in some):      # (by its name: the same metric is in two databases)
        return False
    (ident, by, how, o), there = pair
    if near:
        own, its = (list(c.fields) if (c := asking.card_of(x)) is not None else [] for x in (o, there))
        labels = [x for x in own if x in its]
        by = [x for x in by if x in labels] or labels[:1]
        t.measures = [(ident, by, {**how, "agg": "usage", "of": there.name, "labels": labels, "title": f"{o.name} / {there.name}",
                                "called": ops.told("of limit", french, what=_name(t, how) or o.name, name=there.name), **({"limit": [">=", 90.0, "90%"], "most": "max"} if enough else {})})]
        t.plan = None
        return True
    names = [re.sub(r"[_:]+", " ", x.name).strip() for x in (o, there)]
    word = "Reste" if french else "Left"
    _planned(t, q, several.Plan(names, by[0] if by else "", [(word, "B - A")], french=french), [(ident, by, {**how, "agg": "sum", "whole": True}), (there.id, by, {**how, "agg": "sum", "whole": True})])
    if t.window is None or not t.window.named:                 # (what is left is of now, not the average of the day)
        t.window = W.read("now", now) or t.window
    return True


_TIME_TO = re.compile(r"\bhow long\b(?!.*\b(?:ago|since|been)\b)|(?<!depuis )\bcombien de temps\b|\b(?:time|delay|duration) (?:to|until|before|between)\b|\b(?:resolution|closing|closure|delivery|shipping|handling|response) (?:time|delay|duration)s?\b|"
                      r"\b(?:temps|delais?|durees?) (?:(?:moyen|median|maxim|minim|max|min|habituel)(?:ne|s|nes|le|les|e|es|al|ale|ales|um)? )?(?:de|d'|pour|avant)\b|\b(?:turnaround|lead time|mttr)\b")
_ENDS = (("resolved", re.compile(r"\b(?:resol\w*|resou\w*|solv\w*|clos(?:e|ed|ing|ure)|ferme\w*|clotur\w*|(?:stay|stays|stayed|remain|remains|remained|reste|restent|resté) (?:\w+ )?(?:open|opened|ouverte?s?)|mttr)\b")),
         ("delivered", re.compile(r"\b(?:deliver\w*|ship\w*|send|sent|livr\w*|envoy\w*|exped\w*)\b")))
_BEGINS = finder.name_tokens("opened created placed submitted received started raised")


def _between(t: Any, q: str, french: bool) -> bool:
    """"How long do tickets stay open?", "the average delivery time", of records that have both dates and no number that says it: the time from one to the other. The number of hours before the
    first answer was read in its place, and nothing said so."""
    from supagent.light import hours

    one, plain = _only(t), norm(q.replace("\u2019", "'"))
    end = next((k for k, rx in _ENDS if rx.search(plain)), "") if one is not None and _TIME_TO.search(plain) else ""
    if not end:
        return False
    ident, by, how = one
    o, card = _card(ident)
    if o is None or card is None or card.kind != "index" or how.get("between"):
        return False
    said = hours.MOMENTS[end].fields | ({finder.stem("resolution")} if end == "resolved" else {finder.stem("shipping"), finder.stem("shipped")})
    if any(kind == "number" and said & set(finder.name_tokens(f)) for f, kind in card.fields.items()):
        return False                                           # (RESOLUTION_HOURS says it)
    head = db.session.get(type(o), card.ident)
    dates = hours.dates_of(head)
    last = next((f for f in sorted(dates, key=len) if said & set(finder.name_tokens(f)) and "date" not in finder.name_tokens(f)), "")
    first = next((f for f in sorted(dates, key=len) if f != last and set(_BEGINS) & set(finder.name_tokens(f)) and "date" not in finder.name_tokens(f)), "") or str((head.stats or {}).get("time_field") or "")
    if not last or not first or first == last:
        return False
    way = how.get("agg") if how.get("agg") in ("avg", "max", "min", "median", "p95") else "avg"
    only = [c for c in how.get("only") or [] if not (kpis.is_status(c[0]) and kpis.passing({"agg": "count", "only": [c]}))]      # (the ones that are still open have no end)
    short = [" ".join(w for w in re.split(r"[_\W]+", f.lower()) if w not in ("time", "at", "date", "ts", "timestamp", "on")) for f in (first, last)]
    name = ops.told("time between", french, how=ops.told(f"mean {way}", french), a=short[0], b=short[1], what=several.named_plainly(card))
    t.measures = [(card.ident, by, {**{k: v for k, v in how.items() if k in ("part", "among")}, "agg": way, "between": [first, last], "only": only, "called": name})]
    t.plan, words = None, " ".join(x.group(0) for x in (_TIME_TO.search(plain), dict(_ENDS)[end].search(plain)) if x).split()
    t.unused = [w for w in t.unused if norm(w) not in words]      # ("stay open" is what was read)
    if not t.window.named:
        t.window = Window(t.window.end - dt.timedelta(days=30), t.window.end, "30 derniers jours" if french else "last 30 days", True) if t.window.minutes <= 1440 else t.window
    t.note = ops.told("time between note", french, b=short[1])
    return True


def _from_to(t: Any, q: str, french: bool) -> bool:
    """The same when the LLM reads "since when" in "how long do tickets stay open?", which the question does not say."""
    if t.plan is None or t.plan.asks != "since_when" or form.asks_said(q) == "since_when":
        return _between(t, q, french)
    t.plan.asks = ""
    if _between(t, q, french):
        return True
    t.plan.asks = "since_when"
    return False


def put(t: Any, q: str, now: dt.datetime, french: bool) -> tuple[str, str] | None:
    """The target with what the question asks worked out of it. (its words, how it was read): what is still not calculated, to be said."""
    if t.measures and not t.cards:
        _of_each_record(t, q)
    if t.cards or not t.measures or _per_name(t, q, french) or _rate(t, q, french) or _capacity(t, q, now, french) or _from_to(t, q, french) or _of_the_last(t, q, french):
        return None
    some = [((int(i), list(by or []), M.form_of(how)), _card(i)[1]) for i, by, how in t.measures]
    p = t.plan
    return proof.not_calculated(q, some, p.by if p is not None else (some[0][0][1] or [""])[0], p.asks if p is not None else "", bool(p is not None and (p.formulas or p.share)))


_THE_LAST = re.compile(r"\b(?:the|our|its|their|le|la|les|nos|notre|son|sa) (?:very )?(?:last|latest|most recent|newest|dernier|derniere|derniers|dernieres) (?!\d|(?:few|couple|one of|quelques|second|seconde|minute|hour|heure|day|jour|night|nuit|"
                       r"morning|matin|evening|soir|week|semaine|month|mois|quarter|trimestre|year|an|annee|time|fois|period|periode|weekend|monday|tuesday|wednesday|thursday|friday|saturday|sunday|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)s?\b)[a-z]|"
                       r"\bl'(?:ultime|avant-derniere?) [a-z]")


def _of_the_last(t: Any, q: str, french: bool) -> bool:
    """"How late was the last report?": the number that the last record has, no highest nor average of a period."""
    text, p = norm(q), t.plan
    if not _THE_LAST.search(text) or re.search(r"\b(?:when|quand|what (?:day|time|date)|quel jour|quelle date)\b", text):
        return False
    if p is not None and p.asks == "last_time":                # (its words say "last"; "how long", "how late" ask its number)
        t.plan = replace(p, asks="")
    one = _only(t)
    t.plan = p
    if one is None:
        return False
    ident, by, how = one
    o, card = _card(ident)
    if by or o is None or o.kind != "field" or card is None or how.get("agg") not in ("avg", "max", "min", "sum", "median", "p95"):
        return False
    name = " ".join(w for w in _name(t, how, "highest maximum max average avg mean total sum minimum min last latest moyenne moyen").split()) or " ".join(finder.name_tokens(o.name))
    _planned(t, q, several.Plan([name], asks="of_last", french=french), [(ident, [], how)])
    return True


def stays(t: Any, q: str) -> str:
    """RUNNING, of an index that writes one line for each change of status, when it is asked which ones are so now (0.20.0), or for how long: its lines do not say which ones still are. "": nothing of this."""
    age = asking.age_said(q)
    if age is not None and age.always or t.cards or not t.measures or age is None and t.window is not None and t.window.named and not only_now(q, t.window):
        return ""
    return next((kpis.passing({**h, "stays": False}) for h in (M.form_of(m[2]) for m in t.measures) if h.get("stays")), "")


def count_the_open(t: Any, q: str, french: bool) -> None:
    """"Jobs still running for more than 5 hours", read as the longest duration of those that run: they have none before they end. How many they are."""
    age = asking.age_said(q)
    if age is None or age.always or t.cards or len(t.measures or []) != 1:
        return
    ident, by, how = t.measures[0]
    how, (o, card) = M.form_of(how), _card(ident)
    states = {"agg": "count", "only": how.get("only") or [], "part": []}
    if card is None or o is None or o.kind != "field" or how.get("agg") in (None, "count", "distinct") or not kpis.passing(states) or str(M.unit_of(o.name, o.unit) or "").lower() not in asking.TIME:
        return
    one = (card.ident, list(by or []), {**{k: v for k, v in how.items() if k != "called"}, "agg": "count"})
    t.measures = [(*one[:2], {**one[2], "called": proof.plain(one, card, french)})]
    if t.plan is not None:
        t.plan.names = [t.measures[0][2]["called"] or t.plan.names[0]]


def older(t: Any, q: str, now: dt.datetime, french: bool) -> bool:
    """"Shipments in transit for more than 3 days", "tickets older than a week": those that began before. A limit on a duration that the form holds is another thing."""
    age = asking.age_said(q)
    if age is None or t.cards or not t.measures or t.plan is not None and (t.plan.asks or t.plan.other) or t.window is None:
        return False
    if stays(t, q):
        return False                                           # (one line for each change of status: an old line is no job that still runs)
    how = [M.form_of(m[2]) for m in t.measures]
    if any(h.get("agg") not in (None, "count", "distinct") and not age.always or any(c[1] in (">", ">=", "<", "<=") for c in h.get("only") or []) for h in how) or any((c := _card(m[0])[1]) is None or c.kind != "index" for m in t.measures):
        return False
    under_way = all(kpis.passing(h) or any(c[0] and kpis.passing({**h, "stays": False}) for c in h.get("only") or []) for h in how)
    if not age.always and not under_way:
        return False
    end = now - age.long
    start = t.window.start if t.window.named else ops.back(now, ops.LONG).start
    if t.window.named and t.window.end <= end:
        return True                                            # (all of that period is older)
    t.window = Window(min(start, end - dt.timedelta(days=1)), end, age.said, True)
    if t.plan is not None:
        t.plan = replace(t.plan, window=None)
    return True
