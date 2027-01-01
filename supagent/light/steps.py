"""(0.19.0) What is done to the answer before, whatever the words: a name taken out, the other end of the list, what moved most, when the peak was. The program reads each of them, from
what the answer read. An LLM that is asked to "remove SHOP" keeps SHOP alone, one time in two: the opposite of what was asked, and nothing shows it."""
from __future__ import annotations

import datetime as dt
import re
from typing import Any

from supagent.knowledge.words import norm

_LINKS = r"(?:(?:and|now|then|ok|so|please|but|et|mais|maintenant|puis|alors)\b[\s,]+)*"
# each word where it means "without", never where it says something else ("did the orders drop for SHOP?", "all is fine but SHOP is slow", "ça ne marche pas pour SHOP")
_BUT_FOR = (r"(?:(?:all|everything|everyone|every\s+one|tous|toutes|tout)\s+)?(?:(?:except(?:ing)?|excluding|apart\s+from|other\s+than|besides|without|sans|sauf|hors|except\u00e9|excepte|[\u00e0a]\s+part|en\s+dehors\s+de)(?:\s+(?:for|in|from|of|pour|en|dans|chez|de))?)|"
            r"(?:all|everything|everyone|every\s+one|tous|toutes|tout)\s+but")
_ORDER = r"(?:remove|exclude|leave\s+out|take\s+out|ignore|skip|enl[\u00e8e]ve[rz]?|retire[rz]?|exclu(?:s|re|ez)|ignore[rz])"
_NOT = r"(?:(?:but|and|mais|et)\s+)(?:not|pas)|(?<=[,;])\s*(?:not|pas)|(?:that|which|who)\s+(?:is|are|were|was)\s+not(?:\s+(?:of|from|in|for))?|qui\s+ne\s+(?:sont|viennent)\s+pas(?:\s+(?:de|du|des|en))?"
_OUT = (rf"(?:{_BUT_FOR}|{_NOT}|(?:^\W*{_LINKS}|(?<=[,;])\s*){_ORDER}|^\W*{_LINKS}(?:drop|not|pas))")
_THING = r"(?:application|app|server|serveur|host|machine|node|pool|desk|region|r[e\u00e9]gion|country|pays|team|[e\u00e9]quipe|job|report|rapport|one)s?"
_OF, _KIND = rf"(?:(?:the|les?|la|des|du)\s+|l')?(?:{_THING}\s+)?", rf"(?:\s+{_THING}\b)?"

_LEAST = re.compile(rf"^\W*{_LINKS}(?:(?:which|who|what|quel(?:le)?s?|lequel|laquelle|qui)\s+(?:one\s+|ones\s+)?(?:(?:of|parmi|d[e'])\s*(?:them|those|these|eux|elles)\s+)?(?:is|are|has|have|est|sont|a|ont)\s+)?(?:(?:the|le|la|les|show|give|me|moi|donne|montre)\s+)*(?P<low>least|lowest|smallest|fewest|bottom|(?P<best>best|meilleure?s?)|(?P<worst>worst|pires?)|moins(?:\s+(?:haute?s?|elevee?s?|grande?s?))?|plus\s+(?:bas(?:se)?|petite?|faible)s?|"
                    r"(?:most|highest|biggest|largest|top|plus\s+(?:haute?|elevee?|grande?)s?|plus))(?:\s+ones?)?\W*$")
_MOST = re.compile(r"\b(?:most|highest|biggest|largest|top|plus(?:\s+(?:haute?|elevee?|grande?)s?)?)(?:\s+ones?)?\W*$")
_OF_IT = re.compile(rf"^\W*{_LINKS}(?:(?:what|which|quel(?:le)?s?)\s+(?:one\s+|ones\s+)?(?:is|are|est|sont)\s+(?:the|le|la|les)\s+(?:most|plus)\s+(?:serious|important|urgent|critical|grave|critique|worrying|inquietante?)s?\b|"
                    r"(?:what|que|quoi)\s+(?:should|can|must|do|dois|devons|peut|faut)\b.*\b(?:do|fix|check|look|start|faire|regarder|verifier|commencer)\b|(?:que|quoi)\s+faire\b|where\s+(?:should|do|can)\s+(?:i|we)\s+(?:start|look|begin)\b|"
                    r"par\s+(?:ou|quoi)\s+commencer\b|(?:anything|something|what|quoi|rien)\s+(?:else|d'autre)\W*$|autre\s+chose\W*$|is\s+(?:it|that|this)\s+(?:serious|urgent|critical|grave|important|bad)\b|c'est\s+(?:grave|urgent|important)\b|"
                    r"(?:should|do)\s+(?:i|we)\s+(?:worry|need\s+to\s+act|call)\b)")
_NUMBERS = {w: n for n, some in enumerate(("two deux", "three trois", "four quatre", "five cinq", "six", "seven sept", "eight huit", "nine neuf", "ten dix"), 2) for w in some.split()}
_N = rf"\d{{1,2}}|{'|'.join(_NUMBERS)}"
_FEW = re.compile(rf"^\W*{_LINKS}(?:(?:just|only|keep|show|give|seulement|juste|garde|montre|donne|me|moi|que|uniquement)\s+)*(?:(?:the|les|le)\s+)?(?:(?:top|first|premiere?s?)\s+(?P<a>{_N})|(?P<b>{_N})\s+(?:first|premiere?s?)|"
                  rf"(?P<c>{_N})\s+(?:highest|biggest|worst|largest|plus\s+(?:hauts?|eleve\w*|grand\w*)))(?:\s+ones)?(?:\s+(?:only|seulement|uniquement))?\W*$")
