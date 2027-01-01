"""(0.19.0) A question as its writer meant it: "failed jobs yestarday" is about yesterday. The words that decide an answer (its period, how it is counted, the
usual figures) are read by the code, that knew them well written only: a slip made a question about yesterday one about the last 24 hours, and nobody was told.

Only the words of this list are read otherwise, and only when what is typed is nothing else: no word of the data (their names, their values) nor of what the team taught, no other word of
English or French, no name (capitals, digits, a dash). The answer says what was read."""
from __future__ import annotations

import re

from supagent.knowledge.words import norm, stem

SURE = """yesterday today monday tuesday wednesday thursday friday saturday sunday january february march april june july august september october november december
week weeks weekend month months hour hours minute minutes days morning afternoon evening night midnight last previous since between before after daily weekly
average maximum minimum median total count number highest lowest compare compared usual usually percentage ratio worst best slowest longest which many
server servers application applications database databases dashboard dashboards report reports memory processor disk network load latency traffic usage response duration
details description descriptions category categories
errors error failed failure failures problem problems late delayed down certificate certificates analyse analyze
aujourdhui lundi mardi mercredi jeudi vendredi samedi dimanche janvier fevrier avril juin juillet aout septembre octobre novembre decembre
semaine semaines mois heure heures jours journee hier matin soir nuit dernier derniere derniers dernieres depuis entre avant chaque
moyenne combien pourquoi comparer duree serveur serveurs tableau tableaux memoire disque reseau charge erreur erreurs echec echecs probleme problemes retard rapport certificat certificats""".split()
WORDS = frozenset(SURE)
# the words of each language that are one slip away from one of these ("least" is not "last"): made by lab/make_near_words.py
ENGLISH = frozenset("""about afternoons analyses analyst analyzed analyzer analyzes applicator applicators aprils augusta augusts averaged averages beast beset besot bests bets
blest brest categorize categorized categorizes certificated charged charger charges collared combated combine compacted compacter compassed competed compiled
compiler complied comported composed composer computed computer cont coopered counts county cunt dartboard dartboards decayed deceiver decembers decryption
definers denier deniers derails derriere derrieres descriptive descriptor descriptors detail detains dilation disks donation downs downy drays drown emory
enter entire entree evenings filed flailed fridays heir here hiker hire horus javier jedi journey junes lasts later latex lathe lats latte least loads mach
main mandy mangy manly marc mari martin mating matins maximums mcknight meany medan media medians medina memoir memoirs minimums minuet minuets minuses
minuted minuter minutest moaning moist mondays mont mooning mornings moth moths mourning networks nigh nights nighty nonmember notwork novembers numbers
octobers parentage percentages percentile precious previews previously processed processes procession processors professor professors protestor prowlers
rapports ration ratios resorts responded responds responses responsive retards retorts saturdays septembers serer serve serves sever severs sine sundays
thursdays toady totals traffics tuesdays unit usages wednesdays weekends wees worsts yesterdays""".split())
FRENCH = frozenset("""about ajout ampliation ampliations analysa analysee analyser analyses analysez analyste aouta aoute applicatif applicatifs applicative applicatives atout
auguste avants caque categorie categorique categoriser certifia certifiai certifiais certifiait certifiames certifiant certifias certifiat certifiates
certificateur certificateurs certifient chargea chargee charger charges chargez combine commerer compacter compara comparera comparerai compareras comparerez
comparoir comparse comparu comparue compasser compatir compere competer compiler comporter composer compoter comprend computer cooperer cout datables datasses
datation decamper decelere decemvir decentre decerebre decerner decesser decombres dehanche delation delaye delayee delayer delayes delayez demancha demanche
demanchee demancher demanches demanchez demarche demembra demembre demembree demembres demembrez denier denierez deniers denigres denitres denombre dentiers
depuration deraierez derations derriere derrieres desembue desembuer detail detailla detaille detaillee detaillees detailler detailles detaillez detale
detaler detales detalez dilation dimanches disques donation dotation duratifs durative dure durees durete eche eches ente enter entr entree entrer entres
entrez enture errer erseau etre factures faillees faillies fevier fevriers foulures fraisures frisures fritures here heres heur heurte heurtes hiver hors
houer hourd houri houris hure jaune jeudis jeune jour journees junte lacte laite latence latex latte longeat longent longes lundis mach main marc marcha
marche mardis mari martin mati matina matine matins maximums media mediane medians medina memoires mercredis minates minimums minium minutas minutee minutees
minuter minutez minutie minuties moies moins moisa moise moisi monda mont monts moyenna moyennee moyenner moyennes moyennez novembres nuait nuits octobres
omis pourcentage prenions pretions prevalus prevenus previens previmes prevites prevoies privions processeur processif procession processus proclame proclames
professer provirus rapporta rapporte rapports ration ratios reponse reponses reporta reportas reporte reportes reseaux retaille retailles retarda retarde
retards samedis sauveurs secheurs secteurs semaient semailles semainier semasses senteurs seoir septemvir sereines serve serves serveuse serveuses serviteurs
sevrer soirs suage suiveurs tasseaux taureaux totale trafic tuileaux unit usagee usager usages vendredis""".split())
_LENGTHS: dict[int, list[str]] = {}
for _w in SURE:
    _LENGTHS.setdefault(len(_w), []).append(_w)


