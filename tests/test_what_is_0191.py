"""0.19.1: "what is SHOP?" is answered by the map (what it is, its team, its servers), and the next question is of it; what is not applied, and what is wrong, are said first."""
import pytest

from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_light_mode import Talk, _ask, light  # noqa: F401


@pytest.mark.parametrize("q, itself", [
    ("What is SHOP?", True), ("what's SHOP", True), ("what does SHOP do?", True), ("tell me about SHOP", True), ("tell me what SHOP is", True), ("what is the application SHOP?", True), ("what do you know about SHOP?", True),
    ("c'est quoi SHOP ?", True), ("SHOP c'est quoi ?", True), ("qu'est-ce que SHOP ?", True), ("que fait SHOP ?", True), ("\u00e0 quoi sert SHOP ?", True), ("parle-moi de SHOP", True), ("explain SHOP please", True),
    ("what is the status of SHOP?", False), ("what is wrong with SHOP?", False), ("what is SHOP's error rate?", False), ("what about SHOP?", False), ("what is SHOP doing today?", False), ("what is the revenue of SHOP?", False),
    ("is SHOP ok?", False), ("what does SHOP cost per day?", False)])
def test_what_asks_for_the_thing_itself(q, itself):
    from supagent.light import linked

    assert linked.what_is(linked.norm(q.replace("\u2019", "'")), ["applications/SHOP"]) is itself


def test_two_things_are_no_what_is():
    from supagent.light import linked

    assert not linked.what_is("what is shop?", ["applications/SHOP", "applications/STOCK"]) and not linked.what_is("what is it?", [])


@pytest.mark.parametrize("q, status, whole", [
    ("is it ok?", False, "how is SHOP?"), ("any problem?", True, "how is SHOP?"), ("are they fine?", False, "how is SHOP?"), ("how is production?", True, "how is production?"), ("is everything ok?", True, "is everything ok?")])
def test_after_the_map_its_state_is_the_one_of_that_thing(q, status, whole):
    from supagent.light import talk

    assert talk.meant(q, {"linked": "SHOP", "question": "what is SHOP?"}, status, lambda _q: []) == whole
    assert talk.meant("ca va ?", {"linked": "SHOP", "french": True, "question": "c'est quoi SHOP ?"}, False, lambda _q: []) == "comment va SHOP ?"


def test_who_owns_it_after_what_is_it():
    from supagent.light import talk

    last = {"linked": "SHOP", "question": "what is SHOP?", "things": [{"application": "SHOP"}]}
    assert talk.meant("who owns it?", last, False, lambda _q: []) == "who owns SHOP?"


@pytest.mark.parametrize("before, q, whole", [
    ("what is SHOP?", "and STOCK?", "what is STOCK?"), ("what runs on srv-3?", "and srv-4?", "what runs on srv-4?"), ("tell me about SHOP; what is SHOP linked to?", "what about STOCK?", "what is STOCK linked to?"),
    ("what is SHOP?", "and yesterday?", "and yesterday?"), ("what is it linked to?", "and STOCK?", "and STOCK?")])
def test_the_same_question_of_the_other_one(before, q, whole):
    from supagent.light import talk

    last = {"linked": "srv-3" if "srv-3" in before else "SHOP", "question": before}
    assert talk.same_link(q, last, lambda name: name in ("STOCK", "srv-4")) == whole
    assert talk.same_link(q, {"question": before}, lambda name: True) == q      # (the answer before was not of the map)


def test_what_is_not_normal_stands_in_the_first_line():
    from supagent.light import say

    told = "**No, this is not normal.**\n\n**A** has the highest capacity: **160**.\n\n| Pool | Waiting |\n|---|---|\n| A | 5 |\n\n**Unusual**: B, waiting (+265%).\n\nSource: x"
    assert say.odd_first(told, False).split("\n\n")[0] == "**No, this is not normal.** **Unusual**: B, waiting (+265%)." and say.odd_first(told, False).count("Unusual") == 1
    assert say.odd_first("**Yes, this is normal.**\n\nx\n\n**Unusual**: B.", False).startswith("**Yes, this is normal.**\n\nx") and say.odd_first("**No, this is not normal.**\n\nx", False) == "**No, this is not normal.**\n\nx"


def test_a_name_that_is_a_part_of_the_condition_is_applied(data, monkeypatch):  # noqa: F811
    """Seen: "trades of FX": DESK = FX_ASIA or FX_OPTIONS, under "for all, not only FX: this source has no asset class"."""
    from supagent.light.agent import LightAgent

    held = [(1, [], {"agg": "count", "only": [["DESK", "=", ["FX_ASIA", "FX_OPTIONS"]]], "part": []})]
    places = {"FX": [("field", "S", "ASSET_CLASS", "", "FX")], "EQUITY": [("field", "S", "ASSET_CLASS", "", "EQUITY")]}
    monkeypatch.setattr(LightAgent, "_where", lambda self, found: {k: k for k in found})
    monkeypatch.setattr(LightAgent, "_states", lambda self, *_a: set())
    a = LightAgent.__new__(LightAgent)
    assert a._not_held(held, "trades of FX and EQUITY", places) == {"EQUITY": "EQUITY"}
    held[0][2]["only"][0][2].append("RATES")                  # (one of them is no FX)
    assert "FX" in a._not_held(held, "trades of FX", places)


