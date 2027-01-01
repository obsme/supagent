"""(0.19.0) A figure says what its name says. The LLM fills in a form; the code proves it word by word: a word of the figure is in the name of the source or of
the field, in the value of a condition, or in a rule of the team. The title that the LLM writes proves nothing: "pricing errors" was an average latency, and
"cancelled orders" the ones that were not.

One place, for the answer (settled, doubt) and for the book of figures (proved): what is chosen once is read that way by everybody, every day."""
from __future__ import annotations

import logging
import re
from typing import Any, Iterable

from supagent.knowledge.words import norm
from supagent.light import asking, finder

log = logging.getLogger(__name__)
NOT = re.compile(r"\b(?:not|no|non|never|without|except\w*|exclud\w*|other than|but|sans|hors|sauf|pas|aucune?|jamais|autres? que|un(?:paid|finished|resolved|answered|delivered|shipped|processed))\b|n't\b")
NUMBERED = re.compile(r"\b(?:how many|number of|count of|nombre d\w*|combien|total number)\b")
YES = {"true", "yes", "y", "1", "oui", "o"}
LEVELS = ("avg", "sum", "max", "min", "median", "p95")
_RATES = {finder.stem(w) for w in "rate rates ratio taux part parts proportion number count total time times temps value values valeur valeurs level niveau id".split()}      # (how, or of anything)
_UNIT = {"eur", "usd", "ms", "s", "sec", "second", "minute", "min", "hour", "day", "pct", "percent", "total", "count", "number", "value", "amount", "d", "l", "f", "h"}


def _meant(w: str) -> set[str]:
    return {w} | {finder.stem(x) for x in finder.others(w)}


def _field_of(measure: Any, card: asking.Card) -> str:
    return next((n for n, i in card.idents.items() if i == measure[0]), "") if measure[0] != card.ident else ""


def values_said(w: str, card: asking.Card, by: Any = (), q: str = "") -> dict[str, list[str]]:
    """{field: its values} that this word (a stem) names in this source: "failed" is STATUS = FAILED; "late" is LATE = true."""
    from supagent.light import kpis

    meant, out = _meant(w), {}
    for name, some in card.values.items():
        if card.fields.get(name) != "word" or name in by:
            continue
        found = [v for v in some[:200] if (len(v) > 2 or kpis.went_wrong(v) == "failed") and finder.stem(norm(v)) in meant and (w not in asking.CALCULATES or re.search(rf"\b{re.escape(v)}\b", q))]
        if not found and set(finder.name_tokens(name)) - {"is", "has", "flag"} <= meant and len(some) <= 4:
            found = [v for v in some if v.lower() in YES][:1]
        if found:
            out[name] = found
    return out


def _said(c: list[Any], text: set[str]) -> bool:
    return any(set(finder.name_tokens(str(v))) & text for v in c[2])


def written(v: Any, text: str) -> bool:
    """This value is a word of the text (norm). (0.19.1) "FR" is not in "from": the orders of France were kept as the orders, for everybody. (0.22.1) Nor is "D" in "D-1"."""
    return re.search(rf"(?<!\w){re.escape(norm(str(v)))}(?!\w|[+-]\d)", text) is not None


def taught(c: list[Any], defined: list[str]) -> bool:
    """A rule of the team writes this condition: these values, and for "is not" the same sentence leaves them out ("CANCELLED orders are never sales")."""
    said = [norm(x) for x in re.split(r"(?<=[.;:])\s|\n", "\n".join(defined))]
    return all(any(written(v, x) and (c[1] != "!=" or re.search(r"<>|!=", x) or NOT.search(x)) for x in said) for v in c[2]) if said else False


_LENGTH = {finder.stem(w) for w in "long longer slow slower lengthy duration elapsed lent lente lents lentes longue longues duree".split()}
_LASTS = re.compile(r"\b(?:took|takes?|taking|taken|last(?:s|ed|ing)|ran|runs? (?:for|over|more|longer|less)|running|long|longer|shorter|slow\w*|duration|dur\w+|mis|mettent|prend|prennent|pris|tourn\w+|longue?s?|lente?s?)\b")
_OF_ANOTHER_TIME = re.compile(r"\b(?:wait\w*|queue\w*|pending|late|delay\w*|old\w*|response|answer\w*|repl(?:y|ied)|ago|attend\w*|attente|retard\w*|reponse|vieux|ancien\w*)\b")


# what runs now ("are still running for more than 5 hours", "tournent encore"), not how long it took ("running time above 30 min", "long running jobs")
_RUNS_NOW = re.compile(r"\b(?:still|encore|toujours|en cours|tourne(?:nt)?)\b|\b(?:is|are|been|currently|now) running\b|(?<!long )(?<!long-)\brunning (?:for|since|now|right now)\b")