def slips(a: str, b: str) -> int:
    """How many slips of the fingers from `b` to `a`: a letter missing, added, taken for another, two letters in the other order. 9: too far."""
    if abs(len(a) - len(b)) > 2:
        return 9
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        new = [i]
        for j, y in enumerate(b, 1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (x != y)))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                new[j] = min(new[j], before[j - 2] + 1)
        before, row = row, new
    return row[-1]


def meant(word: str) -> str | None:
    """The word of the list that was meant; None when none is, or when several could be."""
    n, best = len(word), []
    for size in range(n - 2, n + 3):
        for w in _LENGTHS.get(size, ()):
            if w[0] != word[0] and w[:2] != word[1::-1]:
                continue
            far = slips(word, w)
            # a letter taken for another makes another word when the word is short: "loans" is not "loads"
            if far == 1 and (size != n or n >= 7 or sorted(w) == sorted(word)) or far == 2 and min(n, size) >= 8:
                best.append((far, w))
    best.sort()
    if not best or len(best) > 1 and best[1][0] == best[0][0] and stem(best[1][1]) != stem(best[0][1]):
        return None
    near = [w for far, w in best if far == best[0][0]]
    return next((w for w in near if sorted(w) == sorted(word)), next((w for w in near if w[-1] == word[-1]), near[0]))


def _of_the_data(word: str) -> bool:
    from supagent.light import finder, routing

    ix, s = finder.index(), stem(word)
    return any(w in held for w in (word, s) for held in (ix.values, ix.in_name, ix.in_text)) or any(s in routing.stems(phrase) for r in routing.current()[1] for phrase in r.words)


def _subject(word: str) -> str | None:
    """What the data are about, two letters in the other order: "jbos" are jobs. The only one, or None."""
    from supagent.light import finder

    near = {s for s in finder.index().subjects if len(s) >= 3 and word[0] == s[0] and (w := s + "s" * (word[-1] == "s")) != word and sorted(w) == sorted(word) and slips(word, w) == 1}
    return next(iter(near)) + "s" * (word[-1] == "s") if len(near) == 1 else None


_AND = re.compile(r"(?:,|\b(?:and|or|et|ou))\s+$")
_BEFORE_A_NAME = re.compile(r"(?:^|\b(?:of|for|on|in|from|is|did|does|versus|vs|app|application|team|desk|pour|de|du|sur|chez|dans|appli|equipe)\s+|\bd['\u2019])$")


def _name(low: str, before: str, after: str) -> str | None:
    """(0.22.0) "Failed jobs of orchd": the application ORCHID. The failures of every application were given, and nothing said that nobody here has this name. Only where a name stands, or beside
    what the data are about ("orien jobs"), and never a word of the two languages."""
    from supagent.light import finder

    ix = finder.index()
    if len(low) < 4 or not ix.things or stem(low) in finder.ASKING | finder.EVERYDAY or low in finder.STOP or low in ENGLISH or low in FRENCH:
        return None
    first = not before.strip() and bool({stem(x) for x in re.findall(r"[a-z]{3,}", norm((after.split() or [""])[0]))} & ix.subjects)      # ("orchd jobs")
    listed = _AND.search(norm(before)) is not None and any(w in some for some in ix.things.values() for w in re.findall(r"[a-z]{3,}", norm(before)))      # ("tulips and orchd")
    if not (_BEFORE_A_NAME.search(norm(before)) and before.strip() or first or listed):
        return None
    found = ix.misspelt(low)
    return next((p[4] for p in ix.values.get(found, ())), found) if found else None