_IT = r"(?:it|them|that|this|these|those|ca|cela|eux|elles?|lui)"
_IF_RIGHT = re.compile(rf"^\W*{_LINKS}(?:(?:is|are|do|does|y\s+a[- ]t[- ]il|est[- ]ce\s+qu'il\s+y\s+a|il\s+y\s+a|have|has)\s+(?:(?:there|we|they|{_IT})\s+)?(?:(?:a|an|any|some|un|des)\s+)?(?:problems?|issues?|problemes?)(?:\s+(?:with|on|in|for|avec|sur|dans)\s+{_IT})?|"
                       rf"(?:should|do|must)\s+(?:i|we)\s+(?:be\s+|need\s+to\s+(?:be\s+)?)?(?:worr(?:y|ied)|concerned|act)(?:\s+(?:about|on)\s+{_IT})?|(?:is\s+)?{_IT}\s+(?:a\s+problem|an\s+issue|serious|bad|worrying|grave|inquietant)|c'est\s+(?:grave|inquietant|un\s+probleme)|"
                       r"(?:faut[- ]il|dois[- ]je|doit[- ]on)\s+s'inquieter)\W*$")
_LITTLE = ("en", "de", "a", "still", "already", "all", "encore", "deja", "tous", "toutes")
_THEY = r"(?:they|these|those|(?:(?:any|some|all|how\s+many|which|none|most)\s+)?of\s+(?:them|these|those)|ils|elles|(?:combien\s+|certain(?:e)?s\s+)?d'entre\s+(?:eux|elles))"
_ARE = re.compile(rf"^\W*{_LINKS}(?:(?:are|were|have|did)\s+{_THEY}|(?:how\s+many\s+|any\s+|some\s+|all\s+)?(?:of\s+(?:them|these|those)\s+)?(?:are|were|have)|(?:how\s+many|any|some|all|none|most)(?:\s+of\s+(?:them|these|those))?|sont[- ](?:ils|elles)|"
                  rf"(?:combien\s+)?(?:d'entre\s+(?:eux|elles)\s+)?(?:sont|ont|etaient)|est[- ]ce\s+qu'(?:ils|elles)\s+(?:sont|ont))\s+(?P<what>(?:(?:{'|'.join(_LITTLE)})\s+)*[a-z0-9_-]+)\W*$")
_GOOD, _WRONG = ("best", "meilleur", "meilleure", "fastest"), ("worst", "pire", "slowest")
_END_BY = re.compile(rf"^\W*{_LINKS}(?:(?:the|le|la|which|what|quel(?:le)?)\s+)?(?:(?:is|was|est|etait)\s+(?:the|le|la)\s+)?(?P<end>top|highest|lowest|biggest|largest|smallest|busiest|main|principale?|(?:most\s+)(?:common|frequent)|{'|'.join(_GOOD + _WRONG)})\s+(?P<by>[a-z][\w.-]*)\W*$")
# (0.19.1) "which reason came back the most?", "quelle raison revenait le plus ?", "la raison principale": the verb says nothing more, it is the first one for each reason
_COMES_MOST = re.compile(rf"^\W*{_LINKS}(?:which|what|quel(?:le)?s?)\s+(?P<by>[a-z][\w.-]*)\s+(?:(?:did|does|has|have|a|est|is|was|were|are|sont|etait|etaient|y)\s+)*(?:(?:c[ao]mes?|occur\w*|happen\w*|appear\w*|show(?:s|ed)?|arriv\w*|rev[ie]\w*|appara\w*|ressor\w*|compte)\s+(?:(?:back|up|out)\s+)?)?"
                         rf"(?:the\s+|le\s+|la\s+)?(?:most|plus)(?:\s+(?:often|common|frequently|frequent|souvent|frequente?s?|courante?s?))?\W*$|"
                         rf"^\W*{_LINKS}(?:(?:quel(?:le)?)\s+(?:est|etait|sont|etaient)\s+)?(?:la|le|l')\s*(?P<it>[a-z][\w.-]*)\s+(?:principale?|(?:la\s+|le\s+)?plus\s+(?:frequente?|courante?))\W*$")