def timed(measure: tuple, card: asking.Card, q: str, term: set[str] = frozenset()) -> tuple:
    """(0.20.0) "Took longer than 30 min": the duration of the records, more than 1800 s, and no ready flag (LONG_RUNNING = true) in its place, whose limit is another one. What has not ended
    yet has no duration: it is of when it began (light.derived.older). `term`: the words that somebody said this limit is the meaning of."""
    from supagent.light import kpis

    ident, by, how = measure
    some = [(a, b, said) for a, b, said in asking.limits_of_figure(q) if (m := re.search(r"([a-z]+)$", said.strip())) and (m.group(1).rstrip("s") or m.group(1)) in asking.TIME]
    if card.kind != "index" or how.get("agg") not in ("count", "distinct", *LEVELS) or how.get("part") or len(some) != 1:
        return measure
    text, (a, b, said), only = norm(q), some[0], [list(c) for c in how.get("only") or []]
    verbs = sorted((m.end(), rx is _LASTS) for rx in (_LASTS, _OF_ANOTHER_TIME) for m in rx.finditer(text[:a]))      # ("late runs that took more than 1 hour" is of how long, "long runs that waited more than 10 min" is not)
    lasted = verbs[-1][1] if verbs else _LASTS.search(text) is not None and _OF_ANOTHER_TIME.search(text) is None

    def stands_in(c: list[Any]) -> bool:                       # LONG_RUNNING = true
        its = {t for t in finder.name_tokens(c[0]) if t not in ("is", "has", "flag")}
        return c[1] == "=" and all(str(v).lower() in YES for v in c[2]) and bool(its & (_LENGTH | term))

    only = [c for c in only if not stands_in(c)]
    field = length_of(card)
    open_ = kpis.passing({"agg": "count", "only": only})
    if not open_ and _RUNS_NOW.search(text):                  # (the form says no state: the ones that have ended are not counted in place of those that run; the answer says what it is not limited to)
        return measure
    if field and not open_ and how["agg"] in ("count", "distinct") and lasted and not any(c[1] in (">", ">=", "<", "<=") for c in only):
        way = text[a:b]
        op = ">=" if re.match(r"at least|au moins", way) else "<=" if re.match(r"at most|au plus", way) else "<" if re.match(r"(?:less|fewer|lower|shorter|smaller) than|below|under|moins|inferieur|sous", way) else ">"
        try:
            only.append([field, op, [f"{asking.amount(said, card.units.get(field) or '', field):.12g}"]])
        except asking.Wrong:                                   # (nobody said the unit of this field: the answer says that the limit is not applied)
            log.info("supagent: the unit of %s is not known: %s", field, said)
    return ident, by, {**how, "only": only}


_AND_TOO = re.compile(r"\b(?:too|also|as well|add|plus|together|with|both|including|along|aussi|egalement|ajoute\w*|avec|ensemble|les deux)\b")


def instead_of(measure: tuple, card: asking.Card, q: str, before: str) -> tuple:
    """(0.20.0) "How many failed?", then "and how many are still running?": of those that run. The state of the question before goes, unless both are asked ("the running ones too")."""
    ident, by, how = measure
    if not before or how.get("part") or _AND_TOO.search(norm(q)):
        return measure
    own, was, only = {x for w in finder.words_of(q) for x in _meant(w)}, norm(before), []
    for c in how.get("only") or []:
        said = [v for v in c[2] if {finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(str(v)))} & own or written(v, norm(q))]
        only.append([c[0], c[1], said] if c[1] == "=" and said and any(v not in said and written(v, was) for v in c[2]) else c)
    return ident, by, {**how, "only": only}


def _of_the_number(q: str, card: asking.Card) -> list[str]:
    """The limits that are of the number of records, as they are written: 100 in "the pools above 100 failed jobs"."""
    ix, plain, out = finder.index(), norm(q), []
    for _a, b, amount in asking.limits_of_figure(q):
        tail = re.match(r"\s*([a-z][\w-]*)", plain[b:])
        w = finder.stem(tail.group(1)) if tail else ""
        if w and re.search(r"\d$", amount) and (w in ix.subjects or w in finder.name_tokens(card.name) or values_said(w, card)):
            out.append(re.sub(r"[ ,\u202f]", "", amount))
    return out


def settled(name: str, measure: tuple, card: asking.Card, q: str, defined: list[str]) -> tuple:
    """This figure, with the conditions that its own words say: put in or turned round when the code is sure, taken out when nobody said them."""
    from supagent.light import kpis

    ident, by, how = measure
    if how.get("agg") not in ("count", "distinct", *LEVELS) or how.get("part"):
        return measure
    ix, only, agg = finder.index(), [list(c) for c in how.get("only") or []], how["agg"]
    source, own = set(finder.name_tokens(card.name)), set(finder.name_tokens(_field_of(measure, card)))
    said = {finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(q))}
    words = [w for w in asking.words_asked(finder.words_of(asking.without_limit(name))) if _meant(w) & (said | {x for t in said for x in _meant(t)})]      # (what the title adds, nobody asked)
    no = bool(NOT.search(norm(name)))
    numbers = _of_the_number(q, card)
    if numbers:                                                # ("above 100 failed jobs": of their number, of no field)
        only = [c for c in only if c[1] not in (">", ">=", "<", "<=") or str(c[2][0]) not in numbers]
    bare = True                                                # (every word is explained by the source alone)
    inside = {t for c in only for v in c[2] if len(own_ := finder.name_tokens(str(v))) > 1 for t in own_}
    for w in words:
        meant = _meant(w)
        if w in inside:                                        # (0.21.0) SHOP_LOAD is one name: its first half is no APPLICATION = SHOP
            bare = False
            continue
        if meant & (ix.subjects | source | own):
            continue
        bare = False
        found = values_said(w, card, by, q)
        if not found or no:
            continue
        has = [c for c in only if c[0] in found and {str(v).lower() for v in c[2]} & {v.lower() for v in found[c[0]]}]
        if any(c[1] == "=" for c in has):
            continue
        if has:
            log.info("supagent: \u201c%s\u201d is %s=%s, and not the others", name, has[0][0], found[has[0][0]])
            has[0][1], has[0][2] = "=", found[has[0][0]]
        elif len(found) == 1 and not any(c[0] in found and c[1] == "=" for c in only):
            only.append([next(iter(found)), "=", next(iter(found.values()))])
            if agg in LEVELS and own and not own & {x for y in words for x in _meant(y)}:
                ident, agg = card.ident, "count"               # ("pricing errors": how many, no average of a latency)
    asked = [w for w in _wrong_words(q) if kpis.went_wrong(w) == "failed"]      # ("X failed today, why?", and the LLM calls it "error categories": the same thing)
    wrong = asked and [w for w in _wrong_words(name) if kpis.went_wrong(w) == "failed"]
    if agg == "count" and card.kind == "index" and wrong and not no and (its := failing(card, by)) and its[0][1] == "=" and all(c == its[0] for c in only if c[0] == its[0][0]):
        code = [c for c in only if card.roles.get(c[0]) == "code" and c[1] == "=" and "0" not in c[2] and not written(c[0], norm(q)) and not any(re.search(rf"(?<![\w.-]){re.escape(norm(str(v)))}(?![\w-])", norm(q)) for v in c[2])]      # (the 1 of srv-1 is no code)
        only = [*(c for c in only if c not in code), *(its if code and its[0] not in only else [])]      # (EXIT_CODE = 1, 2 or 137, where a status says it in one word)
    if agg == "count" and card.kind == "index" and wrong and not no and not kpis.went_wrong(card.name) and not any(kpis.went_wrong(str(x)) for c in only for x in (c[0], *c[2])):
        if its := failing(card, by):                           # (EXIT_CODE != 0, that the LLM chose for "errors" where a status says it: one condition says it, not two)
            only = [c for c in only if not (c[1] in ("!=", ">") and c[2] == ["0"] and card.roles.get(c[0]) in ("code", "measure") and not written(c[0], norm(q)))]
        only += its                                            # (0.22.0) "errors by category" was every record of each category, the ones without any error first
    if agg == "count" and _MADE.search(norm(q)) and (guess := [c for c in only if kpis.is_state(c) and c[1] == "=" and not any(written(v, norm(q)) for v in c[2])]) and not wrong:
        left = uncovered(name, (ident, by, {**how, "only": [c for c in only if c not in guess]}), card, q, defined, made=True)
        if left and all(_MADE.fullmatch(w) for w in left):     # (0.22.0) ("deals made today": those that are dated today, not those that are BOOKED)
            only = [c for c in only if c not in guess]
    if words and bare and not NOT.search(norm(q)):             # "orders" and "cancelled orders": the first ones are all the orders
        only = [c for c in only if c[1] != "!=" or taught(c, defined)]
    return ident, by, {**how, "agg": agg, "only": only}


