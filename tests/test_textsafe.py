"""A metadata database that is not UTF-8 (PostgreSQL LATIN1, MySQL latin1): what supagent writes
is folded to what it can store, instead of failing with "'latin-1' codec can't encode"."""

from __future__ import annotations



def test_download_names_survive_the_http_header():
    from supagent.textsafe import content_disposition

    h = content_disposition("attachment", "échecs – jobs “24”.xlsx")
    h.encode("latin-1")                                                # HTTP headers are Latin-1
    assert h.startswith("attachment; filename=\"echecs - jobs '24'.xlsx\"; ")
    assert "filename*=UTF-8''%C3%A9checs%20%E2%80%93%20jobs" in h


