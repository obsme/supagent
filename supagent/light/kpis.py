"""(0.19.0) The figures nobody drew. Most indices and metrics say by themselves what went wrong: a status with the value FAILED, a flag LATE or
BREACH, an HTTP code 5xx, a server that does not answer. They are made here from what was learned (the fields and their values), with nothing to
configure, and they answer the questions that name no source: "errors", "what failed last night?", "what changed since yesterday?". Before, the LLM
took one source of five for these.

Two kinds: what went wrong (a count of the bad ones) and how much there was (all the records). Those that the team's dashboards show come first."""

from __future__ import annotations

import datetime as dt
import logging
import math
import re
from dataclasses import dataclass, replace
from typing import Any

from superset import db

from supagent.knowledge.words import norm, singular
from supagent.light import finder
from supagent.light import measures as M
from supagent.light.reading import ENOUGH, WEEKS, Reading, Shared, first_of
from supagent.light.window import Window

log = logging.getLogger(__name__)
ASKS = ("went_wrong", "changed")                             # the two answers of this module, kept in the plan as those of light.ops
MOST = 12                                                    # figures read for one answer
WEEK = 7 * 1440                                              # minutes: a longer period has no usual here
OLD = 30                                                     # days without a record: the source is not read
_STATUS = {finder.stem(w) for w in "status state result outcome etat statut resultat severity".split()}
_CODE = {"code", "status_code", "http_code", "http_status", "response_code", "statuscode"}
_FAIL = re.compile(r"(?:^|[ _-])(?:fail\w*|fatal|errors?|err|ko|nok|time[ _-]?out|timed[ _-]?out|abort\w*|crash\w*|killed|denied|refused|unhealthy|critical|broken|echecs?|echoue\w*|erreurs?|en erreur|plante\w*)(?:$|[ _-])")
_LATE = re.compile(r"(?:^|[ _-])(?:late|overdue|delayed|breach\w*|missed|expired|en retard|retard\w*|depasse\w*)(?:$|[ _-])")
_YES = ("true", "yes", "y", "1", "oui")


@dataclass(frozen=True)
class Kpi:
    name: str                                                # "pricing: ERROR or TIMEOUT"
    measure: tuple[int, tuple[str, ...], Any]                # as measures.py reads it, frozen as JSON would keep it
    split: str                                               # the field that says who: JOB, APPLICATION
    kind: str                                                # what went wrong: "failed", "late"; "": how much there was
    weight: float
    since: str = ""                                          # its first record: no usual before


# not finished yet: a record leaves such a status, those of last week have left it
_PASSING = re.compile(r"(?:running|pending|queued|waiting|in[ _-]?progress|processing|submitted|scheduled|started|starting|open|opened|new|en[ _-]cours|en[ _-]attente|ouvert\w*|nouveau\w*|"
                      r"in[ _-]?transit|en[ _-]transit|on[ _-]?hold|to[ _-]?do|assigned|unassigned|unresolved|awaiting\w*|(?:pending|waiting)[ _-]\w+|shipping|underway|on[ _-]the[ _-]way)")


def passing(agg: Any) -> str:
    """(0.19.0) "RUNNING" when a count keeps only records that are not finished: with the weeks before it cannot be compared. "": nothing of this."""
    some = [c for k in ("only", "part") for c in (agg.get(k) or [])] if isinstance(agg, dict) and agg.get("agg") == "count" and not agg.get("stays") else []
    return next((", ".join(map(str, c[2])) for c in some if c[1] == "=" and c[2] and all(_PASSING.fullmatch(norm(str(v))) for v in c[2])), "")


_DAY_LABEL = re.compile(r"[DJTWSMQY](?:[+-]\d{1,3})?", re.I)
_OF_A_DAY = {finder.stem(w) for w in "day days date label position offset business cob week month jour jours libelle semaine mois".split()}


def moves(agg: Any, where: dict[str, str] | None = None) -> bool:
    """(0.20.1) POSITION_LABEL = D, or D-1: a day as it is said today. Last week's records had this label last week, and have another one now: with them it is not compared ("2,112, not
    there before", every morning)."""
    some = [c for k in ("only", "part") for c in (agg.get(k) or [])] if isinstance(agg, dict) else []
    some = [*some, *([k, "=", [v]] for k, v in (where or {}).items())]
    return any(c[1] == "=" and c[2] and set(finder.name_tokens(str(c[0]))) & _OF_A_DAY and all(_DAY_LABEL.fullmatch(str(v)) for v in c[2]) for c in some)


def bad(values: list[str]) -> list[tuple[str, list[str]]]:
    """[("failed", the values that say a failure), ("late", those that say a delay)], among the values of a status."""
    known = [(v, norm(str(v)).replace("/", " ")) for v in values if str(v).strip()]
    failed = [v for v, plain in known if _FAIL.search(plain)]
    return [x for x in (("failed", failed), ("late", [v for v, plain in known if v not in failed and _LATE.search(plain)])) if x[1]]


def went_wrong(name: str) -> str:
    """"failed" or "late": what this word, this value or the name of this field says that went wrong. "": nothing of it."""
    plain = norm(name).replace("_", " ").replace("-", " ")
    return "failed" if _FAIL.search(plain) else "late" if _LATE.search(plain) else ""


def is_state(c: list[Any]) -> bool:
    """FAILED, LATE = true: how the records ended, a part of what a figure is. A zone, a channel, a country say whose they are: they are of one question."""
    return bool(set(finder.name_tokens(c[0])) & finder.STATE_WORDS or went_wrong(c[0]) or any(went_wrong(str(v)) for v in c[2]) or {str(v).lower() for v in c[2]} <= {"true", "false", "yes", "no"})


def index_names(sources: set[int]) -> dict[str, str]:
    """The same short names wherever an index is named: those of all the indices that are known."""
    from supagent.models import KObject

    return short_names([n for (n,) in db.session.query(KObject.name).filter(KObject.kind == "index", KObject.gone_at.is_(None), KObject.source_id.in_(sorted(sources) or [0]))])


def short_names(names: list[str]) -> dict[str, str]:
    """{index: its name without what they all begin with}: platform-prod-batch is "batch"."""
    parts = {n: re.split(r"[-_.]", n) for n in names}
    out = {}
    for n, own in parts.items():
        keep = 0
        while keep < len(own) - 1 and sum(p[:keep + 1] == own[:keep + 1] for p in parts.values()) > max(2, len(names) / 2):
            keep += 1
        out[n] = n[len("-".join(own[:keep])) + 1:] if keep else n
    return out