_MADE = re.compile(r"\b(?:mak\w*|made|creat\w*|plac(?:e|ed)|enter(?:ed)?|regist\w*|record(?:ed)?|cre[es]{1,3}|enregistr\w*|sais(?:i|ie|is|ies))\b")


def failing(card: asking.Card, by: Iterable[str] = ()) -> list[list[Any]]:
    """(0.22.0) What says in this source that a record went wrong: the values of its state that say it (STATUS_INFO = KO); else the field that says why has a value (ERROR_CATEGORY is set).
    []: nothing says it, or two fields do."""
    from supagent.light import kpis

    states, causes = [], []
    for f, kind in card.fields.items():
        if kind != "word" or f in card.full:
            continue
        if asking.CAUSE.search(f):
            causes.append(f)
        elif card.roles.get(f, "state") == "state" and (bad := [v for v in card.values.get(f) or [] if kpis.went_wrong(v) == "failed"]):
            states.append([f, "=", bad])
    if len(states) == 1:
        return states
    its = [f for f in causes if f in by] or [f for f in causes if set(finder.name_tokens(f)) & {finder.stem("category"), finder.stem("type"), finder.stem("code")}] or causes
    return [[its[0], "is", ["set"]]] if its and not states and (len(its) == 1 or its[0] in by) else []


def doubt(name: str, measure: tuple, card: asking.Card, q: str, some: Iterable[asking.Card] = ()) -> str:
    """What to ask the LLM again: the figure counts records, and its name is the one of a number they have ("notional by desk"), or of something that went
    wrong and that it does not count ("late runs" where STATUS = FAILED; `some`: the sources that may say it). "": nothing."""
    from supagent.light.measures import told_of

    if card.kind == "index" and (w := next((w for w in _wrong_words(name) if not values_said(finder.stem(norm(w)), card) and not _counts(w, measure, card, [])), "")):
        near = [f"{c.key} says it with {f} = {' or '.join(v[:3])}" for c in some if c.kind == "index" and c is not card for f, v in values_said(finder.stem(norm(w)), c).items()]
        return f"\u201c{w}\u201d is not what this figure counts ({told_of(measure[2].get('only') or []) or 'all the records'})" + (
            f"; {'; '.join(near[:2])}" if near else "; when no field says it, name the figure by what it counts")
    if measure[2].get("agg") != "count" or card.kind != "index" or NUMBERED.search(norm(q)):
        return ""
    ix, words = finder.index(), asking.words_asked(finder.words_of(asking.without_limit(name)))
    known = ix.subjects | set(finder.name_tokens(card.name)) | {t for c in measure[2].get("only") or [] for x in (c[0], *c[2]) for t in finder.name_tokens(str(x))}
    for w in words:
        if _meant(w) & known or values_said(w, card):
            continue
        near = [f for f, k in card.fields.items() if k == "number" and (t := set(finder.name_tokens(f)) - _UNIT) and t <= {x for y in words for x in _meant(y)} and _meant(w) & t]
        if near:
            return f"\u201c{w}\u201d is the number field {', '.join(near[:3])} of {card.key}: calculate its sum or its average, or count when a number of records is asked"
    return ""


def unread(q: str, measures: list[tuple[tuple, asking.Card | None]]) -> str:
    """What to ask the LLM again: a word of the question is a number field of a source that is read, and no figure reads it ("average order amount per customer"
    answered by the orders for each customer). The names of the figures are the LLM's own: they prove nothing. "": every word is read."""
    from supagent.light import several

    ix, text = finder.index(), norm(q)
    calculated = bool(several.FUNCTION.search(text))
    if NUMBERED.search(text) or any(c is None for _m, c in measures):      # (a figure of the team, a ready one: known to be right)
        return ""
    words = asking.words_asked(finder.words_of(asking.without_limit(q)))
    known = set(ix.subjects)
    for m, c in measures:
        known |= set(finder.name_tokens(c.name)) | set(finder.name_tokens(_field_of(m, c)))
        known |= {t for b in m[1] for t in finder.name_tokens(b)} | {t for x in [*(m[2].get("only") or []), *(m[2].get("part") or [])] for y in (x[0], *x[2]) for t in finder.name_tokens(str(y))}
    for w in words:
        if w in _RATES or _meant(w) & known or not (calculated or w in asking.CALCULATES):      # ("limit breaches", "late deliveries": how many)
            continue
        for _m, c in measures:
            near = [f for f, k in c.fields.items() if k == "number" and _meant(w) & set(finder.name_tokens(f))]
            if near and not values_said(w, c):
                return f"the question says \u201c{w}\u201d, the number field {', '.join(near[:3])} of {c.key}, and no figure calculates it"
    return ""


