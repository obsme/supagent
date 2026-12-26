"""(0.11.0) The review of the learning and the System map: each test a defect found, failing before its fix."""

from __future__ import annotations


def test_activating_an_index_again_brings_back_only_the_fields_it_took(ctx):
    """Data dictionary: a field the team deactivated on its own stays deactivated when its index is deactivated and
    activated again (activating the index brings back only the fields it took with it)."""
    from superset.extensions import db

    from supagent.knowledge.deactivate import is_deactivated, set_active
    from supagent.models import KObject, Meta, Source

    src = Source(database_id=990_102, database_name="deactivate review db", backend="osagg")
    db.session.add(src)
    db.session.flush()
    index = KObject(source_id=src.id, kind="index", parent="", name="people-*")
    secret, plain = (KObject(source_id=src.id, kind="field", parent="people-*", name=n) for n in ("ssn", "city"))
    db.session.add_all([index, secret, plain])
    db.session.commit()
    try:
        assert set_active(secret, False) == 1                     # the team: never use this field
        db.session.commit()
        assert set_active(index, False) == 2                      # the index and the field it takes with it
        db.session.commit()
        assert set_active(index, True) == 2
        db.session.commit()
        assert not is_deactivated(index) and not is_deactivated(plain)
        assert is_deactivated(db.session.get(KObject, secret.id))  # deactivated on its own: it stays so
        # an index deactivated before the fields it took were written down: all of them come back, as before
        set_active(index, False)
        db.session.commit()
        db.session.query(Meta).filter(Meta.key == "deactivated_with").delete(synchronize_session=False)
        db.session.commit()
        assert set_active(index, True) == 3
        assert not is_deactivated(secret) and not is_deactivated(plain)
    finally:
        db.session.rollback()
        db.session.query(KObject).filter(KObject.source_id == src.id).delete(synchronize_session=False)
        db.session.query(Source).filter(Source.id == src.id).delete(synchronize_session=False)
        db.session.query(Meta).filter(Meta.key == "deactivated_with").delete(synchronize_session=False)
        db.session.commit()