def _who(fields: dict[str, Any], name: str) -> str:
    """The field that says which one: named as the index itself (REPORT, of the reports), JOB, else the application, the server, the first with few names."""
    from supagent.light.entities import family_of

    def many(o: Any) -> int:
        return int((o.stats or {}).get("cardinality") or 0)

    def is_key(o: Any) -> bool:                                # (one record each: a ticket's number says who of nobody)
        top = (o.stats or {}).get("top") or []
        return bool(top) and isinstance(top[0], (list, tuple)) and len(top[0]) > 1 and many(o) > 5 and float(top[0][1] or 0) <= 2
    own, some = set(finder.name_tokens(name)), {f: o for f, o in fields.items() if 1 < many(o) <= 500 and not is_key(o)}
    subject = next((f for f in some if len(t := set(finder.name_tokens(f)) - {"name", "id"}) == 1 and t <= own | {"job"}), "")
    if subject:
        return subject
    for family in (family_of("application"), family_of("server")):
        if family is not None and (f := next((f for f in some if family_of(f) == family), "")):
            return f
    return next((f for f, o in some.items() if int(o.stats["cardinality"]) <= 50 and not _STATUS & set(finder.name_tokens(f)) and "error" not in finder.name_tokens(f)), "")


def _ended(stats: dict[str, Any], now: dt.datetime) -> bool:
    end = str((stats.get("time_range") or ["", ""])[1] or stats.get("data_to") or "")
    try:
        return bool(end) and dt.datetime.fromisoformat(end[:16]) < now - dt.timedelta(days=OLD)
    except ValueError:
        return False


_BOOK: dict[Any, list[Kpi]] = {}


def book(sources: set[int], now: dt.datetime) -> list[Kpi]:
    """Every figure that what was learned gives, the ones the team looks at first."""
    ix = finder.index()
    key = (id(ix), tuple(sorted(sources)), now.date())
    if key not in _BOOK:
        if len(_BOOK) > 20:
            _BOOK.clear()
        _BOOK[key] = sorted([*_of_indices(sources, now, ix), *_of_metrics(sources, ix)], key=lambda k: -k.weight)
    return _BOOK[key]


def _of_indices(sources: set[int], now: dt.datetime, ix: Any) -> list[Kpi]:
    from supagent.models import KObject

    some = db.session.query(KObject).filter(KObject.kind == "index", KObject.gone_at.is_(None), KObject.source_id.in_(sorted(sources) or [0])).all()
    some = [o for o in some if (o.stats or {}).get("time_field") and (o.stats or {}).get("docs") != 0 and not _ended(o.stats or {}, now)]
    fields: dict[tuple[int, str], dict[str, Any]] = {}
    for f in db.session.query(KObject).filter(KObject.kind == "field", KObject.gone_at.is_(None), KObject.source_id.in_({o.source_id for o in some} or {0}),
                                              KObject.parent.in_([o.name for o in some])) if some else ():
        fields.setdefault((f.source_id, f.parent), {})[f.name] = f
    short, out = short_names([o.name for o in some]), []
    for o in some:
        own = fields.get((o.source_id, o.name)) or {}
        at = ix.place_at.get((o.source_id, "index", o.name), -1)
        weight = math.log10(10 + int(o.stats.get("docs") or 0)) * (ix.place_boost.get(at, 1.0) if at >= 0 else 1.0)
        split = _who(own, o.name)

        def kpi(name: str, only: list[list[Any]], kind: str, o: Any = o, split: str = split, weight: float = weight) -> Kpi:
            return Kpi(name, (o.id, (), {"agg": "count", "only": only, "part": [], "sure": True}), split, kind, weight, str((o.stats.get("time_range") or [""])[0] or "")[:16])
        out.append(kpi(short[o.name], [], ""))
        status = min((f for f in own.values() if _STATUS & set(finder.name_tokens(f.name)) and (f.stats or {}).get("values")), key=lambda f: (len(finder.name_tokens(f.name)), f.name), default=None)
        said = set()
        for kind, values in bad([str(v) for v in status.stats["values"]]) if status is not None else ():
            out.append(kpi(f"{short[o.name]}: {' / '.join(values[:3])}", [[status.name, "=", values]], kind))
            said |= {t for v in values for t in finder.name_tokens(v)}
        for f in own.values():
            yes = next((v for v in (f.stats or {}).get("values") or [] if str(v).lower() in _YES), None)
            if (kind := went_wrong(f.name)) and (str(f.data_type or "").lower() == "boolean" or yes is not None) and not said & set(finder.name_tokens(f.name)):
                out.append(kpi(f"{short[o.name]}: {f.name}", [[f.name, "=", [str(yes) if yes is not None else "true"]]], kind))
    return out


# (0.19.1) how it goes with something, no figure being named: "anything weird with the orders?", "a problem with the reports", "how are the jobs today?"
_HOW_IS_IT = re.compile(r"\b(?:strange|odd|weird|bizarre|etrange|anormal\w*|abnormal\w*|unusual|inhabituel\w*|suspicious|suspect\w*|funny|louche|going on|happening|se passe)\b|"
                        r"\bwhat(?:'s| is) up with\b|\b(?:anything|something|any news|news|quoi de neuf|quelque chose|rien) (?:new |nouveau )?(?:on|about|with|sur|avec|pour|du cote de)\b|\bca (?:va|roule|tourne)\b|\bfait des siennes\b|"
                        r"\b(?:problems?|issues?|troubles?|wrong|concerns?|problemes?|soucis?|cloche) (?:with|on|in|about|avec|sur|dans)\b|\bhow (?:is|are|was|were|did|does|do)\b|\bhow's\b|"
                        r"\bcomment (?:va|vont|se portent?|ca va)\b|\b(?:is|are|was|were|est|sont)\b.*\b(?:ok|okay|fine|healthy|normal|alright|all right|normales?|normaux)\W*(?:$|\b(?:today|yesterday|now|last|this|hier|aujourd|ce|cette)\b)")