@pytest.mark.parametrize("q, some", [("the slowest apps", {"app"}), ("top 5 servers by memory", {"server", "memory"}), ("which apps fail the most?", {"app"}), ("failures per app", {"app"}), ("les serveurs les plus lents", {"serveur"}), ("failed jobs", set())])
def test_the_words_that_say_who_is_ranked(q, some):
    from supagent.light import several

    assert some <= several._each_word(q) and (some or not several._each_word(q)), several._each_word(q)


def test_the_lowest_of_those_below_a_limit(data, monkeypatch):  # noqa: F811
    from supagent.light import say
    from supagent.light.reading import Line, Reading
    from supagent.light.window import Window
    from tests.test_light_mode import NOW

    r = Reading(system="field", board="", board_title="", title="sum of PNL by DESK", called="total pnl", by="DESK", unit="EUR", status="ok")
    r.lines = [Line(name="A", value=-174.0, usual=10.0), Line(name="B", value=-3.0, usual=10.0), Line(name="C", value=50.0, usual=40.0)]
    r.every = {x.name: x.value for x in r.lines}
    text = say.asked([r], Window(NOW, NOW, "yesterday"), False, limit=("<", 0.0, "0"))
    assert "**A** has the lowest total pnl: **-174 EUR**" in text and "highest" not in text, text


TOP = "**SHOP** has the highest failed runs, part of all: **10.2%**.\n\n| Application | Failed |\n|---|---|\n| SHOP | 10.2% |\n| STOCK | 10.0% |\n\nSource: x"
LOW = TOP.replace("has the highest", "has the lowest")


@pytest.mark.parametrize("q, answer, french, begins", [
    ("is SHOP worse than STOCK?", TOP, False, "**Yes.**"), ("is STOCK worse than SHOP?", TOP, False, "**No.**"), ("does SHOP fail more than STOCK?", TOP, False, "**Yes.**"), ("is SHOP better than STOCK?", TOP, False, "**No.**"),
    ("is STOCK faster than SHOP?", TOP, False, "**Yes.**"), ("is SHOP lower than STOCK?", LOW, False, "**Yes.**"), ("is SHOP higher than STOCK?", LOW, False, "**No.**"),
    ("SHOP est-il pire que STOCK ?", TOP, True, "**SHOP**"), ("est-ce que SHOP a plus d'échecs que STOCK ?", TOP.replace("has the highest", "a le plus de"), True, "**Oui.**"),
    ("is SHOP higher than 80%?", TOP, False, "**SHOP**"), ("is SHOP worse than yesterday?", TOP, False, "**SHOP**"), ("which is worse, SHOP or STOCK?", TOP, False, "**SHOP**"), ("is PARCEL worse than STOCK?", TOP, False, "**SHOP**"), ("is SHOP better or worse than STOCK?", TOP, False, "**SHOP**"),
    ("is SHOP better than STOCK?", TOP.replace("failed runs, part of all", "total pnl"), False, "**SHOP**"), ("is SHOP better than STOCK?", TOP.replace("failed runs, part of all", "success rate"), False, "**Yes.**"),
    ("is SHOP worse than STOCK?", "**Yes.** " + TOP, False, "**Yes.** **SHOP**")])
def test_is_one_worse_than_the_other_begins_with_yes_or_no(q, answer, french, begins):
    from supagent.light import say

    assert say.than_first(answer, q, french).startswith(begins), say.than_first(answer, q, french)[:120]


@pytest.mark.parametrize("q, itself", [("is grafana down?", True), ("grafana est en panne ?", True), ("grafana is down", True), ("servers down in grafana", False), ("in grafana, is the network ok?", False), ("what is down in grafana?", False),
                                       ("are the grafana servers up?", False)])
def test_the_system_itself_or_what_is_in_it(q, itself):
    from supagent.light import agent as A

    assert bool(A._ITSELF("grafana").search(A.norm(q))) is itself


def test_whether_grafana_answers_is_not_known(data, monkeypatch):  # noqa: F811
    """Seen: "is grafana down?" gave "Normal: servers down 0", of a panel that Grafana shows."""
    from supagent.light.agent import LightAgent

    monkeypatch.setattr(LightAgent, "systems", lambda self: ["grafana", "superset"])
    text, trace, a = _ask(monkeypatch, "is grafana down?", Talk())
    assert text.startswith("**I do not know whether Grafana itself answers**") and a.state == "not_found" and trace[-1]["args"]["choices"] == ["How is production?", "Is any server down?"], text


@pytest.mark.parametrize("answer, without", [("**Yes.** Total pnl: 3", "Total pnl: 3"), ("**Yes**: 416 records in orders", "416 records in orders"), ("**No, this is not normal.** x", "**No, this is not normal.** x"), ("**Non** : 3 rapports", "3 rapports"),
                                             ("Failed jobs: 3", "Failed jobs: 3")])
def test_no_yes_on_a_figure_that_is_not_the_one_asked(answer, without):
    from supagent.light import say

    assert say.no_word(answer) == without