_SHORT = ((re.compile(r"(?<![\w./-])avg\b\.?(?![\w./-]|\s*(?:(?:by|without)\b[^?]*)?\()", re.I), ("average", "moyenne")),
          (re.compile(r"(?<![\w./-])nbr?\b\.?(?:\s+(?:of|de)\b|\s+d['\u2019])?(?=\s*\w)", re.I), ("number of", "nombre de")), (re.compile(r"(?<![\w./-])pct\b", re.I), ("percent", "pourcentage")))


_IT_FAILED = re.compile(r"\b(?:(?:tout\s+)?en\s+(?:rouge|carafe|rade)|(?:dans|au)\s+(?:le\s+)?rouge|dans\s+les\s+choux|(?:(?:is|are|was|were)\s+)?(?:all\s+)?in\s+the\s+red|(?:went|gone|goes|is|are|turned)\s+(?:red|kaput|belly[- ]up)|(?:blew|blown)\s+up|borked|conked\s+out)\b", re.I)


_WHOSE_USE = re.compile(r"\b(?P<what>[a-z\u00e0-\u00ff]{2,})\s+(?P<used>used|consumed|utilis[e\u00e9]e?s?|consomm[e\u00e9]e?s?)\s+(?P<by>by|par)\s+(?:(?:all\s+)?(?:the|our)|(?:tous\s+|toutes\s+)?(?:les|nos))\s+(?P<noun>[a-z\u00e0-\u00ff]{3,}s)\b", re.I)


def _whose(q: str, french: bool) -> str:
    """(0.22.0) "The memory used by the jobs" is the memory of the jobs, no line for each job: read as a split, it was the memory of the servers. Where a field of the jobs says it (MEMORY_USED_BYTES)."""
    from supagent.light import finder

    m = _WHOSE_USE.search(q)
    if m is None or not finder.index().has_field([finder.stem(w) for w in finder.name_tokens(f"{norm(m.group('what'))} used")], finder.stem(norm(m.group("noun")))):
        return q
    return f"{q[:m.start('by')]}{'des' if french else 'of the'} {q[m.start('noun'):]}"


def in_plain_words(q: str, french: bool) -> str:
    """(0.22.0) "Orchid en rouge", "orchid is in the red": failed. Not when the data have a colour of this name (the state of a cluster: green, yellow, red)."""
    from supagent.light import finder

    q = _whose(q, french)
    if not _IT_FAILED.search(q) or any(w in finder.index().values for w in ("red", "rouge")):
        return q
    return _IT_FAILED.sub("en \u00e9chec" if french else "failed", q)


def whole(text: str, french: bool = False) -> str:
    """The words written short, whole: "avg duration", in a question as in a name that the LLM gives. avg(...) of a query stays."""
    for rx, said in _SHORT:
        text = re.sub(r"\s+", " ", rx.sub(said[int(french)] + " ", text)).strip() if rx.search(text) else text
    return text


def read(question: str) -> tuple[str, dict[str, str]]:
    """The question with its slips read as they were meant, and those that were: {"yestarday": "yesterday"}."""
    from supagent.light import say

    said: dict[str, str] = {}
    french = say.is_french(question)
    mine, other = (FRENCH, ENGLISH) if french else (ENGLISH, FRENCH)
    question = whole(in_plain_words(question, french), french)

    def one(m: re.Match[str]) -> str:
        typed = m.group(0)
        low = norm(typed)
        if typed.isupper() and len(low) >= 4 and not question.isupper() and low not in WORDS and not _of_the_data(low) and (name := _name(low, question[:m.start()], question[m.end():])):
            said[typed] = name                                 # (ORCHD: the application ORCHID)
            return name
        if len(low) < 4 or typed[1:] != typed[1:].lower() or low in WORDS or low in mine or (m.start() and typed[:1].isupper()) or question[:m.start()].rstrip().endswith("="):
            return typed
        word = meant(low) or _subject(low)
        if word is None and not _of_the_data(low) and (name := _name(low, question[:m.start()], question[m.end():])):
            said[typed] = name
            return name
        if word is None or low in other and sorted(low) != sorted(word) or _of_the_data(low):      # ("heir", in French: two letters of "hier" in the other order)
            return typed
        said[typed] = word
        return word
    return re.sub(r"(?<![\w.:/=\"'\u201c\u00ab-])[^\W\d_]+(?![\w=:/\"\u201d\u00bb-]|\.\w)", one, question), said