# "did the night batch finish ok?", "le batch s'est bien passe ?": the same question; whether it is over is asked too
_IS_OVER = re.compile(r"^\W*(?:(?:ok|and|so|hi|hello|et|alors|bonjour|salut|est[- ]ce que)\W+)*(?:(?:did|have|has) (?:the|all|our|my|every|those|these)\b.*\b(?:finish\w*|complet\w*|end(?:ed)?|run|ran|pass(?:ed)?|succeed\w*|go(?:ne)?|went|work(?:ed)?|done)\b|"
                      r"did (?:we|you|they) (?:finish|complete)\b.*|(?:is|are|was|were) (?:the|all|our|my)\b.*\b(?:finished|completed?|done|over)\b|(?:les?|la|l'|mes|nos|tous)\b.*\b(?:(?:s'est|c'est|se sont|est|sont|ont|a) (?:bien |tous |ils? |elles? )*(?:pass|fini|termin|tourn|march|aboutis?)\w*|"
                      r"(?:il|ils|elles?) (?:est|sont|a|ont) (?:bien )?(?:fini|termin|pass)\w*)|"
                      r"(?:is|are|was|were|did|do|does)\b.*\b(?:on|in) (?:time|schedule)\b|.*\b(?:a l'heure|dans les temps|a temps)\b)")
OF_HOW = {finder.stem(w) for w in """finish finished finishes complete completed completes ended succeed succeeded passed gone went ran worked fini finie finis finies termine terminee termines terminees passe passes passee tourne marche abouti aboutis bien correctly
    correctement properly successfully normally normalement okay well time schedule heure horaire horaires nightly daily night overnight nocturne nocturnes quotidien quotidienne quotidiens quotidiennes every fail failed fails failing se s we us they he she
    strange odd weird bizarre etrange anormal anormale abnormal abnormally unusual inhabituel inhabituelle suspicious suspect funny louche going on happening passe problem problems issue issues trouble
    troubles wrong concern concerns probleme problemes souci soucis cloche with about avec how is are was were did does comment va vont portent ok okay fine healthy normal alright normale normaux normales anything something nothing
    everything all quelque chose rien tout there have has had seem seems look looks doing going est sont y a t il ils elle elles on the in what up any new news neuf nouveau quoi de ca cela sienne siennes fait roule cote du pour""".split()}
_NOT_THIS = re.compile(r"\bhow (?:many|much|long|often|old|far|big|fast|late|full|slow)\b|\b(?:why|when|which|who|where|compare\w*|than|versus|vs|average|pourquoi|quand|quels?|quelles?|combien)\b")


def subjects(sources: set[int], now: dt.datetime) -> list[str]:
    """(0.19.1) The subjects that "anything unusual in the orders?" can be asked of: the indices with a figure of what goes wrong, those the team looks at first."""
    every = book(sources, now)
    wrong = {k.measure[0] for k in every if k.kind}
    return list(dict.fromkeys(k.name for k in every if not k.kind and k.measure[2].get("sure") and k.measure[0] in wrong))


def of_subject(sources: set[int], now: dt.datetime, q: str, words: list[str], places: dict[str, Any]) -> tuple[str, list[Kpi], list[str]] | None:
    """(the subject, its number and what goes wrong in it, a word that nothing there says) when a question asks how one subject goes, and nothing more precise. None: another question, or nothing says what goes wrong there."""
    from supagent.light.entities import is_thing

    plain = norm(q.replace("\u2019", "'"))
    left = [w for w in words if w not in OF_HOW and w not in finder.ASKING and w not in OF_ALL or w in finder.index().index_words and _named(w, plain)]
    from supagent.light import steps

    if steps.which_way(q)[0]:                                  # ("did the runs go down this week?" asks for two numbers, not whether they are over)
        return None
    over = _IS_OVER.search(plain) is not None
    delays = [w for w in left if went_wrong(w) == "late"] if over else []      # (0.19.1) "did the batch finish late?", of batches that say no delay: how they ended, and that; never the late reports in their place
    left = [w for w in left if w not in delays]
    if not left or any(went_wrong(w) for w in left) or not (over or _HOW_IS_IT.search(plain)) or _NOT_THIS.search(plain) or any(not is_thing(f[2]) and f[0] == "field" and is_status(f[2]) for some in places.values() for f in some):
        return None
    every, lost = book(sources, now), []
    whole = [k for k in every if not k.kind and k.measure[2].get("sure")]
    said = [k for k in whole if all((finder.meaning(w) | {w}) & set(finder.name_tokens(k.name)) for w in left)]
    if not said and len(left) > 1:                             # ("the regulatory reports": the index of the reports, whose description or fields say regulatory)
        some = [k for k in whole if any((finder.meaning(w) | {w}) & set(finder.name_tokens(k.name)) for w in left)]
        told_ = {o.id: set(finder.text_tokens(f"{o.name} {o.description or ''} {' '.join(map(str, (o.stats or {}).get('fields') or []))}")) for o in db.session.query(_object()).filter(_object().id.in_([k.measure[0] for k in some] or [0]))}
        said = [k for k in some if all((finder.meaning(w) | {w}) & told_[k.measure[0]] for w in left)]
        if not said and len(some) == 1 and len(unsaid := [w for w in left if not (finder.meaning(w) | {w}) & set(finder.name_tokens(some[0].name))]) == 1:
            said, lost = some, unsaid                          # (nothing there says it: the answer says that it is of all of them)
    if not said:
        return None
    best = max(said, key=lambda k: (len(set(left) & set(finder.name_tokens(k.name))), -len(set(finder.name_tokens(k.name)) - {x for w in left for x in finder.meaning(w) | {w}}), k.weight))
    own = [k for k in every if k.kind and k.measure[0] == best.measure[0]]
    if delays and any(k.kind == "late" for k in own):
        return None
    lost += delays
    best = replace(best, measure=(*best.measure[:2], {**best.measure[2], "over": True})) if over else best
    if over and own and (status := next((c for k in own for c in k.measure[2]["only"] if is_status(c[0])), None)) is not None:
        o = db.session.query(_object()).filter(_object().kind == "field", _object().parent == db.session.get(_object(), best.measure[0]).name, _object().name == status[0], _object().gone_at.is_(None)).first()
        going = [str(v) for v in ((o.stats or {}).get("values") or [] if o is not None else []) if _PASSING.fullmatch(norm(str(v)))]
        own += [replace(best, name=f"{best.name}: {' / '.join(going[:3])}", measure=(best.measure[0], (), {"agg": "count", "only": [[status[0], "=", going]], "part": [], "sure": True, "going": True}), split="", kind="going")] if going else []
    return (best.name, [best, *own][:MOST], lost) if own else None


