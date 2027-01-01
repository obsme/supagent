"""(0.19.0) The one form the LLM fills in, whatever is asked of the data. Before, a question about one figure had a poorer form than a question
about several, and none could say "since when", "more than 3 times", "did not run", "when will it be full": these words were lost, and
another figure than the one asked was given.

The LLM chooses; the program does. It says what kind of answer is wanted (`asks`), which source and which calculation for each figure, the
conditions, what to split by. The dates, the queries, the arithmetic, the operation (light.ops) and the sentences are the code's."""

from __future__ import annotations

import re

from supagent.knowledge.words import norm

MOST = 5                                                     # figures of one question
ASKS = ["figures", "since_when", "last_time", "repeated", "stopped", "why", "forecast", "what_exists"]
CALCULATE = ["count", "share", "average", "sum", "maximum", "minimum", "p95", "median", "distinct", "per_second"]

SYSTEM = """You prepare a question for a monitoring database. You never write SQL or PromQL and you never answer the question: you call ask_figures \
with one form; a program reads each figure over the dates of the question, compares, and writes the answer.
"asks", what kind of answer is wanted:
- figures: numbers, a rank, a comparison, "is it normal", "did X go well", a list of names with their number. Most questions.
- since_when: when it began, when it happened first. last_time: when it happened last.
- repeated: the names for which it happened several times ("jobs that failed more than 3 times"): "times" is the smallest number (more than 3: 4; twice or more: 2), "by" the names.
- stopped: the names that are missing: they were there before and are not in the dates of the question ("which job did not run today"). "by" the names.
- why: the reason of failures, errors or a change.
- forecast: when a level reaches its limit ("when will the disk be full").
- what_exists: which data, fields or metrics there are about something; no number is asked.
"figures", one entry for each different thing asked (at most 5), in the order of the question. The same figure over two dates is ONE entry: the program reads \
both dates by itself. Never write a date.
- Use only the sources, fields, labels and values of the message, written as they are there. Choose the source whose description and fields fit best what is asked. \
The same things in an index and in a counter (runs, failures, orders): the index.
- "name": what the question calls it, 1 to 4 words, in its language.
- "only" keeps the records or series the figure is about (failed: the status that says failed). None that the question does not ask. The definitions of the team \
are orders for every figure about that thing. A limit on a number field is there too, with its unit: DURATION>1h, AMOUNT<=5000.
- "on time", "late", "in breach": the field or the status that says it, not the time itself.
- No source holds a figure, or only something near it: source "none" for that one, with its name.
"by", once for all: the field or label whose values are the names wanted ("which jobs", "best category", "per application"): the names of the things themselves, \
not their type; empty: one total.
"compute", only for a result between two figures (per customer, a difference, a ratio of two sources): A is the first, B the second: "A / B", "100 * A / B".
HOW AN INDEX IS ASKED (OpenSearch): one document is one record.
- how many records: count, the conditions in only
- how many different customers, servers...: distinct, with the field that names them. Records are not customers.
- a rate, a part in %, of the same records: share, part = the records counted, only = the records they are a part of. "failure rate in PROD": part = the failed ones, only = PROD
- a number field: average, median, maximum, minimum, sum, p95, with its name in field. "longest", "slowest": maximum or average of the duration. "best", "biggest" sales: sum of the amount
- "average orders per customer": two figures, the count and the distinct customers, compute "A / B"
HOW A METRIC IS ASKED (Prometheus): each label value has its own series.
- a counter only grows: count (how many in the period) or per_second (a speed)
- a gauge is a level: average, maximum, minimum; sum adds up its series
- used and total are two gauges: "usage in %" is two figures, sum of each, compute "100 * A / B"
- a histogram (_bucket): average, median, p95, count; it has no maximum"""