_HOW = {finder.stem(w) for w in """peak pic oldest newest latest earliest first last next recent recently different distinct unique main mostly principal principale principaux cause reason raison usual
    normal typical share percentage percent pourcentage average moyen moyenne maximum minimum median sum whole entire every each ancien recent premier derniere dernier present current actual list detail breakdown
    evolution trend tendance difference increase decrease growth change per by vs top worst best more less fewer most least long kind type sort way
    group grouped split splitted divided broken reparti repartis repartie reparties repartition ventile ventiles ventilee regroupe regroupes regroupees groupe groupes groupees""".split()}      # (words of the calculation: no field says them)
_LENGTHS = {finder.stem(w) for w in "delay delai duration duree time temps latency latence long age wait attente resolution response".split()}
_TIME_UNITS = {finder.stem(w) for w in "s sec second seconds ms millisecond milliseconds minute minutes min hour hours day days jours heures duration latency time age".split()}
_AN_ERROR = re.compile(r"[45](?:\d\d|xx)$", re.I)


_RANKED = {finder.stem(w) for w in "priority severity urgency criticality importance impact level priorite severite urgence criticite gravite".split()}
_RANKS = {finder.stem(w) for w in "urgent urgente urgents urgentes critical critique critiques important importante importants major minor serious severe grave graves high low top majeur mineur prioritaire prioritaires blocking bloquant".split()}


def names_none_of(name: str, conditions: list[Any], field: str = "") -> bool:
    """(0.19.1) The name of a figure holds without these conditions: "total pnl" whatever the desk; "failed jobs" and "stuck jobs" are of their status, "orders from France" are of France."""
    from supagent.light import kpis

    words = set(finder.text_tokens(name))
    if not words or any(written(v, norm(name)) for c in conditions for v in c[2]):      # (0.22.1) D-1 has no word of its own: "errors (SLOT_LABEL = D-1)" stayed the title of D-2
        return False
    if any(kpis.is_state(c) for c in conditions):
        return words - _HOW - _RATES <= set(finder.name_tokens(field)) | {finder.stem("records"), finder.stem("enregistrements")}
    return not any({t for v in c[2] for t in finder.name_tokens(str(v))} & {m for w in words for m in _meant(w) | finder.meaning(w)} for c in conditions)


_BROKE = {finder.stem(w) for w in "broke break broken crash crashed die died dead bad wrong down red casse cassee plante plantee tombe tombee mal rouge".split()}      # ("the calls that broke": STATUS = ERROR)


def stands_for(w: str, measure: tuple, q: str) -> str:
    """(0.19.1) "STATUS = RUNNING", the condition that the LLM put for the word "stuck": of a state, and no other word of the question says it. "": none was put, every record is counted."""
    from supagent.light import kpis

    rest = [finder.stem(t) for t in re.findall(r"[a-z0-9]+", norm(q)) if finder.stem(t) != w]
    others = {x for t in rest for x in _meant(t) | finder.meaning(t)}
    for c in [*(measure[2].get("only") or []), *(measure[2].get("part") or [])]:
        if c[1] == "!=" or not kpis.is_state(c):
            continue
        says = [c[0]] if {str(v).lower() for v in c[2]} <= {"true", "false", "yes", "no"} else [str(v) for v in c[2]]
        bad = {kpis.went_wrong(x) for x in says} - {""}
        if not {t for x in says for t in finder.name_tokens(x)} & others and not (bad and (_wrong_words(" ".join(rest)) or _BROKE & set(rest))):
            return f"{c[0]} {c[1]} {', '.join(str(v) for v in c[2])}"
    return ""