def _named(w: str, plain: str) -> bool:
    """"The runs", "with the parcel runs": things; "is everything running?" is a verb."""
    return any(finder.stem(x) == w for m in re.finditer(r"\b(?:the|our|my|all|with|on|is|are|was|were|did|have|les?|la|des|du|nos|mes|avec|sur) (?!(?:it|they|we|you|i|he|she|this|that|there|every\w*|any\w*|some\w*|nothing)\b)(?:(?:the|our|my|les?|la|nos|mes) )?([a-z]+)(?: ([a-z]+))?", plain) for x in m.groups() if x and not x.endswith("ing"))


def one_subject(last: dict[str, Any]) -> bool:
    """Whether the answer before said how one subject goes (of_subject): its number first, then what goes wrong in it."""
    some = last.get("measures") or []
    return (last.get("plan") or {}).get("asks") == "went_wrong" and bool(some) and isinstance(some[0][2], dict) and not some[0][2].get("only") and bool(some[0][2].get("sure")) and len({int(m[0]) for m in some}) == 1


def who_of(o: Any) -> str:
    """The field of an index that says who or what its records are of: REPORT, JOB. "": none."""
    from supagent.models import KObject

    fields = {f.name: f for f in db.session.query(KObject).filter(KObject.kind == "field", KObject.gone_at.is_(None), KObject.source_id == o.source_id, KObject.parent == o.name)}
    return _who(fields, o.name)


def is_status(name: str) -> bool:
    """A state (STATUS, SEVERITY): "failed orders" names a figure, "the orders of Germany" does not."""
    return bool(_STATUS & set(finder.name_tokens(name)))


def says_status(word: str) -> bool:
    """(0.22.0) A word of a question that means a state, in the plural too: "statuses", "severities"."""
    return is_status(word) or bool(_STATUS & finder.meaning(finder.stem(norm(word))))


def _of_metrics(sources: set[int], ix: Any) -> list[Kpi]:
    """The counters with a status or an HTTP code: only those that a dashboard shows, among the thousands of an exporter; and the servers that do not answer."""
    from supagent.light import resources
    from supagent.models import KObject

    out: list[Kpi] = []
    seen: set[str] = set()
    names = {n for n in {*_CODE, *_STATUS, "result", "outcome", "state"}}
    rows = db.session.query(KObject).filter(KObject.kind == "label", KObject.gone_at.is_(None), KObject.source_id.in_(sorted(sources) or [0]),
                                            db.func.lower(KObject.name).in_(sorted(names))).all()
    held = {o.name for o in db.session.query(KObject).filter(KObject.kind == "index", KObject.gone_at.is_(None), KObject.source_id.in_(sorted(sources) or [0]))}
    subjects = [frozenset(finder.name_tokens(n)) for n in held]
    for f in sorted(rows, key=lambda f: f.source_id):
        at = ix.place_at.get((f.source_id, "metric", finder.histogram(f.parent)), -1)
        shown = ix.place_boost.get(at, 1.0) if at >= 0 else 0.0
        if shown <= 1.0 or f.parent in seen:
            continue
        o = db.session.query(KObject).filter_by(kind="metric", name=f.parent, source_id=f.source_id).filter(KObject.gone_at.is_(None)).first()
        if o is None or not (o.metric_type == "counter" or o.name.endswith("_total") and o.metric_type != "gauge"):
            continue
        values = [str(v) for v in (f.stats or {}).get("values") or []]
        found = [("failed", [v for v in values if re.fullmatch(r"5(?:\d\d|xx)", v)])] if f.name.lower() in _CODE else bad(values)
        own = frozenset(finder.name_tokens(f.parent)) - {"total", "count"}
        if any(own <= s for s in subjects):                    # (the runs are in an index too, one by one: said once)
            continue
        others = {x.name: x for x in db.session.query(KObject).filter_by(kind="label", parent=f.parent, source_id=f.source_id).filter(KObject.gone_at.is_(None))}
        for kind, some in [x for x in found if x[1]]:
            seen.add(f.parent)
            out.append(Kpi(f"{f.parent}: {f.name} {' / '.join(some[:3])}", (o.id, (), {"agg": "count", "only": [[f.name, "=", some]], "part": []}), _who(others, f.parent), kind, 5.0 * shown))
    for ident, key, way in resources.find([k for k, r in resources.RESOURCES.items() if r.wrong[0]], {}, sources):
        how, r = resources.measure(ident, key, way, [], False, False)[2], resources.RESOURCES[key]
        also = resources.elsewhere(key, ident, sources)
        out.append(Kpi(key, (ident, (), {**how, "title": r.title, **({"also": also} if also else {})}), "" if r.limit else "server", "failed", 6.0))
    return out


_SAY = {
    "wrong none": ("**Nothing went wrong** in the {n} figures I read, {when}.", "**Rien d\u2019anormal** dans les {n} chiffres lus, {when}."),
    "wrong usual": ("**Nothing is above its usual**, {when}: {n} of the {of} figures have some, as many as every day.", "**Rien au-dessus de l\u2019habituel**, {when} : {n} chiffres sur {of} en ont, autant que d\u2019habitude."),
    "wrong odd": ("**{n} of the {of} figures are above their usual**, {when}: {what}.", "**{n} chiffres sur {of} sont au-dessus de l\u2019habituel**, {when} : {what}."),
    "wrong odd one": ("**{what}** is above its usual, {when}; the other {of} figures are not.", "**{what}** est au-dessus de l\u2019habituel, {when} ; les {of} autres chiffres non."),
    "wrong odd alone": ("**{what}** is above its usual, {when}.", "**{what}** est au-dessus de l\u2019habituel, {when}."),
    "none of": ("None: {what}.", "Aucun : {what}."),
    "over yes": ("**Yes**: {n} records in {name}, {when}, none failed and none still running.", "**Oui** : {n} enregistrements dans {name}, {when}, aucun en \u00e9chec, aucun encore en cours."),
    "over no": ("**Not all of them**, {when}: {what}, of the {n} in {name}.", "**Pas tous**, {when} : {what}, sur les {n} de {name}."),
    "goes well": ("**Nothing unusual** in {name}, {when}.", "**Rien d\u2019inhabituel** dans {name}, {when}."),
    "goes none": ("**No record** in {name}, {when}: nothing says how it goes.", "**Aucun enregistrement** dans {name}, {when} : rien ne dit comment \u00e7a va."),
    "seen last": ("The last one: {when} ({ago}).", "Le dernier : {when} ({ago})."), "seen never": ("None in the last {n} days either.", "Aucun non plus ces {n} derniers jours."),
    "goes odd": ("**Unusual** in {name}, {when}: {what}.", "**Inhabituel** dans {name}, {when} : {what}."),
    "changed none": ("**Nothing moved much** between {then} and {when}, in the {n} figures I read.", "**Rien n\u2019a beaucoup boug\u00e9** entre {then} et {when}, dans les {n} chiffres lus."),
    "changed": ("**{n} of the {of} figures moved** between {then} and {when}.", "**{n} chiffres sur {of} ont boug\u00e9** entre {then} et {when}."),
    "same": ("About the same: {what}.", "\u00c0 peu pr\u00e8s pareil : {what}."),
    "not read": ("**{n} of {of} figures could not be read**: {what}.", "**{n} chiffres sur {of} n\u2019ont pas pu \u00eatre lus** : {what}."),
    "what": ("What", "Quoi"), "count": ("Count", "Nombre"), "usual": ("Usually", "D\u2019habitude"), "who": ("Mostly", "Surtout"), "change": ("Change", "\u00c9cart"),
    "title": ("Figures read", "Chiffres lus"), "more": ("Ask for one of them to see more, for example: *why {what} {when}?*", "Demandez l\u2019un d\u2019eux pour en savoir plus, par exemple : *pourquoi {what} {when} ?*"),
}


