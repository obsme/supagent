"""(0.19.0) No connection of Superset's own pool is held while another server is waited for."""

from __future__ import annotations

import threading
import time

import pytest


def _held() -> int:
    from superset.extensions import db

    return 1 if db.session().in_transaction() else 0


def test_a_wait_gives_the_connection_back_and_what_was_read_stays_readable(app):
    from superset.extensions import db

    from supagent.common import let_go, lets_go
    from supagent.knowledge.stopping import watching
    from supagent.models import Setting

    with app.app_context():
        db.session.query(Setting).filter_by(key="t.let").delete()
        db.session.add(Setting(key="t.let", value="1"))
        db.session.commit()
        row = db.session.query(Setting).filter_by(key="t.let").one()
        assert row.value == "1" and _held()
        let_go()
        assert not _held() and row.value == "1" and not _held(), "nothing is read again for what was read"
        assert db.session().expire_on_commit is True
        row.value = "2"                                      # something to write: nothing is kept before its time
        let_go()
        assert db.session.dirty
        db.session.rollback()
        assert db.session.query(Setting).filter_by(key="t.let").one().value == "1"
        with watching(7):                                    # a learning writes while it reads
            let_go()
            assert _held()
        let_go()

        class Server:
            def ask(self, x, y=0):
                """doc"""
                return x + y, _held()

        s = Server()
        lets_go(s, "ask", "not_there")
        lets_go(None, "ask")
        db.session.query(Setting).first()
        assert s.ask(1, y=2) == (3, 0) and s.ask.__doc__ == "doc"
        db.session.query(Setting).filter_by(key="t.let").delete()
        db.session.commit()
    let_go()                                                  # (outside an application: nothing to give back)


@pytest.mark.parametrize("name", ["promagg", "osagg"])
def test_every_source_is_waited_for_without_a_connection(app, monkeypatch, name):
    """The client itself lets go: whoever asks, and whatever was read in between."""
    import types

    from superset.extensions import db

    from supagent import sources
    from supagent.models import Setting

    seen = []

    class Client:
        def _call(self, *a, **k):
            seen.append(_held())
            return []

    conn = types.SimpleNamespace(client=Client(), transport=Client(), fixed_now="x")
    module = __import__(name)
    monkeypatch.setattr(module, "connect", lambda **k: conn)
    url = {"promagg": "promagg://h:9090/", "osagg": "osagg://h:9200/"}[name]
    base = types.SimpleNamespace(id=0, sqlalchemy_uri_decrypted=url, get_extra=lambda: {}, backend=name)
    with app.app_context():
        got = sources._promagg_connection(base) if name == "promagg" else sources._connection(base, extract=False)
        db.session.query(Setting).first()
        assert _held()
        (got.client if name == "promagg" else got.transport)._call("GET", "/x")
        assert seen == [0]


def test_a_thread_that_waits_for_another_holds_nothing(app):
    import datetime as dt

    from superset.extensions import db

    from supagent.light.reading import Shared
    from supagent.light.window import Window
    from supagent.models import Setting

    now = dt.datetime(2026, 9, 24)
    shared, seen, go = Shared(Window(now, now, "x"), now), [], threading.Event()

    def first():
        shared.once("k", lambda: go.wait(5) and "made")

    def second():
        with app.app_context():
            db.session.query(Setting).first()
            s = db.session()
            threading.Timer(0.3, lambda: (seen.append(s.in_transaction()), go.set())).start()
            seen.append(shared.once("k", lambda: "again"))
            db.session.remove()

    a = threading.Thread(target=first)
    a.start()
    time.sleep(0.1)
    b = threading.Thread(target=second)
    b.start()
    a.join(6), b.join(6)
    assert seen == [False, "made"]