TOOL = [{"type": "function", "function": {
    "name": "ask_figures", "description": "What the question asks for.",
    "parameters": {"type": "object", "properties": {
        "asks": {"type": "string", "enum": ASKS},
        "figures": {"type": "array", "minItems": 1, "maxItems": MOST, "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "source": {"type": "string", "description": "S1, S2...; none"},
            "calculate": {"type": "string", "enum": [*CALCULATE, "ready"]},
            "field": {"type": "string", "description": "the number field (the field for distinct); empty for count and share"},
            "only": {"type": "array", "items": {"type": "string"}, "description": "e.g. [\"STATUS=FAILED\", \"env!=DEV\", \"code=500|503\"]"},
            "part": {"type": "array", "items": {"type": "string"}, "description": "for share only"}}, "required": ["name", "source", "calculate", "field", "only"]}},
        "by": {"type": "string"},
        "times": {"type": "integer", "description": "for repeated only"},
        "compute": {"type": "array", "maxItems": 2, "items": {"type": "object", "properties": {"name": {"type": "string"}, "formula": {"type": "string"}}, "required": ["name", "formula"]}}},
        "required": ["asks", "figures", "by"]}}}]

EXAMPLE = ('{"asks":"figures","figures":[{"name":"failed runs","source":"S1","calculate":"count","field":"","only":["STATUS=ERROR|TIMEOUT"]},'
           '{"name":"average duration","source":"S2","calculate":"average","field":"DURATION","only":[]}],"by":"TEAM","compute":[]}')

_NUMBER = r"(\d+|two|three|four|five|six|ten|deux|trois|quatre|cinq|six|dix)"
_WORTH = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "dix": 10}
_TIMES = re.compile(rf"\b(?:(more than|over|plus de)\s+{_NUMBER}\s+(?:times|fois|failures|errors|echecs|erreurs)|(?:at least|au moins)\s+{_NUMBER}\s+(?:times|fois|failures|errors|echecs|erreurs)|"
                    rf"{_NUMBER}\s+(?:times|fois|failures|errors|echecs|erreurs)\s+(?:or more|ou plus)|(twice|deux fois)\s+(?:or more|ou plus)|(?:more than|plus d[e'])\s*(once|une fois)|(several times|repeatedly|again and again|plusieurs fois|a repetition))\b")


def times_said(q: str) -> int:
    """4 for "more than 3 times", 2 for "twice or more", "several times"; 0: the question says nothing of the kind."""
    m = _TIMES.search(norm(q))
    if not m:
        return 0
    over, a, least, b, twice, once, several_ = m.groups()
    n = a or least or b
    return (int(n) if n.isdigit() else _WORTH[n]) + (1 if over else 0) if n else 2


def over(q: str, times: int) -> bool:
    """The question says "more than 500", and `times` is then 501: not said as "at least 501"."""
    m = _TIMES.search(norm(q))
    return bool(m and (m.group(1) or m.group(6))) or bool(re.search(rf"\b(?:more than|over|above|plus d[e'])\s*{times - 1}\b", norm(q).replace(",", "")))


_WHEN = r"(?:start(?:ed|s)?|began|begin|begun|happen(?:ed)? first|first (?:fail|happen|occur|appear)\w*|commence\w*|debute\w*)"
_LATEST = r"last(?!\s+(?:\d+|hour|day|night|week|month|year|quarter|few|monday|tuesday|wednesday|thursday|friday|saturday|sunday))"
_RUN = r"(?:run|ran|start|started|arrive[d]?|come|came|report(?:ed)?|sen[dt]|execute[d]?|launch(?:ed)?|finish(?:ed)?|complete[d]?|deliver(?:ed)?|appear(?:ed)?|show(?:ed)? up)"
_FULL = r"(?:full|saturat\w*|exhausted|run(?:s|ning)? (?:out|low|short)|(?:out|short) of (?:space|room|disk|memory)|reach(?:es)?|exceed\w*|hit)"
_PLEIN = r"(?:plein\w*|satur\w*|rempli\w*|manquer\w*|a court|debord\w*)"
# (0.21.0) "what statuses can a run have?", "possible values of STATUS", "job status values?"
VALUES = (r"\b(?:what|which|quels?|quelles?)\s+(?:(?:are|sont)\s+(?:the|les)\s+)?(?:(?:possible|different|distinct|known)\s+)?(?:[\w.-]+\s+){1,3}(?:can|could|may|does|do|peut|peuvent|a|ont)\s+(?:[\w.-]+\s+){0,4}(?:have|take|be|avoir|prendre|etre)\s*\??$|"
          r"\b(?:possible|allowed|distinct|different|known)\s+(?:[\w.-]+\s+){0,2}(?:values|status(?:es)?|states|categories|types|kinds)\b|\b(?:values|statuses) (?:possible|allowed)\b|"
          r"\bwhat (?:are the )?values\b|\bvalues (?:of|for|does|do|can|in)\b|\bvaleurs (?:possibles|de|du|des|d['\u2019]|que|prend|peut)\b|\bquelles? (?:sont les )?valeurs?\b|^\W*(?:[\w.-]+\s+){1,3}(?:possible )?values\W*$|"
          r"\b(?:statuts?|etats?|categories|types) possibles?\b")