def told(key: str, french: bool, **kw: Any) -> str:
    return _SAY[key][int(french)].format(**kw)


_ONLY_LATE = re.compile(r"\b(?:late|delay\w*|overdue|breach\w*|retards?)\b")
_ONLY_FAILED = re.compile(r"\b(?:fail\w*|echec\w*|echou\w*|plant[ee]\w*)\b")


def chosen(sources: set[int], now: dt.datetime, asks: str, q: str = "", where: dict[str, str] | None = None) -> list[Kpi]:
    """The figures of one answer: "what is late?" is no question about the failures."""
    plain = norm(q)
    late, failed = bool(_ONLY_LATE.search(plain)), bool(_ONLY_FAILED.search(plain))
    kinds = ("", "failed", "late") if asks == "changed" else ("late",) if late and not failed else ("failed",) if failed and not late else ("failed", "late")
    servers = bool(_SERVERS & set(finder.words_of(plain)))
    every = holding(book(sources, now), where) if where else book(sources, now)
    return [k for k in every if k.kind in kinds and (not servers or k.split == "server" or not k.measure[2].get("sure") and k.measure[2].get("agg") == "resource")][:MOST]


MOVED = re.compile(r"\b(?:(?:got|gets?|getting|became|become) (?:worse|better)|(?:is|are) (?:worse|better) (?:than|since|today|now|this)|worsen\w*|deteriorat\w*|degrad\w*|improv\w*|empir\w*|amelior\w*)\b")
_WORST = re.compile(r"\b(?:worst|worse|pires?|most problematic|problematic|weakest|troubled|least reliable|worsen\w*|deteriorat\w*|degrad\w*|empir\w*)\b|\b(?:most|plus de|plus d') ?(?:problems?|issues?|troubles?|incidents?|problemes?|soucis?)\b")
_BEST = re.compile(r"\b(?:best|better|healthiest|most reliable|meilleure?s?|plus fiables?|improv\w*|amelior\w*)\b")
_BESIDE = re.compile(r"\b(?:compare[ds]?|comparez|comparer|comparison|versus|vs|difference between|difference entre|which (?:one|of)|laquelle|lequel|(?:better|worse) than|(?:mieux|pire) que)\b")
_NO_FIGURE = {finder.stem(w) for w in """one ones worst worse best better healthiest weakest problematic troubled reliable least most got get gets getting became become worsened worsening deteriorated deteriorating degraded improved improving compare compared comparez comparer
comparison versus vs difference between and or with problem problems issue issues trouble troubles incident incidents since from yesterday today pire pires meilleur meilleure meilleurs fiable plus moins empire empirer ameliore amelioree
degradee entre et ou avec probleme problemes souci soucis depuis hier""".split()}


def of_things(sources: set[int], now: dt.datetime, plain: str, words: list[str], places: dict[str, list[tuple]], by: list[str] = ()) -> tuple[str, list[str], str, list[tuple], bool] | None:
    """(the source, the names of its figures, the field of the things, the measures, the worst first) of a question that names things and no figure:
    "the worst region", "SHOP vs STOCK". None: a figure is named, or one thing only."""
    left = [w for w in words if w not in _NO_FIGURE and w not in finder.ASKING and not any(w in finder.name_tokens(p) for p in places)]
    held: dict[tuple[int, str, str], set[str]] = {}
    for name, found in places.items():
        for how, source, f, parent, value in found:
            if how == "field":
                held.setdefault((source, parent, f), set()).add(str(value))
    left = left or [finder.stem(norm(b)) for b in by[:1]]      # ("which report is the worst?": a word that every question may have)
    beside = bool(_BESIDE.search(plain)) and len(places) > 1 and not [w for w in left if w not in _NO_FIGURE]
    rank = len(left) == 1 and not places and (_WORST.search(plain) or _BEST.search(plain))
    if not beside and not rank:
        return None
    every = book(sources, now)
    for k in every:                                            # the ones the team looks at first come first
        if k.kind not in ("failed", "late") or not isinstance(k.measure[2], dict) or k.measure[2].get("agg") != "count" or not k.measure[2].get("sure"):
            continue
        o = db.session.get(_object(), k.measure[0])
        all_ = next((x for x in every if x.kind == "" and x.measure[0] == k.measure[0]), None)
        if o is None or all_ is None:
            continue
        if beside:
            field, some = next(((f, v) for (s, i, f), v in held.items() if s == o.source_id and i == o.name and len(v) == len(places)), ("", set()))
        else:
            names = [n for (n,) in db.session.query(_object().name).filter_by(source_id=o.source_id, kind="field", parent=o.name).filter(_object().gone_at.is_(None))]
            noun = next((w for w in re.findall(r"[a-z_]+", plain) if finder.stem(w) == left[0]), left[0])
            field, some = M._alike(singular(noun), names) or M._alike(noun, names) or next((n for n in names if left[0] in finder.name_tokens(n)), ""), set()
        if not field:
            continue
        only = [[field, "=", sorted(some)]] if some else []
        measures = [(x.measure[0], [field], {**{a: b for a, b in x.measure[2].items() if a != "sure"}, "only": [*x.measure[2]["only"], *only]}) for x in (all_, k)]
        short = all_.name
        names_ = [short, f"{'/'.join(v.lower() for v in k.measure[2]['only'][0][2][:2])} {short}"]
        if MOVED.search(plain):                                # (which one got worse: more of them, not a larger part)
            names_, measures = names_[1:], measures[1:]
        return o.name, names_, field, measures, beside or bool(_WORST.search(plain))
    return None