def uncovered(name: str, measure: tuple, card: asking.Card, q: str, defined: Iterable[str] = (), things: Iterable[str] = (), made: bool = False) -> list[str]:
    """(0.19.1) The words of this figure, asked by the person, that nothing of what is read says: "returned runs" where every run is counted. The name is the LLM's
    own short one, so its words are those that matter; what is only of the calculation, of a period, or a thing the question names (`things`) is not one of them."""
    from supagent.light import kpis, known, resources, several
    from supagent.light.agent import TIME_WORD
    from supagent.light.entities import family_of

    how = measure[2]
    if how.get("resource") or how.get("kpi") or card.kind == "metric" and resources.of_metric(card.name) is not None:
        return []
    asked = {x for t in re.findall(r"[a-z0-9]+", norm(q)) for x in _meant(finder.stem(t))}
    conditions = [*(how.get("only") or []), *(how.get("part") or [])]
    values = [str(v) for c in conditions for v in c[2]]
    own = set(finder.name_tokens(_field_of(measure, card)))
    covered = _source_says(measure, card) - finder.index().subjects | _spelled_in(_field_of(measure, card)) | set(finder.name_tokens(card.name)) | finder.every_token(f"{card.said} {' '.join(defined)}") | {
        t for x in (*(b for b in measure[1] or []), *(c[0] for c in conditions)) for t in finder.name_tokens(str(x))} | {
        m for x in (*values, *things) for t in finder.name_tokens(str(x)) for m in _meant(t) | finder.meaning(t)}      # ("sold": DIRECTION = SELL says it)
    if any(set(finder.name_tokens(c[0])) & _RANKED for c in conditions):
        covered |= _RANKS                                      # (0.19.1) "urgent tickets": PRIORITY = P1 is what was meant, and the answer shows it
    covered |= {m for f in how.get("show") or [] for t in finder.name_tokens(str(f)) for m in _meant(t)}      # (0.22.0) (shown under the figure, record by record)
    covered |= {t for f, u in card.units.items() if f in _field_of(measure, card) for t in finder.name_tokens(str(u))} | ({"usage"} if how.get("agg") == "usage" else set())
    covered |= _of_its_date(how, re.findall(r"[a-z]+", norm(q)))
    if own & _TIME_UNITS or card.kind == "metric" and set(finder.name_tokens(card.name)) & _TIME_UNITS:
        covered |= _LENGTHS
    if set(finder.name_tokens(card.name)) & several._CAPACITY:      # pylint: disable=protected-access   ("the licence limit": license_tokens_total)
        covered |= several._CAPACITY      # pylint: disable=protected-access
    wrong = any(kpis.went_wrong(v) or _AN_ERROR.fullmatch(v) for v in values) or any(kpis.went_wrong(c[0]) for c in conditions if kpis.is_state(c) and c[1] != "!=")      # ("late tickets": SLA_BREACHED = true)
    who = {family_of(str(b)) for b in measure[1] or [] if str(b)[:1] not in "@+"} - {None}      # (0.19.1) ("the slowest apps", a line for each APPLICATION)
    out = []
    for w in asking.words_asked(finder.words_of(TIME_WORD.sub(" ", norm(asking.without_limit(name))))):
        same = _meant(w) | finder.meaning(w)
        if not made and _MADE.fullmatch(w):                    # (0.22.0) ("the deals made today": its date says it)
            continue
        if w in out or len(w) < 3 or w in _HOW or w in _RATES or w in several.OF_COMPARING or w in several.RANK or w in known.PERIOD or re.search(r"\d", w):
            continue
        if not same & asked or same & covered or wrong and kpis.went_wrong(w) or who and family_of(w) in who:
            continue
        out.append(w)
    return out


def head_is(w: str, name: str, others_: Iterable[str]) -> bool:
    """This word is what the figure is of, no more precise word about it: "incidents", not the "returned" of "returned runs"."""
    words = asking.words_asked(finder.words_of(asking.without_limit(name)))
    left = set(others_) | _HOW | _RATES
    return not [x for x in words if x != w and x not in left]


def proved(words: list[str], measure: tuple, card: asking.Card, part: str, defined: list[str]) -> bool:
    """Each word of the figure is said by what is read, and nothing is read that no word says: it can be read this way for everybody."""
    from supagent.light import resources

    if card.kind == "metric" and resources.of_metric(card.name) is not None:      # (these have their own formula)
        return False
    again = settled(part, measure, card, part, defined)
    if (again[0], again[2].get("agg"), again[2].get("only")) != (measure[0], measure[2].get("agg"), [list(c) for c in measure[2].get("only") or []]) or doubt(part, measure, card, part):
        return False
    rules, count, source = finder.every_token(" ".join(defined)), measure[2].get("agg") == "count", _source_says(measure, card)
    conditions: set[str] = set()
    asked = {x for w in words for x in _meant(w)}
    for c in measure[2].get("only") or []:
        if not taught(c, defined) and not (c[1] == "=" and (_said(c, asked) or {str(v).lower() for v in c[2]} & YES and set(finder.name_tokens(c[0])) & asked) or c[1] == "!=" and NOT.search(norm(part)) and _said(c, asked)):
            return False                                       # (a condition nobody said: the channel, the server of this question)
        conditions |= {t for x in (c[0], *c[2]) for t in finder.name_tokens(str(x))}
    of_it = [w for w in words if {w, finder.canonical(w), *(() if count else _meant(w))} & (source | rules)]
    return bool(of_it) and all(w in of_it or _meant(w) & conditions for w in words)      # ("late" alone is of anything: a report, a delivery)


def _source_says(measure: tuple, card: asking.Card) -> set[str]:
    """The words of what is read: the source and its subject; the text on it when its records are counted, the field and the text on it when one is calculated."""
    text = card.said if measure[2].get("agg") == "count" else _about(measure[0])
    return set(finder.name_tokens(card.name)) | finder.index().subjects | set(finder.text_tokens(text)) | set(finder.name_tokens(_field_of(measure, card)))


def _spelled_in(field: str) -> set[str]:
    """(0.21.0) The words of a field as they are written: SIZE_BYTES says "size", which is a unit elsewhere."""
    return {finder.stem(x) for x in re.split(r"[^a-z0-9]+", norm(field)) if x and not x.isdigit()}


def nearest(name: str, measure: tuple, card: asking.Card, defined: list[str]) -> tuple[str, str]:
    """("resolution", the field that was read) when a calculated field does not say a word of its own name: the nearest one was taken, and the answer says it."""
    from supagent.light import several

    field = _field_of(measure, card)
    if card.kind != "index" or not field or measure[2].get("agg") not in LEVELS:
        return "", ""
    known = _source_says(measure, card) | finder.every_token(" ".join(defined)) | {t for c in measure[2].get("only") or [] for x in (c[0], *c[2]) for t in finder.name_tokens(str(x))}
    known |= {t for b in measure[1] for t in finder.name_tokens(b)} | several.RANK
    known |= _spelled_in(field)
    lost = [w for w in asking.words_asked(finder.words_of(asking.without_limit(name))) if w not in asking.CALCULATES and not _meant(w) & known and not values_said(w, card)]
    said = [x for x in re.findall(r"[^\W\d_][\w-]*", name) if finder.stem(norm(x)) in lost]
    return " ".join(said), field if said else ""


_UNDER_WAY = re.compile(r"(?:running|pending|queued?|waiting|in[ _-]progress|processing|blocked|suspended|paused|held|attente|cours|bloque\w*|suspendu\w*)")