_CALC = {"sum": "total|sum|somme", "avg": "average|mean|avg|moyenne", "median": "median|mediane", "max": "maximum|max", "min": "minimum|min", "p95": "p95|95th percentile"}
_SAY_IT = r"(?:(?:what(?:'s| is| was| are)|show|give|tell|calculate|compute|quel(?:le)?(?: est| etait)?|combien|donne|montre|calcule|me|moi|us|about|as|for|en|au|in)\s+)*(?:(?:the|a|its|their|le|la|un|une|son|sa|leur)\s+)?"
_CALCULATE = re.compile(rf"^\W*{_LINKS}{_SAY_IT}(?:overall\s+|global\s+)?(?:{'|'.join(f'(?P<{k}>{v})' for k, v in _CALC.items())})(?:\s+(?:value|one|valeur|overall|globale?))?(?:\s+(?:of|for|de|pour)\s+(?:it|them|that|this|those|these|all|everything|tout|tous|cela|ca)(?:\s+(?:of\s+)?(?:them|these|those|that))?)?\W*$")
_IN_ALL = re.compile(rf"^\W*{_LINKS}(?:(?:how\s+(?:many|much)|what|combien|ca\s+fait\s+combien|show|give|me|is\s+(?:it|that|this)|are\s+(?:they|there)|does\s+(?:it|that|this)\s+make|y\s+en\s+a[- ]t[- ]il)\s+)*"
                     r"(?:in\s+(?:all|total)|altogether|all\s+together|overall|(?:sum|add|total)\s+(?:it|them|that|this|those|these|everything|all)(?:\s+(?:all\s+)?up)?|sum\s+(?:it\s+)?up|au\s+total|en\s+tout|additionne[- ](?:les|tout)|fais\s+(?:la\s+somme|le\s+total))\W*$")
_SHARE = re.compile(rf"^\W*{_LINKS}(?:(?:show|give|say|as|in|en|what|which|quel(?:le)?|a|the|me|us|is|its|their|of|it|that|them|this|donne|montre|moi|le|la|les|un|une|est|is\s+that|makes?|does|represente|fait|ca|cela)\s+)*(?:%|percents?|percentages?|share|proportion|pourcentages?|part)"
                    r"(?:\s+(?:of|du|de)\s+(?:the\s+|la\s+|le\s+)?(?:total|all|whole|it|them|that|tout|tous))?(?:\s+(?:is|does|do|est)\s+(?:that|it|this|ca|ce|cela)(?:\s+(?:make|represent))?)?\W*$")
_ITS_DATE = re.compile(r"\b(?:(?:for|on|in|of|over|from|de|d'|pour|sur|en)\s+)?(?:(?:the\s+)?(?:day\s+before\s+)?yesterday|today|avant-hier|hier|aujourd'hui|(?:(?:the|la|le|les)\s+)?(?:(?:last|past|this|previous|cette|ce|ces)\s+(?:\d+\s+)?(?:hour|day|week|month|"
                       r"quarter|year|night|semaine|mois|annee|trimestre|nuit)s?|(?:(?:la|le|les|l')\s*)?(?:\d+\s+)?(?:semaine|mois|jours|heures|annee|nuit)\s+(?:derniere?|dernieres|derniers|passee?|precedente?)))(?:['\u2019]s\b)?")
_CALCULATED = re.compile(r"\b(?:averages?|mean|avg|total|sum|median|maximum|minimum|max|min|highest|lowest|p95|somme|moyen(?:ne)?s?|m[e\u00e9]diane?s?)\b(?:\s+(?:of|de|d['\u2019]))?\s*", re.I)
_CALLED = {"sum": ("total", "total"), "avg": ("average", "moyenne"), "median": ("median", "m\u00e9diane"), "max": ("maximum", "maximum"), "min": ("minimum", "minimum"), "p95": ("p95", "p95")}
_WHICH = re.compile(rf"^\W*{_LINKS}(?:for|with|in|on|at|from|by|to|per|pour|avec|dans|sur|chez|par|a)\s+(?:which|what|quel(?:le)?s?)\s+(?P<by>[\w.-]+)(?:\s+(?:mostly|mainly|most|surtout|principalement))?\W*$")
_PEAK = re.compile(rf"^\W*{_LINKS}(?:when|at\s+what\s+(?:time|moment|hour)|what\s+time|which\s+(?:day|hour)|quand|a\s+quelle\s+heure|quel\s+jour)\b(?:\s+(?:is|was|were|did|has|it|that|this|they|the|been|had|its|their|reach|est|etait|"
                   r"a|ete|le|la|les|son|sa|leur|c'est|c'etait|cela|ca|at))*\s+(?:peak|highest|maximum|max|worst|busiest|most|top|pic|plus\s+haut|plus\s+eleve|maximal|pire)\b(?:\s+(?:of|reached|atteint|value|point|moment))?\W*$")
_MOVED = re.compile(rf"^\W*{_LINKS}(?:(?:which|what|who|quel(?:le)?s?|lesquel(?:le)?s|lequel|laquelle)(?:\s+\w+)?\s+(?:is|are|has|have|a|ont|est|sont|s'est|se)?\s*(?:the\s+)?(?:(?:getting|got|gets?|le\s+plus|plus)\s+)?|(?:the|le|la|les)\s+)?"
                    r"(?P<how>worse|better|worsen\w*|improv\w*|increas\w*|decreas\w*|gr[eo]w\w*|r[io]s(?:e|es|ing|en)|drop\w*|fell|mov(?:ed|es|ing)|chang(?:ed|es|ing)|degrad\w*|amelior\w*|augment\w*|baiss\w*|"
                    r"(?:biggest|largest|highest)\s+(?:increase|decrease|drop|rise|change|move)|plus\s+(?:grosse|forte|grande)\s+(?:hausse|baisse|augmentation))(?:\s+(?:the\s+most|most|le\s+plus|plus|lately|recently))?\W*$")