# what the words of the question say by themselves, the most telling first
_ASKS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("what_exists", re.compile(r"\b(?:which|what|quels?|quelles?)\s+(?:\w+\s+){0,2}(?:metrics?|fields?|index(?:es)?|indices|data|sources?|kpis?|labels?|information|metriques?|champs?|donnees|indicateurs?)\b.*"
                               r"\b(?:you have|we have|do we|do you|exists?|are there|is there|available|can (?:i|you|we)|as[- ]tu|avez[- ]vous|a[- ]t[- ]on|existe\w*|disponibles?|y a[- ]t[- ]il|connais\w*)\b|"
                               r"\b(?:which|what|quels?|quelles?)\s+(?:\w+\s+){0,1}(?:metrics?|fields?|index(?:es)?|indices|kpis?|metriques?|champs?|indicateurs?)\s+(?:(?:are|is|sont) )?(?:about|talks?|speaks?|mentions?|concerns?|relate[sd]?|parle(?:nt)?|concerne(?:nt)?)\b|"      # (0.19.1)
                               r"^\W*(?:which|what|quels?|quelles?)\s+(?:sont les |are the )?(?:metrics?|kpis?|fields?|columns?|metriques?|indicateurs?|champs?|colonnes?)\s+(?:on|for|of|about|sur|pour|de|des|du)\s+(?:(?:the|our|les|nos|a|an|un|une|la|le) )?[a-z_-]+(?: servers?)?\W*$|"      # (0.21.0) "what metrics on servers?"
                               rf"{VALUES}|"
                               r"\b(?:do you have|are there|is there|have you|as[- ]tu|avez[- ]vous|y a[- ]t[- ]il)\s+(?:\w+\s+){0,2}(?:metrics?|fields?|index(?:es)?|indices|data|kpis?|metriques?|champs?|donnees|indicateurs?)\b|"
                               r"\bhow many (?:\w+\s+){0,2}(?:metrics|indices|indexes|exporters|sources)\b(?!.*\b(?:down|fail\w*|answer\w*|missing|stopped)\b)|\bcombien de (?:metriques|sources|index|exporters)\b|\b(?:which|what|quels?)\s+(?:exporters?|sources?)\s+(?:do(?! not\b|n't\b)|have(?! no\b)|are there|avons|as|avez)\b|"
                               r"\b(?:unused|useless|not used|never used|inutilise\w*|pas utilise\w*|jamais utilise\w*)\b.*\b(?:metrics?|metriques?|index\w*|indices)\b|\b(?:metrics?|metriques?|index\w*|indices)\b.*\b(?:unused|useless|not (?:really )?used|never used|inutilise\w*|pas (?:vraiment )?utilise\w*|jamais utilise\w*|inutiles?)\b|"
                               r"\bwhat (?:does|do)\b.*\b(?:exporters?|index|source)\b.*\b(?:measures?|exposes?|contains?|holds?|gives?|says?)\b|\bque (?:mesure|contient|donne|expose)\b|"
                               r"\b(?:what (?:can|could) you (?:tell|say)|what do you know|tell me what you know|(?:tu sais|vous savez|t'?as|tu as|vous avez) quoi (?:sur|comme|de|pour)|que (?:sais[- ]tu|savez[- ]vous|peux[- ]tu (?:me )?dire|pouvez[- ]vous (?:me )?dire)|qu'est[- ]ce que tu sais)\b")),
    ("since_when", re.compile(rf"\b(?:since when|depuis (?:quand|combien de temps|quelle date|quel jour))\b|\b(?:for )?how long (?:has|have|is|are)\b.*\b(?:been|\w+ing)\b|\bwhen did\b.*\b{_WHEN}\b|\bquand\b.*\b{_WHEN}\b|"
                              r"\b(?:the )?first time\b|\bpremiere fois\b|\bstarted when\b")),
    ("how_often", re.compile(r"\bhow (?:often|frequent(?:ly)?)\b|\b(?:a |avec )?quelle frequence\b|\btous les combien\b|\b(?:is|are) (?:it|they|this|these|\w+) (?:often|regularly|frequently)\b|\best[- ]ce souvent\b")),
    ("last_time", re.compile(rf"\bwhen (?:was|is|were|did|has)\b.*\b(?:{_LATEST}|latest|most recent)\b|\b(?:the )?last time\b|\bderniere fois\b|\bde quand date\w*\b|\bquand\b.*\b(?:le|la|les) derni\w+\b|"
                             r"\b(?:fail|finish|end|start|arriv|stopp|crash|happen|ran|came|echou|fini|termine|arrive)\w*\s+(?:last|en dernier)(?=\W*$|\s+(?:last|yesterday|today|tonight|this|on|in|hier|aujourd|ce|cette|la|le)\b)|"
                             r"\blast (?:one )?to (?:fail|finish|end|start|stop|arrive|run)\b|"
                             # (0.19.1) "when did it happen?", "ca a plante quand ?": the last time, and how many; no history of every day
                             r"\bwhen (?:did|was|were|has|have)\b(?!.*\b(?:start\w*|beg[aiu]n|first)\b).*\b(?:happen|occur|fail|crash|break|broke|go down|went down|stop|restart|reboot)(?:ed|ped)?\W*(?:$|\b(?:last|yesterday|today|this|on|in|at)\b)|"
                             r"\bquand\b(?!.*\b(?:commence\w*|debut\w*|premiere?)\b).*\b(?:arrive|produit|passe|plante|echoue|tombe|arrete|redemarre)e?s?\b|\b(?:arrive|produit|passe|plante|echoue|tombe|arrete|redemarre)e?s? quand\b")),
    ("forecast", re.compile(r"\bwill\b.*\b(?:last(?!\s+(?:hour|day|night|week|month|quarter|year|time|business|\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day))|hold out|be enough|suffice)\b|\b(?:tiendr\w*|suffir\w*|va tenir|vont tenir)\b|"
                            rf"\bwhen (?:will|would|do|does|is)\b.*\b{_FULL}\b|\bwill\b.*\b{_FULL}\b|\b(?:forecast|predict\w*|projection|prevision\w*|prevoi\w*)\b|\bhow (?:long|many days) (?:before|until|till|left)\b|\bdays? left\b|"
                            r"\b(?:quand|dans combien de temps)\b.*\b(?:plein\w*|satur\w*|rempli\w*|atteindr\w*|depasser\w*)\b|"
                            rf"\b(?:sera|seront|va|vont|bientot)\b.*\b{_PLEIN}\b|\b{_PLEIN}\b.*\bbientot\b|\b(?:soon|about to|going to)\b.*\b{_FULL}\b|\b{_FULL}\b.*\bsoon\b")),
    ("stopped", re.compile(rf"\b(?:never|did not|didn't|did n't|has not|hasn't|have not|haven't|had not|do not|don't|does not|doesn't|no longer|not)\s+(?:yet\s+)?{_RUN}\b|\bstopped (?:run|report|send|arriv|work)\w*\b|\b(?:is|are) missing\b|"
                           r"\bmissing (?:jobs?|runs?|reports?|batch\w*|servers?|files?|data)\b|\bn'(?:a|ont|est|sont|avai\w+)\s+(?:pas|jamais|plus)\s+(?:ete\s+)?(?:tourn|execut|lanc|demarr|arriv|envoy|livr|pass)\w*\b|\bne (?:tourne|tournent|remonte|remontent|repond|repondent)\w* (?:plus|pas)\b|\bmanquants?\b")),
    ("why", re.compile(r"\b(?:why|pourquoi|root cause|(?:what (?:is|are|was|were)|what's) (?:the )?(?:main |real )?(?:cause|reason)s?|what caused|(?<!by )(?<!per )(?<!par )(?<!and )raisons? (?:de|des|du)|(?:quelle|quelles) (?:est|sont) (?:la|les) causes?)\b")),
)