def _object() -> Any:
    from supagent.models import KObject

    return KObject


def called(k: Kpi | str, french: bool) -> str:
    from supagent.light.resources import RESOURCES

    name = k if isinstance(k, str) else k.name
    return RESOURCES[name].wrong[int(french)] if name in RESOURCES and RESOURCES[name].wrong[0] else name


def holding(some: list[Kpi], where: dict[str, str]) -> list[Kpi]:
    """The figures that can be limited to this thing: their source has a field of its kind ("what changed for SHOP?")."""
    has = with_field({k.measure[0] for k in some}, list(where))
    return [k for k in some if k.measure[0] in has]


def with_field(idents: set[int], names: list[str]) -> set[int]:
    """Those of these objects whose source has a field or a label of this name, or of its kind (application, APP_NAME)."""
    from supagent.light.entities import family_of
    from supagent.models import KObject

    keys = {k.lower() for k in names}
    families = {f for k in names if (f := family_of(k)) is not None}
    of = {o.id: o for o in db.session.query(KObject).filter(KObject.id.in_(idents or {0}))}
    has: dict[tuple[int, str], bool] = {}
    for f in db.session.query(KObject).filter(KObject.kind.in_(("field", "label")), KObject.gone_at.is_(None), KObject.parent.in_([o.name if o.kind != "field" else o.parent for o in of.values()] or [""])):
        if f.name.lower() in keys or family_of(f.name) in families:
            has[(f.source_id, f.parent)] = True
    return {i for i, o in of.items() if has.get((o.source_id, o.name if o.kind != "field" else o.parent))}


def measures_of(some: list[Kpi]) -> tuple[list[tuple[int, list[str], dict[str, Any]]], list[str]]:
    """As an answer keeps them, to be asked again for another day: the measures, their names."""
    return [(k.measure[0], [], {**k.measure[2], "split": k.split, "since": k.since}) for k in some], [k.name for k in some]


def _value(r: Reading, how: dict[str, Any]) -> float | None:
    from supagent.light.asking import within

    if how.get("limit"):                                       # (servers: how many of them)
        return float(sum(1 for v in r.every.values() if within(v, tuple(how["limit"])))) if r.every else None
    if r.zero or r.status in ("quiet",):
        return 0.0
    return sum(r.every.values()) if r.every else None


def _last_seen(username: str, measure: tuple, shared: Shared, french: bool) -> str:
    """When the last record came, of a source that has none in the period."""
    from supagent.light import ops

    w = Window(ops.back(shared.now, ops.LONG).start, shared.now, "")
    got = M.together(username, [(int(measure[0]), lambda obj: M.edges(obj, Shared(w, shared.now, where=shared.where, exact=True), {"agg": "count", "only": [], "part": []}))], 5.0)[0][1]
    if not got or "" not in got:
        return told("seen never", french, n=ops.LONG) if got is not None else ""
    at = got[""][1]
    return told("seen last", french, when=ops.day_of(at, french, at.time() != dt.time()), ago=ops.since(at, shared.now, french))


