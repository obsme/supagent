"""Words as they are compared: without their endings, their accents and their case; the ones that say nothing; the ones that mean
the same in the names of metrics and fields (cpu and processor, error and failure, in English and in French)."""
from __future__ import annotations

import functools
import unicodedata

STOP = set("""a an and are as at be by did do does for from had has have how in is it its many
much of on or per that the their them there these this those to was were what when where which
who why will with yesterday today last week day days hour hours show give list me my our all
au aux avec ce ces dans de des du en est et la le les leur mes nos ou par pas pour quel quelle
quels quelles qui quoi sur un une hier aujourd so such autant tant tellement
ete eu ont avez avons avait avaient etait etaient sont elle elles ils""".split())

DERIVATIONAL = ("ation", "ment", "ing", "ure", "ed")   # failed / failure / failing -> fail
MIN_STEM = 4                    # never shorter: "rated" stays (a prefix of "rate"), "duration" too


# (0.19.0) British and American: "the licences used" are license_tokens_in_use
_ONE_SPELLING = {"licence": "license", "colour": "color", "centre": "center", "datacentre": "datacenter", "behaviour": "behavior", "catalogue": "catalog", "programme": "program", "utilisation": "utilization",
                 "cancelled": "canceled", "cancelling": "canceling", "cancellation": "cancelation", "labelled": "labeled", "favour": "favor", "metre": "meter", "cheque": "check"}


def singular(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith(("sses", "xes", "ches", "shes")):
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "is", "ous", "tus", "bus", "sus", "rus")):
        return w[:-1]
    return w


@functools.lru_cache(maxsize=65536)
def stem(w: str) -> str:
    """servers -> server, queries -> query, processes -> process; failed, failure, failures,
    failing -> fail; alerting -> alert; throttled, throttling -> throttl (the word someone types
    and the word in a name meet; not linguistic roots: a stem is never shorter than MIN_STEM)."""
    w = singular(w)
    w = _ONE_SPELLING.get(w, w)
    for suffix in DERIVATIONAL:
        if w.endswith(suffix) and len(w) - len(suffix) >= MIN_STEM:
            return w[:-len(suffix)]
    return w


def norm(text: str) -> str:
    """In lower case, without accents."""
    text = text or ""
    if text.isascii():                                         # (0.20.1) (most of them: thousands of names and rules for one question)
        return text.lower()
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


_SYNONYMS: dict[str, set[str]] = {
    "cpu": {"cpu", "processor", "proc"}, "processor": {"cpu", "processor"}, "processeur": {"cpu", "processor"},
    "load": {"load"}, "charge": {"load"},
    "memory": {"memory", "mem", "heap", "ram", "rss"}, "mem": {"memory", "mem"}, "ram": {"memory", "mem", "ram"},
    "memoire": {"memory", "mem"}, "heap": {"heap", "memory"},
    "disk": {"disk", "fs", "filesystem", "storage", "volume"}, "disque": {"disk", "fs", "filesystem"},
    "storage": {"storage", "disk", "fs"}, "filesystem": {"filesystem", "fs", "disk"},
    "network": {"network", "net", "tcp", "udp"}, "reseau": {"network", "net"},
    "elasticsearch": {"elasticsearch", "es", "opensearch"}, "opensearch": {"opensearch", "elasticsearch", "es"},
    "es": {"elasticsearch", "es"},
    "error": {"error", "err", "failed", "failure", "fail"}, "erreur": {"error", "failed", "failure"},
    "fail": {"failed", "failure", "fail", "error"}, "failed": {"failed", "failure", "fail", "error"},
    "failure": {"failed", "failure", "fail"}, "echec": {"failed", "failure", "fail"}, "echoue": {"failed", "fail"},
    "request": {"request", "req"}, "requete": {"request", "req"}, "http": {"http"},
    "latency": {"latency", "duration", "second"}, "duration": {"duration", "second", "latency"},
    "duree": {"duration", "second"}, "time": {"time", "duration", "second"},
    "queue": {"queue", "pending", "backlog", "waiting"}, "file": {"queue", "file"},
    "jvm": {"jvm", "java", "heap"}, "java": {"jvm", "java"}, "gc": {"gc", "garbage"},
    "thread": {"thread"}, "temperature": {"temperature", "temp"},
    "license": {"license", "licence", "token"}, "licence": {"license", "licence", "token"},
    "job": {"job", "task", "batch"}, "task": {"task", "job"}, "tache": {"task", "job"},
    "server": {"node", "server", "host", "instance"}, "serveur": {"node", "server", "host", "instance"},
    "node": {"node", "server", "host", "instance"}, "host": {"host", "node", "server", "instance"},
}

# the same words as the questions and the names become (stems): failed and failure are "fail"
SYNONYMS: dict[str, set[str]] = {}
for _k, _v in _SYNONYMS.items():
    SYNONYMS.setdefault(stem(_k), set()).update(stem(x) for x in _v)