_AT_NIGHT = re.compile(r"\blater?\s+(?:last|yesterday|this|in|on|at|tonight|today|morning|afternoon|evening|night)\b")      # (an hour, no delay)


def _wrong_words(text: str) -> list[str]:
    """(0.19.0) The words that say what went wrong, a failure or a delay: "late", "failed"; none in "the runs that did not fail"."""
    from supagent.light import kpis

    plain = norm(text)
    return [] if NOT.search(plain) else [w for w in dict.fromkeys(re.findall(r"[^\W\d_][\w-]*", _AT_NIGHT.sub(" ", plain))) if kpis.went_wrong(w)]


def _counts(w: str, measure: tuple, card: asking.Card, defined: list[str]) -> bool:
    """What is counted is of the same kind as this word: a delay is no failure, and all the records are neither. True when the code cannot tell (LATE_MINUTES > 10,
    PRIORITY = P1): the LLM's reading then stands."""
    from supagent.light import kpis

    kind, how = kpis.went_wrong(w), measure[2]
    if how.get("agg") != "count" or kind == kpis.went_wrong(f"{card.name} {_field_of(measure, card)}") or finder.stem(w) in {t for b in measure[1] for t in finder.name_tokens(b)}:
        return True                                            # (also "runs per error category": a word of the split)
    if any(c[1] == "is" and c[2][0] == "set" and kpis.went_wrong(c[0]) == kind for c in how.get("only") or []):
        return True                                            # (0.22.0) (ERROR_CATEGORY is set: the errors)
    read = of_a_state(how)
    kinds = [{kpis.went_wrong(str(v)) for v in c[2]} - {""} or {kpis.went_wrong(c[0])} for c in read]
    if any(kind in k or "" in k for k in kinds):
        return True
    return any(finder.stem(w) in finder.text_tokens(x) and any(written(v, norm(x)) for c in read for v in c[2]) for x in re.split(r"(?<=[.;:])\s|\n", "\n".join(defined)))      # (the team says so)


_ENDED = re.compile(r"(?:open|opened|closed|unresolved|unfinished|ouverte?s?|fermee?s?|success\w*|succeeded|reussie?s?)")      # (when no state is read at all: STATUS != CLOSED may say "open")


def of_a_state(how: dict[str, Any]) -> list[list[Any]]:
    """The conditions that say in what state the records are: not whose they are (a job, a channel)."""
    from supagent.light.entities import family_of
    from supagent.light.several import is_name

    return [c for c in [*(how.get("only") or []), *(how.get("part") or [])] if (set(finder.name_tokens(c[0])) & finder.STATE_WORDS if c[1] == "!=" else family_of(c[0]) is None and not is_name(c))]


_EVENTS = tuple((re.compile(rf"(?:{rx})\w*"), said) for rx, said in (
    ("start|begin|began|begun|launch|commenc|demarr|lance", "when it started"), ("ended|clos|finish|complet|resol|termine|fini|ferme|clotur", "when it ended"),
    ("updat|modif|amend|chang", "when it was last changed"), ("creat|opened|submit|receiv|ouvert|cree|recu", "when it was created")))
_THEN_WHEN = re.compile(r"(?:\s+(?:and|or|et|ou)\s+[a-z]+)?\s+(?:(?:on|in|during|over|within|before|after|pendant|durant|sur|le|la|the|avant|apres)\s+)*(?:today|yesterday|tonight|this|last|past|previous|since|between|now|hier|aujourd|cette|ce|cet|semaine|mois|"
                        r"depuis|entre|dernier\w*|\d|(?:mon|tues|wednes|thurs|fri|satur|sun)day|lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|january|february|march|april|may|june|july|august|september|october|november|december)\b")


def _of_its_date(how: dict[str, Any], words: Iterable[str]) -> set[str]:
    """The words (stems) that the date says by which this figure is read: closed, of closed_on."""
    from supagent.knowledge import roles

    if not (own := how.get("dated_by")):
        return set()
    said = roles.date_says(own)
    return {finder.stem(t) for t in finder.name_tokens(own)} | {finder.stem(w) for w in words if said and any(s == said and rx.fullmatch(w) for rx, s in _EVENTS)}


def without_state(only: Any, word: str) -> list[Any]:
    """The conditions of a form without the state that its date says: "STATUS = CLOSED", for "closed this week"."""
    return [x for x in (only if isinstance(only, list) else [only] if only else []) if finder.stem(word) not in {finder.stem(t) for t in re.findall(r"[a-z]+", norm(re.split(r"[!=<>]+", str(x))[-1]))}
            and not any(rx.fullmatch(t) and rx.fullmatch(word) for rx, _s in _EVENTS for t in re.findall(r"[a-z]+", norm(str(x))))]


def its_date(name: str, card: asking.Card, q: str, alone: bool) -> tuple[str, str]:
    """(0.22.0) (the word, the date field): "notices closed this week" are those whose closed_on is in this week, whatever the day when they were opened, which is the time of the index. The word says
    what happened, and a period follows it; "the closed notices of this week" are those of a state. `alone`: it is the only figure, else its own name has the word. ("", ""): the time of the index."""
    from supagent.knowledge import roles

    if card.kind != "index":
        return "", ""
    plain, own = norm(q), {finder.stem(t) for t in re.findall(r"[a-z]+", norm(name))}
    dates = {f: {finder.stem(t) for t in finder.name_tokens(f)} for f, kind in card.fields.items() if kind == "date"}
    for m in re.finditer(r"[a-z]{4,}", plain):
        w = m.group(0)
        if not _THEN_WHEN.match(plain[m.end():]) or not (alone or finder.stem(w) in own):
            continue
        said = next((s for rx, s in _EVENTS if rx.fullmatch(w)), "")
        found = [f for f, t in dates.items() if finder.stem(w) in t and (said or _ENDED.fullmatch(w) or w.endswith("ed"))] or ([f for f in dates if said == roles.date_says(f)] if said else [])
        if len(found) == 1:
            return w, found[0]
    return "", ""