def taken_out(q: str, known: dict[str, tuple[str, str]]) -> tuple[str, list[tuple[str, str]]]:
    """(the question without it, [(the field that names it or "", the name)]) of "failed jobs by application without SHOP and STOCK", "remove SHOP". `known`: {the name in small letters:
    (field, name)} of what the question names and of the lines of the answer before. "Orders not delivered" takes nothing out: a state is a condition."""
    some = sorted((n for n in known if re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", q, re.I)), key=len, reverse=True)
    if not some:
        return q, []
    name = "(?:" + "|".join(re.escape(n) for n in some) + r")(?![\w-])"
    m = re.search(rf"(?<![\w-]){_OUT}\s+(?P<who>{_OF}{name}{_KIND}(?:\s*(?:,\s*(?:(?:and|et|or|ou)\b)?|\b(?:and|et|or|ou|nor|ni)\b|&)\s*{_OF}{name}{_KIND})*)", q, re.I)
    if m is None:
        return q, []
    out = [known[x.lower()] for x in re.findall(name, m.group("who"), re.I)]
    rest = f"{q[:m.start()]} {q[m.end():]}"
    return (" ".join(rest.split()).strip(" ,;") if re.sub(rf"^\W*{_LINKS}", "", f"{norm(rest)} ").strip(" ?!.,;:") else ""), list(dict.fromkeys(out))


_ONLY_OUT = re.compile(rf"^\W*{_LINKS}(?:{_BUT_FOR}|{_ORDER}|drop)\s+{_OF}(?P<who>[\w.:-]+(?:\s*(?:,|\b(?:and|et|or|ou)\b)\s*[\w.:-]+)*){_KIND}(?:\s+please)?\W*$", re.I)


def nobody_out(q: str) -> str:
    """"PRICE" of "remove PRICE", when `taken_out` knows no such name: said at once, never looked for. Another word ("without returns", "without France") is a condition: ""."""
    m = _ONLY_OUT.match(q)
    return m.group("who") if m and all(re.search(r"[A-Z]{2}|\d", w) for w in re.split(r"\s*(?:,|\b(?:and|et|or|ou)\b)\s*", m.group("who")) if w) else ""


_IT_IS = r"(?:is|are|was|were|isn't|est[- ]ce(?:\s+que)?|c'est|c'etait|es)"
_FINE = r"(?:normal|usual|expected|ok|okay|fine|good|habituel|bon|bien)"
_LOT = r"(?:unusual|inhabituel|bad|a\s+lot|much|many|high|low|too\s+(?:much|many|high|low)|big|beaucoup|trop|eleve|haut|bas|mauvais|enorme|inquietant)"
_GOES = (r"(?:up|down|(?:in|de)creasing|rising|falling|growing|stable|better|worse|improving|evolving|changing|dropping|monte|baisse|augmente|diminue|evolue|change|stable|s'ameliore|(?:se\s+)?degrade|empire|progresse|chute)")
_TREND = re.compile(rf"^\W*{_LINKS}(?:{_SAY_IT}(?:trend|tendance|evolution|history|historique|courbe|curve|(?:line\s+)?(?:chart|graph)|graphique|graphe)(?:\s+(?:over\s+time|please|line|dans\s+le\s+temps|s'il\s+(?:te|vous)\s+plait))?|"
                    rf"(?:is|are)\s+(?:{_IT}|they|there)\s+(?:still\s+)?(?:going\s+|getting\s+)?{_GOES}|how\s+(?:does|do|did|has|have)\s+(?:{_IT}|they)\s+(?:evolve[sd]?|change[sd]?|move[sd]?|look\s+over\s+time)|"
                    rf"(?:est[- ]ce\s+que\s+)?(?:ca|cela|c'est|il|elle|ils|elles)\s+(?:en\s+(?:hausse|baisse)|{_GOES}(?:nt)?)|comment\s+(?:ca|cela|il|elle)\s+evolue|(?:ca|cela|il|elle)\s+evolue\s+comment|en\s+(?:hausse|baisse)|over\s+time|dans\s+le\s+temps|au\s+fil\s+du\s+temps|"
                    rf"(?:as\s+a|in\s+a|draw|plot|make)\s+(?:{_IT}|(?:a\s+)?(?:line\s+)?(?:chart|graph|curve|plot))|en\s+graphique|sur\s+un\s+graphique|graph\s+{_IT}|plot|graph|chart)\W*$")
_BY_TIME = re.compile(rf"^\W*{_LINKS}(?:(?:show|give|me|it|the|list|same|pareil|idem|donne|montre|moi)\s+)*(?:(?:by|per|each|every|par|chaque)\s+(?P<a>hour|day|week|heure|jour|semaine)|(?P<b>hour|day|week|heure|jour|semaine)\s+(?:by|par)\s+(?:hour|day|week|heure|jour|semaine)|(?P<c>hourly|daily|weekly))\W*$")
_SHORT = (                                                     # what people type after an answer, and the words that the program reads: English, French
    (re.compile(rf"^\W*{_LINKS}(?:{_IT_IS}\s+(?:{_IT}\s+)?|{_IT}\s+(?:is|est)\s+)?{_FINE}\s*(?:,?\s*(?:no|right|non|ca))?\s*\?+\W*$"), "is that normal?", "est-ce normal ?"),
    (re.compile(rf"^\W*{_LINKS}(?:{_IT_IS}\s+(?:{_IT}\s+)?|{_IT}\s+(?:is|est)\s+)?{_LOT}\s*(?:,?\s*(?:no|right|non|ca))?\s*\?+\W*$"), "is that unusual?", "est-ce inhabituel ?"),
    (re.compile(rf"^\W*{_LINKS}(?:again|refresh|reload|update(?:\s+it)?|once\s+more|encore(?:\s+une\s+fois)?|a\s+nouveau|rafraichi(?:s|r)?|actualise[rz]?)\W*$"), "same", "pareil"),
    (re.compile(rf"^\W*{_LINKS}(?:how\s+come|what\s+happened|what'?s?\s+(?:is\s+)?(?:the\s+reason|behind\s+it|going\s+on\s+there)|for\s+what\s+reasons?|comment\s+(?:ca\s+se\s+fait|se\s+fait[- ]il)|que\s+s'est[- ]il\s+passe|a\s+cause\s+de\s+quoi)\W*$"), "why?", "pourquoi ?"),
    (re.compile(rf"^\W*{_LINKS}(?:(?:are\s+you|you)\s+sure|really|how\s+do\s+you\s+know(?:\s+(?:that|this|it))?|is\s+(?:it|that|this)\s+(?:true|correct|right|reliable)|(?:t'es|tu\s+es|vous\s+etes|es[- ]tu|etes[- ]vous)\s+sure?s?|vraiment|"
                r"c'est\s+(?:vrai|sur|exact|fiable)|comment\s+(?:le\s+)?(?:sais[- ]tu|savez[- ]vous|tu\s+(?:le\s+)?sais))(?:\s+(?:of|about|de)\s+(?:that|this|it|ca|cela))?\W*$"), "where do these numbers come from?", "d'o\u00f9 viennent ces chiffres ?"),
    (re.compile(rf"^\W*{_LINKS}(?:compare(?:\s+(?:it|them|that))?|comparer?|comparez|compare[- ](?:le|les)|(?:versus|than|vs|compared\s+(?:to|with))\s+before|(?:par\s+rapport\s+a|comme|compare\s+a)\s+avant)\W*$"), "compared to the previous period?", "par rapport \u00e0 la p\u00e9riode pr\u00e9c\u00e9dente ?"),
)
_OPPOSITE = re.compile(rf"^\W*{_LINKS}(?:(?:the\s+)?(?:opposite|reverse|other\s+way(?:\s+(?:a)?round)?)(?:\s+(?:it|order|the\s+order|that))?|(?:in\s+)?(?P<up>ascending)(?:\s+order)?|(?:in\s+)?(?P<down>descending)(?:\s+order)?|l'inverse|dans\s+l'autre\s+sens|(?:(?:par\s+|en\s+)?ordre\s+|tri\s+)?(?:(?P<monte>croissant)|(?P<baisse>decroissant)))\W*$")


_IT_THEN = re.compile(rf"^\W*{_LINKS}(?:(?:what|how\s+(?:much|many|high|big))(?:\s+(?:is|are|was|were|'s))?(?:\s+(?:{_IT}|they|there))?(?:\s+(?:is|are|was|were))?|(?:combien|c'est\s+combien|c'etait\s+combien|qu'en\s+est[- ]il))\s+(?P<when>\S.*?)\W*$")
_NOW = re.compile(r"(?:right\s+)?now|at\s+(?:the|this)\s+moment|currently|maintenant|en\s+ce\s+moment|actuellement")


_THAN = re.compile(rf"^\W*{_LINKS}(?:(?:{_IT_IS}|did|has)\s+(?:(?:{_IT}|they|there)\s+)?)?(?:get\s+|got\s+|gotten\s+|been\s+)?(?:much\s+|a\s+lot\s+|really\s+|bien\s+|plus\s+|moins\s+)?(?:worse|better|higher|lower|more|less|fewer|slower|faster|the\s+same|different|bigger|"
                   r"pire|mieux|haut|bas|eleve|lent|rapide|pareil|bon|mauvais|grand)\s+(?:than|as|from|qu'|que?)\s*(?P<when>\S.*?)\W*$")


_BEFORE_IT = re.compile(r"before|avant|(?:the\s+)?(?:hour|day|week|month|quarter|year|night)\s+before|(?:(?:la|le|l')\s*)?(?:semaine|mois|jour|annee|nuit)\s+d'avant")


def plainly(q: str, last: dict[str, Any], days: float, french: bool = False) -> tuple[str, bool]:
    """(the question in the words that the program reads, whether its trend is asked): "is it a lot?" is "is that normal?", "is it going up?", "as a chart" are the figure day by day, over two weeks
    when the last answer was of a shorter time (`days`)."""
    if not last.get("measures"):
        return q, False
    plain = norm(q)
    if _TREND.match(plain) or (m := _BY_TIME.match(plain)) and (m.group("a") or m.group("b") or m.group("c"))[:3] in ("day", "jou", "dai") and days <= 2:
        return ("par jour" if french else "per day") + ((", 15 derniers jours" if french else ", last 15 days") if days <= 8 else ""), True
    if (m := _IT_THEN.match(plain)) and (_NOW.fullmatch(m.group("when")) or _ITS_DATE.fullmatch(m.group("when"))):      # ("what is it now?")
        return f"{'et' if french else 'and'} {m.group('when')}?", False
    if (m := _THAN.match(plain)) and (_ITS_DATE.fullmatch(m.group("when")) or _BEFORE_IT.fullmatch(m.group("when"))):      # ("is it worse than yesterday?")
        if m.group("when") in ("before", "avant"):
            return "par rapport \u00e0 la p\u00e9riode pr\u00e9c\u00e9dente ?" if french else "compared to the previous period?", False
        return ("par rapport \u00e0 " if french else "compared with ") + m.group("when") + "?", False
    if (m := _OPPOSITE.match(plain)) and any(x[1] for x in last["measures"]):
        low = True if m.group("down") or m.group("baisse") else False if m.group("up") or m.group("monte") else (last.get("plan") or {}).get("lowest") or any(isinstance(m[2], dict) and m[2].get("lowest") for m in last["measures"])
        return (("et le plus haut ?" if low else "et le plus bas ?") if french else "and the highest?" if low else "and the lowest?"), False
    return next(((fr if french else en) for rx, en, fr in _SHORT if rx.match(plain)), q), False


def turned(q: str) -> bool:
    """"The opposite", "in descending order": of a list."""
    return _OPPOSITE.match(norm(q)) is not None


def by_time(q: str) -> bool:
    """"Per hour", "day by day" and nothing else: of what was just read."""
    return _BY_TIME.match(norm(q)) is not None


_EACH = re.compile(rf"^\W*{_LINKS}(?:for\s+)?(?:each|every)\s+(?P<a>[a-z][\w.-]*)\W*$|^\W*{_LINKS}(?:pour\s+)?chaque\s+(?P<b>[a-z][\w.-]*)\W*$")
_BY_TWO = re.compile(rf"^\W*{_LINKS}(?:by|per|par)\s+(?P<a>[a-z][\w.-]*)\s+(?:and|et|then|puis)\s+(?:(?:by|per|par)\s+)?(?P<b>[a-z][\w.-]*)\W*$")


def in_short(q: str, last: dict[str, Any], has: Any, low_is_good: Any) -> str:
    """"For what reason?": "by reason", "best country?" after the revenue: "by country", when the source of the answer before has this field (`has`). Else the question as it is.
    `low_is_good`: of what was read (failures, a duration)?"""
    if last.get("measures") and (m := _END_BY.match(norm(q))) and has(m.group("by")):
        end = m.group("end")
        low = end in ("lowest", "smallest", "least") or end in _GOOD and low_is_good() or end in _WRONG and not low_is_good()
        return (f"et par {m.group('by')}" if last.get("french") else f"and by {m.group('by')}") + (" (lowest)?" if low else "?")
    if last.get("measures") and (m := _COMES_MOST.match(norm(q))) and has(m.group("by") or m.group("it")):
        return f"et par {m.group('by') or m.group('it')} ?" if last.get("french") else f"and by {m.group('by') or m.group('it')}?"
    if last.get("measures") and (m := _EACH.match(norm(q))) and has(m.group("a") or m.group("b")):
        return f"par {m.group('b') or m.group('a')}" if last.get("french") else f"by {m.group('a') or m.group('b')}"
    if last.get("measures") and (m := _WHICH.match(norm(q))) and has(m.group("by")):
        return f"par {m.group('by')}" if last.get("french") else f"by {m.group('by')}"
    return q


_TOGETHER = re.compile(r"\b(?:together|combined|altogether|in\s+all|in\s+total|total|sum|or|both\s+of\s+them\s+together|ensemble|cumul\w*|au\s+total|somme|confondue?s|ou)\b")


def refused(q: str, name: str) -> bool:
    """SUCCESS of "failed and not SUCCESS": the question leaves it out."""
    return re.search(r"\b(?:not|nor|without|except(?:ing|\s+for)?|excluding|(?:other|rather)\s+than|instead\s+of|n't|sans|sauf|hors|pas|ni|plut[o\u00f4]t\s+que|au\s+lieu\s+de)\s+(?:(?:for|of|in|on|from|the|a|an|de|du|en|sur|la|le|les|pour|dans)\s+){0,2}" + re.escape(name) + r"\b",
                     q, re.I) is not None


def together(q: str) -> bool:
    """"The failed jobs of A and B together", "of A or B", "the total of A and B": one number for all of them. Else each has its own."""
    return _TOGETHER.search(norm(q)) is not None


def _dateless(q: str) -> str:
    """What is asked of the answer before, without the other date that it is asked for: "when was the peak last week?", "in % yesterday"."""
    plain = norm(q)
    return " ".join(_ITS_DATE.sub(" ", plain).split()) or plain


def calculation(q: str) -> str:
    """"sum" of "and the total?", "avg" of "what is the average?", "all" of "how many in all?", "add them up": the figure just read, calculated in another way, also for another date
    ("yesterday's total?"); "": something else."""
    plain = _dateless(q)
    m = None if (whole := _IN_ALL.match(plain)) else _CALCULATE.match(plain)
    return "all" if whole else next(k for k in _CALC if m.group(k)) if m else ""


def percentage(name: str, french: bool) -> str:
    """The name of what "in %" gives: "percentage of failed jobs"."""
    return f"{'pourcentage de' if french else 'percentage of'} {name}"


def calculated(name: str, agg: str, french: bool) -> str:
    """"average revenue" is "total revenue" once it is summed."""
    bare = " ".join(_CALCULATED.sub(" ", name).split()).strip(" ,") or name
    return f"{bare}, {_CALLED[agg][1]}" if french else f"{_CALLED[agg][0]} {bare[:1].lower() + bare[1:] if bare[1:2].islower() else bare}"


def by_two(q: str) -> tuple[str, str]:
    """("robot", "zone") of "by robot and zone": one split at a time, the other one is said. ("", ""): something else."""
    m = _BY_TWO.match(norm(q))
    return (m.group("a"), m.group("b")) if m else ("", "")


_BOTH = re.compile(r"\b(?:by|per|par)\s+(?:the\s+|l[ea]s?\s+)?(?P<a>[a-z][\w.-]*)\s+(?:and|et|then|puis)\s+(?:(?:by|per|par)\s+)?(?:the\s+|l[ea]s?\s+)?(?P<b>[a-z][\w.-]*)")


def by_both(q: str) -> list[str]:
    """(0.22.0) ["team", "severity"] of "alerts by team and severity today": a whole question, not only what follows an answer. []: it asks for one split."""
    m = _BOTH.search(norm(q))
    return [m.group("a"), m.group("b")] if m else []


def asks_share(q: str) -> bool:
    """"In %", "what share?", "en pourcentage": of what was just read."""
    return _SHARE.match(_dateless(q)) is not None


def asks_if_right(q: str) -> bool:
    """"Is there a problem with them?", "is that a problem?", "should I be worried?": of what was just read, yes or no."""
    return _IF_RIGHT.match(norm(q)) is not None or any(rx.match(norm(q)) for rx, _en, _fr in _SHORT[:2])      # ("is that normal?", "is it a lot?")


def they_are(q: str) -> str:
    """"late" of "are they late?", "how many of them are late?", "combien sont en retard ?": what is asked of the records just read; "": something else."""
    m = _ARE.match(norm(q))
    return " ".join(w for w in m.group("what").split() if w not in _LITTLE) if m else ""


# (0.19.1) the ones in another state: "the late ones", "and the failed ones?", "how many failed?", "only the open ones", "et ceux en retard ?"
_IN_STATE = re.compile(r"(?:(?:ok|and|et|now|so|then|also|what about|how about|show me|give me|list|montre moi|only|just|seulement|uniquement|i want|maintenant) )*"
                       r"(?:(?P<many>how many|combien)(?: (?:of|d)? ?(?:them|those|these|entre eux|entre elles))?(?: (?:are|were|is|was|have|had|got|sont|etaient|ont))?|"
                       r"(?P<which>which(?: ones?)?|lesquel(?:le)?s|what ones)(?: (?:are|were|have|had|got|sont|etaient|ont))?|(?:the|those|les?|la)(?: ones?)?(?: (?:that|which|qui))?(?: (?:are|were|have|sont|etaient|ont))?|"
                       r"(?:the )?(?:ones?|those) (?:that|which)(?: (?:are|were|have))?|(?:ceux|celles)(?: qui)?(?: (?:sont|etaient|ont))?)?"
                       r" ?(?P<what>[a-z]+(?: [a-z]+)?)(?: (?:ones?|those|them|already|too|also|aussi|deja))*")
_THEM_OF = re.compile(r"\b(?:of (?:them|those|these)|d'entre (?:eux|elles)|among (?:them|those))\b")


def in_state(q: str) -> tuple[str, str]:
    """(the state, "many", "which", "among" or "") of a short question that names a state and nothing else, of what was just read; ("", ""): something else."""
    plain = _dateless(q)
    m = _IN_STATE.fullmatch(" ".join(re.sub(r"[?!.,;']", " ", plain).split()))
    if m is None or not re.search(r"\b(?:ones?|them|those|these|which|how many|combien|ceux|celles|lesquel\w*|eux|elles)\b|^(?:and|et|only|just|seulement|what about|how about)\b", plain):
        return "", ""
    what = " ".join(w for w in m.group("what").split() if w not in _LITTLE and w not in ("en", "ones", "one"))
    return what, "among" if _THEM_OF.search(plain) else "many" if m.group("many") else "which" if m.group("which") else ""


# the words that say a state, whatever the source calls it
STATES = set("""pending waiting running queued scheduled started finished completed complete done closed open opened resolved solved cancelled canceled rejected refused approved accepted validated failed late delayed missing blocked stuck
    paused stopped active inactive killed lost returned refunded paid unpaid shipped sent delivered received processed unprocessed expired successful critical urgent escalated confirmed unconfirmed aborted skipped suspended archived
    attente cours lances lancees planifies planifiees demarres demarrees finis finies termines terminees clos closes fermes fermees ouverts ouvertes resolus resolues annules annulees refuses refusees valides validees acceptees rates ratees echoues echouees
    retard bloques bloquees arretes arretees actifs actives inactifs inactives perdus perdues rembourses remboursees payes payees impayes impayees envoyes envoyees expedies expediees livres livrees recus recues traites traitees expires expirees
    critiques urgents urgentes confirmes confirmees suspendus suspendues""".split())


def state_word(q: str) -> str:
    """(0.19.1) The state of "and the pending ones?", one word that says a state in every language of the trade. "": another question."""
    what = in_state(q)[0]
    return what if what in STATES else ""


_IS_IT = r"(?:is|was|were|are) (?:it|that|this|they|these|those)(?: (?:on|in|from|for|at|about|by|of|mostly|mainly|also|really))*(?: the)?|(?:c'est|c'etait|est-ce(?: que c'est)?|etait-ce)(?: (?:bien|sur|dans|pour|de|chez|surtout))*(?: (?:le|la))?"
_FIRST = (r"(?:the |really |still |also |le |la |bien |toujours )*(?:worst|first|highest|top|biggest|lowest|most|leader|number one|main one|slowest|busiest|pire|premiere?|plus \w+|principale?)(?: (?:one|of them|of all|de tous|de toutes|again|encore|\w+))?")


def is_it(q: str, name: str) -> bool:
    """(0.19.1) "Was that on POOL_B?", "is SHOP the worst?", "c'est surtout SHOP ?" after a list: yes or no, and its place in it."""
    plain = " ".join(re.sub(r"[?!.,;]", " ", _dateless(q)).split())
    n = re.escape(norm(name))
    return re.fullmatch(rf"(?:(?:and|so|but|et|donc|mais) )*(?:(?:{_IS_IT}) (?:{n})|(?:is|was|are) {n} {_FIRST}|{n} (?:est|etait) {_FIRST})", plain) is not None


_LENGTH = re.compile(r"\bhow long\b|\bcombien de temps\b")      # ("the average duration" names a figure: it is asked as one)
_OF_LENGTH = set("""how long did do does has have is was were are it they this that these those them take takes taken lasted run runs took to finish complete process on average in total and so ok but et mais alors donc il elle ils elles ca cela
    a ont est mis met mettent pris prend prennent dure duree durent duration combien de temps pour finir tourner traiter each one chacun chacune en moyenne sa leur its their the la s what quelle""".split())


def how_long(q: str) -> bool:
    """(0.19.1) "How long did it take?", "il a mis combien de temps ?": of what was just read, nothing else is named."""
    plain = _dateless(q)
    return _LENGTH.search(plain) is not None and set(re.findall(r"[a-z0-9]+", plain)) <= _OF_LENGTH


def few_asked(q: str) -> int:
    """2 of "just the first two", "only the top 2", "the first two only"; 0: something else ("the top 5 customers" asks for another list)."""
    m = _FEW.match(_dateless(q))
    said = (m.group("a") or m.group("b") or m.group("c")) if m else ""
    return int(said) if said.isdigit() else _NUMBERS.get(said, 0)


def end_asked(q: str) -> str:
    """"low" of "and the least?", "high" of "the highest one?", "best", "worst": an end of the list that was shown; "": something else."""
    plain = _dateless(q)
    m = _LEAST.match(plain)
    return "" if m is None else "best" if m.group("best") else "worst" if m.group("worst") else "high" if _MOST.search(plain) else "low"


def asks_of_it(q: str) -> bool:
    """"What is the most serious one?", "what should I do about it?", "anything else?": of the state that was just told, whose figures say it."""
    return _OF_IT.search(norm(q)) is not None


def asks_peak(q: str) -> bool:
    """"When was the peak?", "at what time was it the highest?" """
    return _PEAK.match(_dateless(q)) is not None


def asks_moved(q: str) -> bool:
    """"Which one is getting worse?", "the biggest increase": of what was read, against the period before."""
    return _MOVED.match(_dateless(q)) is not None


_UP = re.compile(r"\b(?:go(?:ne|ing|es)?|went) up\b|\b(?:increas|grow|augment|progress)\w*\b|\b(?:grew|rose|risen|rising)\b|\ben hausse\b|\b(?:a|ont|est|sont) (?:\w+ )?(?:monte|grimpe)e?s?\b")
_DOWN = re.compile(r"\b(?:go(?:ne|ing|es)?|went) down\b|\b(?:decreas|declin|dropp|diminu)\w*\b|\b(?:fell|fallen|falling|drop)\b|\ben baisse\b|\b(?:a|ont|est|sont) (?:\w+ )?(?:baisse|chute)e?s?\b")
_YES_NO = re.compile(r"^\W*(?:(?:so|and|but|ok|hi|hello|et|mais|alors|donc|bonjour)\W+)*(?:is|are|was|were|do|does|did|has|have|est|sont|est[- ]ce que|les?|la|l'|nos|on)\b")
_NOUN_UP = re.compile(r"^\W*(?:(?:is|are|was|were|and|so) )?(?:the |our |my )?([a-z]+s|[a-z]+ [a-z]+s) (up|down) (?=(?:this|last|in|over|since)\b)")


def which_way(q: str) -> tuple[str, str]:
    """(0.19.1) ("up", "") of "did the returns go up last month?", a yes or no about a rise; ("up", "returns") of "returns up last month?", whose noun may be a server
    that is up; ("", ""): something else."""
    plain = norm(q).replace("\u2019", "'")
    if m := _NOUN_UP.search(plain):
        return m.group(2), m.group(1)
    up, down = _UP.search(plain) is not None, _DOWN.search(plain) is not None
    return ("up" if up else "down", "") if up != down and _YES_NO.search(plain) else ("", "")


def before(start: dt.datetime, end: dt.datetime) -> dt.timedelta:
    """How far back the period before is: a day for hours, seven for days, else its own length."""
    long = end - start
    return dt.timedelta(days=1) if long <= dt.timedelta(days=1) else dt.timedelta(days=7) if long <= dt.timedelta(days=7) else dt.timedelta(days=-(-long // dt.timedelta(days=1)))
