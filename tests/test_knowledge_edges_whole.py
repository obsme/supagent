"""The knowledge at its edges: settings written by hand, an overview that does not hold, what a question names by its link, the audit's
findings, a work queue, and what the tools say when the dictionary or a table does not answer."""
from __future__ import annotations

import types

import pytest



def boom(*_a, **_k):
    raise RuntimeError("it did not answer")


@pytest.mark.parametrize("kind, given, kept", [("list", '["a", 3]', ["a", "3"]), ("list", "a, b ,", ["a", "b"]), ("list", ("a", 1), ["a", "1"]), ("bool", "on", True), ("bool", "no", False), ("int", None, 5), ("json", '{"a": 1}', {"a": 1}), ("json", "", None),
                                               ("float", "1.5", 1.5), ("choice", "b", "b"), ("other", "as it is", "as it is")])
def test_a_setting_as_it_is_written(kind, given, kept):
    from supagent.settings import Spec, _coerce

    assert _coerce(Spec("x.y", 5, kind, "", choices=("a", "b")), given) == kept


def test_a_choice_that_is_none():
    from supagent.settings import Spec, _coerce

    with pytest.raises(ValueError, match="x.y: one of a, b"):
        _coerce(Spec("x.y", "a", "choice", "", choices=("a", "b")), "c")


def test_the_work_that_follows_a_save_is_kept_until_it_is_done(app, monkeypatch):
    from supagent.knowledge import apply as A

    monkeypatch.setattr(A, "_JOBS", {"catalog": None, "prefixes": set(), "objects": set()})
    monkeypatch.setattr(A, "_WORKER", {"thread": types.SimpleNamespace(is_alive=lambda: True)})
    monkeypatch.setattr(A, "_state", lambda **kw: None)
    with app.app_context():
        A.later("catalog", before={"a": "first"})
        A.later("catalog", before={"a": "second"})
        A.later("objects", ids=[3, 4])
        A.later("chunks", prefix="note:")
    assert A._JOBS == {"catalog": {"a": "first"}, "prefixes": {"note:"}, "objects": {3, 4}}       # what the catalog said before the first of them


def test_the_size_of_the_vectors(ctx, monkeypatch):
    from supagent.knowledge import embeddings, pgstore

    assert pgstore._dims(None) is None
    monkeypatch.setattr(embeddings, "embed", lambda texts: [types.SimpleNamespace(shape=(384,))])
    assert pgstore._dims("zqx-unknown-model") == 384
    monkeypatch.setattr(embeddings, "embed", boom)
    assert pgstore._dims("zqx-unknown-model") is None