def read(username: str, measures: list[tuple[int, list[str], Any]], plan: Any, shared: Shared, seconds: float) -> Any:
    """Each figure over the period, against its usual (what went wrong) or against the day before (what changed)."""
    from supagent.light import say
    from supagent.light.asking import within
    from supagent.light.ops import Found

    french, w = plan.french, shared.window
    changed = plan.asks == "changed"
    hows = [{k: v for k, v in how.items() if k not in ("split", "since")} for _i, _b, how in measures]
    then = Shared(plan.other, shared.now, where=shared.where, exact=True) if changed and plan.other is not None else None
    jobs: list[tuple] = []
    for (ident, _b, how), own in zip(measures, hows):          # the names give the total too: one query for both
        jobs.append((ident, [how["split"]] if how.get("split") and not changed else [], {**own, "all": 1000}, shared, not changed and not own.get("sure") and not own.get("limit")))
    jobs += [(ident, [], how, then, False) for (ident, _b, _h), how in zip(measures, hows)] if then is not None else []
    dated_ = [n for n, h in enumerate(hows) if h.get("sure") and not changed and w.minutes <= WEEK]
    back = Shared(Window(w.before(WEEKS).start.replace(minute=0), w.start, ""), shared.now, where=shared.where, exact=True)
    jobs += [(measures[n][0], ["@hour"], {**hows[n], "all": 2000}, back, False) for n in dated_]      # the weeks before, in one query each
    got = M.read_each(username, jobs, seconds)
    first, second = got[:len(measures)], got[len(measures):2 * len(measures)] if then is not None else []
    past = dict(zip(dated_, got[len(measures) + len(second):]))
    rows, lost, zero, table = [], [], [], []
    count, over = 0.0, not changed and any(h.get("over") for h in hows)
    whole = not changed and any(h.get("sure") and not h.get("only") for h in hows)      # (0.19.1) how one subject goes (of_subject): its number is read too
    for n, (name, r) in enumerate(zip(plan.names, first)):
        r.called = called(name, french)
        if shared.where and r.note:                            # (nothing in it says SHOP: it is no figure of SHOP)
            continue
        v = _value(r, hows[n])
        if v is None and r.status in ("empty", "stale"):       # (nothing at all in this source these days: no zero, no failure)
            lost += [] if r.status == "empty" else [(r.called, r.reason)]
            continue
        if v is None:
            lost.append((r.called, r.reason or r.status))
            continue
        usual = _usual(past[n], r.window or w, str(measures[n][2].get("since") or "")) if n in past else sum(x.usual or 0.0 for x in r.lines) if r.lines and not changed and not hows[n].get("limit") and any(
            x.usual is not None for x in r.lines) else None
        b = _value(second[n], hows[n]) if second else None
        if changed:
            if b is None:
                continue
            rows.append((abs(v - b) / math.sqrt(max(v + b, 1.0)), r.called, v, b, "", abs(v - b) > max(2.0, 0.1 * max(v, b)) and abs(v - b) > 2 * math.sqrt(max(v + b, 1.0)), r))
            continue
        if whole and hows[n].get("sure") and not hows[n].get("only"):      # (0.19.1) how much there was: too little is as unusual as too much
            odd = usual is not None and abs(v - usual) > max(2.0, 2 * math.sqrt(max(usual, 1.0))) and not 0.75 <= v / max(usual, 1.0) <= 1.3
            count = v
            rows.append((abs(v - usual) / max(usual, 1.0) if odd and usual is not None else 0.0, r.called, v, usual, "", odd, r))
            continue
        if not v:
            zero.append(r.called)
            table.append([r.called, "0", _few(usual, french) if usual is not None else "", "", ""])
            continue
        tops = [(x, k) for x, k in sorted((x, k) for k, x in r.every.items()) if within(x, tuple(hows[n]["limit"]))] if hows[n].get("limit") else sorted(
            ((x, k) for k, x in r.every.items() if x and k not in ("", "None", "null", "ALL", "total", "all")), reverse=True) if measures[n][2].get("split") else []
        most = first_of([k if hows[n].get("limit") else f"{k} {say.fig(x, None, french)}" for x, k in tops], 3, french)
        usual = None if hows[n].get("going") else usual        # (those of last week are over since)
        odd = bool(hows[n].get("limit")) or usual is not None and v - usual > max(1.0, 2 * math.sqrt(max(usual, 1.0)) * 0.999 if usual else 0.0) and v >= 1.3 * usual
        rows.append((v / max(usual or 0.0, 1.0) if odd else 0.0, r.called, v, usual, most, odd, r))
    rows.sort(key=lambda x: (not x[5], -x[0], -x[2]))
    told_ = [r for r in first if (r.state != "unknown" or r.zero) and not (shared.where and r.note)]
    out, moved = [], [x for x in rows if x[5]]
    if changed:
        other = plan.other.label if plan.other is not None else ""
        text = told("changed" if moved else "changed none", french, n=len(moved) if moved else len(rows), of=len(rows), then=other, when=w.label)
        out += [_of(text, shared.where, french), ""]
        cells = [[name, say.fig(v, None, french), say.fig(b, None, french), _change(v, b, french)] for _s, name, v, b, _m, _o, _r in rows]
        head = [told("what", french), w.label, other, told("change", french)]
        out += _lines(head, cells[:len(moved)]) + [""] if moved else []
        out += [told("same", french, what=", ".join(f"{c[0]} {c[1]} ({c[3]})" for c in cells[len(moved):][:8])), ""] if len(cells) > len(moved) else []
        table = cells
    else:
        n, of = len(moved), len(rows) + len(zero)
        what = first_of([f"**{x[1]}** {say.fig(x[2], None, french)}" + (f" ({say.text('usually', french)} {_few(x[3], french)})" if x[3] is not None else "") for x in moved], 3, french, "; ")
        if over and count:                                     # ("did the night batch finish?": yes, or which ones did not)
            some = [x for x in rows if x[6].called != first[0].called]
            what = first_of([f"**{x[1].split(': ')[-1]} {say.fig(x[2], None, french)}**" + (f" ({say.text('usually', french)} {_few(x[3], french)})" if x[3] is not None else "") for x in some], 4, french, ", ")
            out += [_of(told("over no" if some else "over yes", french, name=first[0].called, n=say.fig(count, None, french), when=w.label, what=what), shared.where, french), ""]
        elif whole and not count and not moved:                # (nothing came in: that is no good news)
            out += [_of(told("goes none", french, name=first[0].called, when=w.label) + " " + _last_seen(username, measures[0], shared, french), shared.where, french), ""]
        elif whole:
            out += [_of(told("goes odd" if moved else "goes well", french, name=first[0].called, when=w.label, what=what), shared.where, french), ""]
        else:
            out += [_of(told("wrong none", french, n=of, when=w.label) if not rows else told("wrong usual", french, n=len(rows), of=of, when=w.label) if not moved else
                told("wrong odd one" if of > 1 else "wrong odd alone", french, of=of - 1, when=w.label, what=what.replace("**", "")) if n == 1 else told("wrong odd", french, n=n, of=of, when=w.label, what=what), shared.where, french), ""]
        cells = [[("**" + name + "**") if odd else name, say.fig(v, None, french), _few(u, french) if u is not None else "\u2013", most] for _s, name, v, u, most, odd, _r in rows]
        head = [told("what", french), told("count", french), told("usual", french), told("who", french)]
        out += _lines(head, cells) + [""] if cells else []
        out += [told("none of", french, what=", ".join(zero)), ""] if zero and rows else []
        table = [[x.replace("**", "") for x in c] for c in cells] + [x[:4] for x in table]
    if lost:                                                   # (under the first sentence: "nothing went wrong" is of what was read only)
        why: dict[str, list[str]] = {}
        for name, reason in lost:
            why.setdefault(say.why(reason, french), []).append(name)
        out[1:1] = ["", told("not read", french, n=len(lost), of=len(first), what="; ".join(
            first_of(names, 3, french) + f" ({reason[:120]})" for reason, names in list(why.items())[:3]))]
    readings = [replace(r, title=r.called.split(": ")[0]) for r in told_]      # (the table says the rest)
    return Found("\n".join(out).strip(), readings or first[:1], {"columns": head, "rows": table, "title": told("title", french)}, w, partly=bool(lost))


def _of(text: str, where: dict[str, str], french: bool) -> str:
    """"**SHOP: 3 of the 12 figures moved**": whose figures these are, first."""
    who = ", ".join(where.values())
    return re.sub(r"\*\*(\w)", lambda m: f"**{who}{' ' if french else ''}: {m.group(1).lower()}", text, count=1) if where else text


def _usual(r: Reading, w: Window, since: str) -> float | None:
    """The same hours of the weeks before, on average; None: less than three weeks are kept."""
    if r.status in ("late", "error", "skipped"):
        return None
    at = [(dt.datetime.fromisoformat(k), v) for k, v in r.every.items() if k[:4].isdigit()]
    some = [x for x in (w.before(k) for k in range(1, WEEKS + 1)) if not since or f"{x.start:%Y-%m-%d %H:%M}" >= since[:16]]
    sums = [sum(v for t, v in at if x.start <= t < x.end) for x in some]
    return sum(sums) / len(sums) if len(sums) >= ENOUGH else None


def _few(v: float, french: bool) -> str:
    """A usual number of things: 0.7 for 0.667, 42 for 41.8."""
    from supagent.light import say

    return say.fig(round(v) if v >= 10 else round(v, 1), None, french)


def _change(v: float, b: float, french: bool) -> str:
    if b == v:
        return "="
    if not b:
        return f"+{v:g}"
    out = f"{100 * (v - b) / b:+.0f}%"
    return out.replace(".", ",") if french else out