_EITHER = re.compile(r"\b([a-z]{4,}) (?:and|or|et|ou) ([a-z]{4,})\b")


def two_events(q: str, card: asking.Card) -> tuple[str, str] | None:
    """(0.22.0) ("opened", "closed") of "notices opened or closed this week", when this index has a date for each: two figures. One was given, by one of the two dates, without a word."""
    from supagent.knowledge import roles

    def dated(w: str) -> str:
        said = next((s for rx, s in _EVENTS if rx.fullmatch(w)), "")
        return its_date(w, card, q, False)[1] or (card.timed if card.timed and (said and said == roles.date_says(card.timed) or finder.stem(w) in {finder.stem(t) for t in finder.name_tokens(card.timed)}) else "")      # (the time of the index, which is not in the list of its dates)
    return next(((m.group(1), m.group(2)) for m in _EITHER.finditer(norm(q)) if (a := dated(m.group(1))) and (b := dated(m.group(2))) and a != b), None)


def not_applied(text: str, measure: tuple, card: asking.Card, defined: list[str]) -> list[str]:
    """["pending"] of "pending failed jobs" when no condition, no source and no field that is read says it: a count never takes the name of a state that the data do not say,
    nor (0.19.0) the one of a delay when it counts failures, or everything."""
    if measure[2].get("agg") != "count":
        return []
    shown = {norm(t) for v in measure[2].get("lines") or [] for t in re.findall(r"[^\W_]+", str(v))}      # (0.22.0) ("by severity, how many critical?": it has its line)
    text = " ".join(w for w in text.split() if norm(w.strip(" ,;:?.!")) not in shown) if shown else text
    if card.kind == "index" and (wrong := [w for w in _wrong_words(text) if not _counts(w, measure, card, defined)]):
        return wrong
    known = _source_says(measure, card) | finder.every_token(" ".join(defined)) | {t for c in [*(measure[2].get("only") or []), *(measure[2].get("part") or [])] for x in (c[0], *c[2]) for t in finder.name_tokens(str(x))}
    known |= {t for f, k in card.fields.items() if k == "date" for t in finder.name_tokens(f)}      # ("tickets opened this week": OPENED_AT)
    known |= _of_its_date(measure[2], re.findall(r"[a-z]+", norm(text)))
    free = card.kind == "index" and not of_a_state(measure[2])
    return [w for w in dict.fromkeys(re.findall(r"[^\W\d_][\w-]*", text)) if (_UNDER_WAY.fullmatch(norm(w)) or free and _ENDED.fullmatch(norm(w))) and not _meant(finder.stem(norm(w))) & known]


_A_RATE = re.compile(r"(?:\b(?:per|par)\s+(?:second|minute|seconde)s?\b|\b(?:rps|qps|tps)\b)(?:\s+(?:at|in|au|a)\s+(?:the\s+|its\s+|l[ea]\s+)?(?:peak|pic|pointe)\b)?")
_AT_PEAK = re.compile(r"\b(?:(?:at|in|au|a)\s+(?:the\s+|its\s+|l[ea]\s+)?)?(?:peaks?|pics?|pointe)\b")
_BESIDE_IT = re.compile(r"(?:\b(?:above|below|under|over|than|to|with|vs|versus|que|de|a|usual)|d')\s*(?:the\s+|its\s+|their\s+|our\s+|la\s+|sa\s+|leur\s+|une\s+|an?\s+)?$")      # ("more than the average": beside what it is put)
_ON_AVERAGE = re.compile(r"\b(?:(?:on|in) average|en moyenne|averages?|mean|moyen(?:ne)?s?)\b")


def on_average(text: str) -> str | None:
    """"On average", "average": what a number of them is asked as. None: it is not, or the average is what they are put beside ("more than the average")."""
    m = _ON_AVERAGE.search(text)
    return m.group(0) if m is not None and not _BESIDE_IT.search(text[:m.start()]) else None


def a_rate(text: str) -> str | None:
    """"Per second at the peak", "per minute"."""
    m = _A_RATE.search(text)
    return m.group(0) if m is not None else None


def not_calculated(q: str, measures: list[tuple[tuple, asking.Card | None]], by: str, asks: str, computed: bool) -> tuple[str, str] | None:
    """(0.19.0) ("per second at the peak", "count") when records are counted or added up and the question asks for something else of them: a rate, their peak, their
    average. The number of a whole day came under the title "requests per second". `by`: what they are split by; None: all that is asked was calculated."""
    if asks or computed or by[:1] == "@" or not measures or any(c is None or c.kind != "index" or m[2].get("agg") not in ("count", "sum", "distinct") for m, c in measures):
        return None
    text, own = norm(q), {t for m, c in measures for t in [*finder.name_tokens(_field_of(m, c)), *finder.name_tokens(c.name)]}
    for rx in (_A_RATE, _AT_PEAK, _ON_AVERAGE):
        if (m := rx.search(text)) is not None and not set(finder.text_tokens(m.group(0))) & own and not (rx is _ON_AVERAGE and _BESIDE_IT.search(text[:m.start()])):
            return " ".join(m.group(0).split()), "each" if by else "sum" if any(x[2].get("agg") == "sum" for x, _c in measures) else "count"
    return None


_OF_A_NAME = re.compile(r"(?:_(?:total|bucket|sum|count|created|seconds|milliseconds|ms|bytes|ratio|percent|percentage|celsius|info))+$", re.I)