def its_number(q: str) -> bool:
    """"How long did the last run take?", "how late was the last report?": the number that it has, not its date."""
    return _ITS_NUMBER.search(norm(q.replace("\u2019", "'"))) is not None


_ITS_NUMBER = re.compile(r"\bhow (?:long|late|big|much|large|slow|heavy|expensive)\b(?!.*\b(?:ago|since|before)\b)|\bcombien de temps (?:a |ont |prend|dure|met)")


def asks_said(q: str) -> str:
    """The kind of answer that the words of the question ask by themselves: "since_when" for "since when does it fail?". "": they do not say, the
    LLM does. What is said here is never lost: a local model forgets one word in ten."""
    plain = norm(q.replace("\u2019", "'"))
    if times_said(q):
        return "repeated"
    return next((name for name, rx in _ASKS if rx.search(plain) and not (name == "since_when" and first_said(q)) and not (name == "last_time" and its_number(q))), "")      # (0.19.1) "when did the first failed job happen today?": see end_said


_NOT_A_PERIOD = r"(?!\s+(?:\d+|few|(?:hour|day|night|week|month|year|quarter|minute|monday|tuesday|wednesday|thursday|friday|saturday|sunday|heure|jour|nuit|semaine|mois|annee)s?)\b)"
_NEWEST = re.compile(rf"\b(?:latest|newest|most recent|last|(?:le|la|les) plus recente?s?|dernier|derniere|derniers|dernieres){_NOT_A_PERIOD}\b")
_OLDEST = re.compile(rf"\b(?:oldest|earliest|longest (?:open|waiting|pending)|(?:le|la|les) plus (?:ancien(?:ne)?|vieux|vieille)s?)\b")