def _lines(head: list[str], cells: list[list[str]]) -> list[str]:
    return ["| " + " | ".join(h[:1].upper() + h[1:] for h in head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(x.replace("|", "/") for x in c) + " |" for c in cells]


VAGUE = {finder.stem(w) for w in """error errors failure failures failed fail failing problem problems issue issues incident incidents alert alerts wrong broken bad anomaly anomalies late delay delays
erreur erreurs echec echecs echoue echouee probleme problemes souci soucis incident incidents alerte alertes anomalie anomalies retard retards plante plantee casse""".split()}
_FAILED = re.compile(r"\b(?:errors?|fail\w*|what (?:went|is|was) (?:wrong|broken|late)|erreurs?|echecs?|echou\w*|plant[ee]\w*|(?:late|delays?|retards?))\b")


# said of everything, they name nothing: "the app is down", "is everything ok?", "what should I look at first this morning?"
OF_ALL = {finder.stem(w) for w in """everything all things thing app apps application appli system systems platform site website service services tool ne n est rien pas plus jamais anything it this that we you i me production prod look first see watch check start begin
attention today morning tonight night now up ok okay fine well right work works working run runs running slow slowly slower slowness down broken crash crashed stuck unstable hang hanging hangs something somewhere strange odd weird bizarre etrange anormal abnormal unusual inhabituel quelque chose look looks looking seem seems respond responds responding answer answers answering nothing do does did not dont doesnt
tout tous ca cela marche marchent fonctionne fonctionnent repond repondent lent lente lents lentes lenteur rame panne systeme plateforme premier regarder commencer matin soir nuit journee roule tourne ce faut dois should must need go goes going je regarder surveiller verifier savoir broke broken died stopped lache casse""".split()}
_SERVERS = {finder.stem(w) for w in "server servers serveur serveurs host hosts machine machines vm".split()}
_IN_TROUBLE = re.compile(r"\b(?:troubles?|problems?|issues?|wrong|problemes?|soucis?|difficulte)\b")
_BROKEN = re.compile(r"\b(?:what|which|something|anything|qui|quelque chose)(?:'s|'ve| has| have| just| a| est| s'est)* (?:broke|broken|crashed|died|stopped|lache|casse|arrete|tombe)\b|\b(?:is|are|seems?|looks?|est|sont) (?:\w+ ){0,3}(?:down|broken|stuck|unstable|dead|ko|en panne|plante\w*|casse\w*)\b|\b(?:not|n't|nothing|rien ne|ne|n') ?(?:is |are )?(?:work\w*|respond\w*|run\w*|marche\w*|fonctionne\w*|repond\w*)\b|"
                     r"\b(?:marche(?:nt)?|fonctionne(?:nt)?|repond(?:ent)?) (?:pas|plus)\b|\b(?:do|does|did|is|are) ?(?:not|n't) (?:\w+ )?(?:work\w*|respond\w*|run\w*|answer\w*)\b|\bcrash\w*\b|\ben panne\b")
_STATE = re.compile(r"\bwhat(?:'s| is) up\b|\bwhat (?:should|must|do|shall) (?:i|we) (?:need to |have to )?(?:look at|look|check|watch|know|worry about)\b|\bque (?:dois|devrais|faut)[- ](?:je|il) (?:regarder|surveiller|verifier|savoir)\b|\b(?:look at|look|check|see|watch|start with|begin with) first\b|\bfirst thing\b|\b(?:strange|odd|weird|bizarre|etrange|anormal\w*|abnormal|unusual|inhabituel\w*)\b|\b(?:is|are) (?:everything|all|it all|things|we|the (?:app|system|platform|site|production|servers?|machines?|hosts?))\b.*\b(?:ok|okay|fine|good|well|up|alright|all right|working|running|healthy)\b|"
                    r"\b(?:slow\w*|lente?s?|lenteurs?|rame|hang\w*)\b|\b(?:regarder|voir|verifier|commencer)\b.*\bpremier\b|\btout (?:va|est|marche|fonctionne|roule|tourne)\b|\bca (?:va|roule|tourne)\b")


_NO_ANSWER = re.compile(r"\b(?:down|unreachable|offline|dead|hs|en panne|tombee?s?|(?<!what's )(?<!what is )(?<!whats )up|online|alive|reachable|debout|joignables?)\b")


def asked(q: str, words: list[str], places: dict[str, Any], by: list[str]) -> str:
    """"went_wrong", "changed", "state" (how production is), or "": the question names a source or a thing, and is answered from it. "errors", "what failed
    last night?", "the app is down" name none."""
    from supagent.light import form

    plain = norm(q.replace("\u2019", "'"))
    if re.search(r"\b(?:web)?sites\b", plain):                 # ("the site is down" is the application; "which sites do not answer?" is of the addresses that are checked)
        return ""
    if _SERVERS & set(words) and not by and not places and _IN_TROUBLE.search(plain) and all(w in OF_ALL | VAGUE | _SERVERS or w in finder.ASKING or w == "troubl" or w == "trouble" for w in words):
        return "went_wrong"
    if _SERVERS & set(words) and _NO_ANSWER.search(plain):    # ("is any server down?", "how many servers are down?": those that did not answer, light.resources)
        return ""
    if not by and all(w in OF_ALL or w in finder.ASKING or w in _SERVERS for w in words) and all(p.islower() and finder.stem(norm(p)) in OF_ALL for p in places) and (broken := _BROKEN.search(plain) or _STATE.search(plain)):
        return "went_wrong" if _BROKEN.search(broken.group(0)) or _SERVERS & set(words) else "state"      # ("are the servers ok?": what is wrong with one of them)
    moved = bool(form.CHANGED.search(plain))
    names = finder.subject_words()                             # ("late reports", of an index of reports: its subject is said)
    left = {w for w in words if w in finder.RECORDS and w in names or w not in VAGUE and w not in finder.ASKING and w not in finder.EMPTY and not (moved and re.match(r"anyth|someth|chang|differ|compar|new|nouv|neuf|quoi|mov|day|jour|week|semaine", w))}
    left -= {finder.stem(w) for w in ("everything", "all", "tout", "toutes")}      # (0.19.1) ("failures yesterday, everything included")
    if left or any(finder.stem(norm(b)) not in VAGUE for b in by) or any(p not in VAGUE and finder.stem(norm(p)) not in VAGUE for p in places):
        return ""
    if moved:
        return "changed"
    return "went_wrong" if _FAILED.search(plain) and not form.asks_said(q) else ""