def plain(measure: tuple, card: asking.Card, french: bool) -> str:
    """The name of a calculated field when the question has none: "average delivery days"."""
    from supagent.light import kpis
    from supagent.light.entities import is_thing
    from supagent.light.measures import told_of
    from supagent.light.reading import said_by
    from supagent.light.several import is_name

    field, agg = _field_of(measure, card), measure[2].get("agg")
    limits = [c for c in measure[2].get("only") or [] if c[1] in (">", ">=", "<", "<=")]
    if limits and agg == "count":                              # ("LATE records (LATE_MINUTES > 10)")
        name = plain((measure[0], measure[1], {**measure[2], "only": [c for c in measure[2]["only"] if c not in limits]}), card, french)
        return f"{name} ({told_of(limits)})" if name else ""
    only = [c for c in measure[2].get("only") or [] if c[1] != "!="]
    part = measure[2].get("part") or []
    if card.kind == "index" and len(part) == 1 and part[0][1] == "=" and not only:
        kept = " / ".join(str(v) for v in part[0][2][:3])
        return f"{kept}, part de tous" if french else f"{kept}, part of all"
    only = [c for c in only if not is_thing(c[0]) and not is_name(c)]      # ("SHOP / STOCK records": whose they are, not what they are)
    flags = [said_by(c[0]).lower() for c in only if c[1] == "=" and {str(v).lower() for v in c[2]} <= {"true", "yes", "oui", "y"}]
    values = [c for c in only if c[1] == "=" and all(str(v).replace("_", "").isalpha() for v in c[2])]
    if card.kind == "index" and agg == "count" and not field and 1 <= len(only) == len(values) <= 2:      # (0.19.0) "ERROR / TIMEOUT records", "late IN_TRANSIT records", never "value"
        kept = " ".join([*flags, *(" / ".join(str(v) for v in c[2][:3]) for c in values if said_by(c[0]).lower() not in flags)])
        return f"enregistrements {kept}" if french else f"{kept} records"
    if card.kind == "index" and agg == "count" and not field:
        if any(c[1] == "is" and c[2][0] == "set" and kpis.went_wrong(c[0]) == "failed" for c in only):
            return "erreurs" if french else "errors"           # (0.22.0) ERROR_CATEGORY is set: "Records (SHOP) by error category" did not say that they are the errors
        return "enregistrements" if french else "records"
    if card.kind == "metric":                                  # (0.19.0) "grid queue pending tasks", never "the highest value"
        name = _OF_A_NAME.sub("", card.name.replace(":", "_")).replace("_", " ").strip().lower()
        if part:
            return f"{' / '.join(str(v) for c in part for v in c[2][:3])} {name}, " + ("part de tous" if french else "part of all")
        how = {"p95": ("p95", "p95 de"), "median": ("median", "m\u00e9diane de"), "max": ("highest", "maximum de"), "min": ("lowest", "minimum de")}.get(agg or "", ("", ""))[int(french)]
        return f"{how} {name}".strip() + ((" par seconde" if french else " per second") if agg == "per_second" else "") + (f" ({told_of(measure[2]['only'])})" if measure[2].get("only") else "")
    if card.kind != "index" or not field or agg not in LEVELS:
        return ""
    how = {"avg": ("average", "moyenne de"), "sum": ("total", "total de"), "max": ("highest", "maximum de"), "min": ("lowest", "minimum de"), "median": ("median", "m\u00e9diane de"), "p95": ("p95", "p95 de")}[agg][int(french)]
    return f"{how} {said_by(field).lower()}"


_CALCULATED = {"avg": (re.compile(r"\b(?:averages?|mean|avg|moyen(?:ne)?s?)\b"), "average ", " moyen"), "median": (re.compile(r"\bmedian(?:e)?s?\b"), "median ", " m\u00e9dian")}
_HOW_LONG = re.compile(r"\bhow long (?:do|does|did|is|are|was|were)\b(?!.*\b(?:since|been)\b)|(?<!depuis )\bcombien de temps\b|\b(?:quelle|what) (?:est|is) (?:la|the) (?:average |mean )?(?:duree|duration)\b")
_DELAYS = {finder.stem(w) for w in "duration latency elapsed wait waiting delay time duree temps delai attente".split()}
_A_TIME = ("s", "ms", "m", "h", "d", "us", "ns", "min", "minutes", "hours", "days", "microseconds", "nanoseconds")


def calculated(name: str, measure: tuple, q: str, french: bool) -> str:
    """"What is the average?" after the revenue: "average revenue", never "revenue: 131.50 EUR" (the revenue is 600,000)."""
    said = _CALCULATED.get(str(measure[2].get("agg") or ""))
    if said is None or not said[0].search(norm(q)) or said[0].search(norm(name)):
        return name
    return f"{name}{said[2]}" if french else f"{said[1]}{name[:1].lower() + name[1:] if name[1:2].islower() else name}"


def length_of(card: asking.Card) -> str:
    """The field that says how long a record took: DURATION_S before WAIT_MS. "": none."""
    some = [f for f, kind in card.fields.items() if kind == "number" and f in card.idents and (_DELAYS & set(finder.name_tokens(f)) or str(card.units.get(f) or "") in _A_TIME)]
    first = {finder.stem(w) for w in ("duration", "duree", "elapsed")}
    return min(some, key=lambda f: (not first & set(finder.name_tokens(f)), len(f), f), default="")


def no_time(q: str, measures: list[tuple[tuple, asking.Card | None]]) -> asking.Card | None:
    """"How long do the jobs wait?" and nothing that is read is a time (the number of jobs that wait): the first source, to say it. None: one of them is a time, or it is not asked."""
    from superset.extensions import db

    from supagent.light.measures import unit_of
    from supagent.models import KObject

    if not _HOW_LONG.search(norm(q)) or not measures or any(c is None for _m, c in measures):
        return None
    for m, c in measures:
        o = db.session.get(KObject, int(m[0]))
        if o is None or o.kind != "index" and (unit_of(o.name, o.unit) in _A_TIME or _DELAYS & set(finder.name_tokens(o.name))):
            return None
    return measures[0][1]


def _about(ident: int) -> str:
    from superset import db

    from supagent.models import KObject

    o = db.session.get(KObject, int(ident))
    return " ".join(str(x) for x in ((o.description, " ".join(map(str, o.synonyms or []))) if o is not None else ()) if x)