# (0.19.1) "the first failed job today", "which job failed first?"; never "the first 3", "the first one" (of a list), "the first time" (since when)
_FIRST = re.compile(r"\b(?:the |le |la |l'|our )?(?:very )?(?:first|premiere?)\s+(?!(?:\d|one|ones|two|three|four|five|ten|deux|trois|quatre|cinq|dix|time|fois|of|de|half|quarter|response|semestre|trimestre)\b)(?:[a-z][\w-]*\s+){1,4}?"
                    r"(?:of the (?:day|week|month|night)|today|yesterday|this (?:morning|week|month|afternoon|evening)|last (?:night|week|month)|tonight|du (?:jour|mois)|de la (?:journee|semaine|nuit|matinee)|d'aujourd'hui|d'hier|aujourd'hui|hier|"
                    r"ce (?:matin|mois|soir)|cette (?:nuit|semaine)|happen\w*|occur\w*|start\w*|arriv\w*|came)\b|\b(?:fail\w*|happen\w*|start\w*|arriv\w*|crash\w*|stopped|echou\w*|finish\w*)\s+(?:first|en premier)\b|\bfirst to (?:fail|start|finish|stop|arrive)\b")
_LAST_ONE_AFTER = re.compile(r"\b(?:heure|jour|nuit|semaine|week-?end|mois|trimestre|annee|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche) derni\w+\b")      # "la semaine derniere": a date


def end_said(q: str) -> str:
    """"The latest failed job", "the oldest open ticket": when it was, no number of them. "": neither. Asked of records that are counted only: "the latest value"
    is no record."""
    plain = _LAST_ONE_AFTER.sub(" ", norm(q.replace("\u2019", "'")))
    return "first_time" if _OLDEST.search(plain) or first_said(q) else "last_time" if _NEWEST.search(plain) else ""


def first_said(q: str) -> bool:
    """(0.19.1) "The first failed job today", and not "the oldest open ticket"."""
    return _FIRST.search(norm(q.replace("\u2019", "'"))) is not None


CHANGED = re.compile(r"\b(?:what|anything|something) (?:has |have |is |are )?(?:chang\w*|different|new|moved)\b|\bqu'est[- ]ce qui (?:a|est) (?:chang\w*|different|nouveau)\b|\b(?:quoi de neuf|du nouveau)\b")
