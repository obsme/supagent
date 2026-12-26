"""(0.19.1) A word that nothing here has: looked for once by the LLM in the list of what is measured; one meaning is read and said, several are asked back, and what the person says is kept."""
from __future__ import annotations

import json

import pytest

from supagent.light import known, meant, teach
from tests.test_asking_0150 import data, form  # noqa: F401
from tests.test_conversation_0190 import FAILED, Said
from tests.test_light_mode import Talk, _ask, light  # noqa: F401

RUNS = form(source="S1", calculate="count", name="failed runs", only=FAILED)


def lines(*some):
    """What the LLM says that the word can mean: the numbers of the lines that begin with these words."""
    def say_(messages):
        said = messages[0]["content"].split("LINES\n")[1].split("\n")
        return json.dumps({"lines": [n for w in some for n, x in enumerate(said, 1) if x.partition(". ")[2].startswith(w)]})
    return say_


class Words(Talk):
    """The LLM of a test: `means` for the word, then the forms."""

    def __init__(self, means, *forms):
        super().__init__(*forms)
        self.means, self.asked_words = means, []

    def form(self, messages, tool, max_tokens, example=""):
        if tool[0]["function"]["name"] == "can_mean":
            self.asked_words.append(messages[-1]["content"])
            return {"content": self.means(messages)}
        return super().form(messages, tool, max_tokens, example)


def _then(monkeypatch, first, q, llm):
    return _ask(monkeypatch, q, llm, earlier=[Said(first)])


@pytest.mark.parametrize("q, word", [("how many failed voyages yesterday?", "voyages"), ("are there more voyages than last week?", "voyages"), ("combien de trajets hier ?", "trajets"), ("how many failed runs yesterday?", ""),
                                     ("what is the most serious one?", ""), ("did we have more failed runs than usual on Monday?", ""), ("how long does it take?", ""), ("how many sessions?", ""), ("the database connections", ""),
                                     ("what is the evolution of the failed runs?", ""), ("which one is worse?", ""),
                                     ("quelque chose de bizarre avec les runs hier ?", ""), ("le run de la nuit a fini \u00e0 l'heure ?", ""), ("anything weird on the runs?", "")])
def test_a_thing_nobody_knows(data, q, word):  # noqa: F811
    assert meant.unknown(q) == word


def test_one_meaning_is_read_and_said(data, monkeypatch):  # noqa: F811
    llm = Words(lines("parcel runs"), RUNS)
    text, _t, a = _ask(monkeypatch, "how many failed voyages yesterday?", llm)
    assert "**\u201cvoyages\u201d** was read as **parcel runs**" in text and "**150**" in text and a.state == "" and len(llm.asked_words) == 1, text
    assert known.words_kept() == []                            # (the LLM's own choice is never kept)


def test_several_meanings_are_asked_back_and_the_choice_is_kept(data, monkeypatch):  # noqa: F811
    llm = Words(lines("parcel runs", "conveyor stops"), RUNS)
    q = "how many failed voyages yesterday?"
    text, trace, a = _ask(monkeypatch, q, llm)
    assert a.state == "unclear" and a.choices == ["how many failed parcel runs yesterday?", "how many failed conveyor stops yesterday?"] and "**150**" not in text, text
    assert text.startswith("I do not know **\u201cvoyages\u201d** here. What do you mean?") and "1. how many failed parcel runs yesterday?" in text and "remember" in text, text
    assert trace[-1]["args"]["state"]["names"] == a.choices    # (the page makes a button of each)
    text, _t, a = _then(monkeypatch, trace, a.choices[0], Words(lines(), RUNS))
    assert "**150**" in text and [(w, m) for w, m, _d in known.words_kept()] == [("voyages", "parcel runs")], text
    llm = Words(lines("conveyor stops"), RUNS)                        # (the next one who says it is not asked, nor is the LLM)
    text, _t, a = _ask(monkeypatch, "failed voyages by robot yesterday", llm)
    assert llm.asked_words == [] and "read as **parcel runs**" in text, text
    assert teach.listed()["chosen"][0]["words"] == ["voyages"]
    teach.take_out("chosen:word:voyages", "admin")
    assert known.words_kept() == []


@pytest.mark.parametrize("said, kept", [("2", "servers"), ("the first one", "parcel runs"), ("parcel runs", "parcel runs"), ("I mean the parcels", "parcels"), ("how many failed runs yesterday?", ""), ("yesterday", ""), ("blorg", "")])
def test_what_a_person_replies(data, said, kept):  # noqa: F811
    asked = {"word": "voyages", "question": "how many failed voyages yesterday?", "options": ["parcel runs", "servers"]}
    assert meant.reply(said, asked, dated=said == "yesterday") == kept


def test_never_asked_twice_and_no_meaning_changes_nothing(data, monkeypatch):  # noqa: F811
    llm = Words(lines(), RUNS, RUNS)
    text, _t, a = _ask(monkeypatch, "how many failed voyages yesterday?", llm)
    assert a.state != "unclear" and len(llm.asked_words) == 1, text
    llm = Words(lines("parcel runs", "conveyor stops"), RUNS, RUNS)
    _text, trace, a = _ask(monkeypatch, "how many failed voyages yesterday?", llm)
    assert a.state == "unclear"
    llm = Words(lines("parcel runs", "conveyor stops"), RUNS, RUNS)
    _text, _t, a = _then(monkeypatch, trace, "how many failed voyages yesterday?", llm)
    assert a.state != "unclear" and llm.asked_words == []
