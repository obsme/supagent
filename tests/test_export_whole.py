"""Documents made of odd pages: every kind of block HTML may hold comes out in the Word file and in the PDF, tables longer and wider than a
page, lists written wrong, images named, and an image whose size is not said."""
from __future__ import annotations

import io
import zipfile

import pytest

from supagent import export as E

ODD = """<ul><li>one<ul><li>one and a half</li></ul></li><ul><li>straight in the list</li></ul>loose words</ul>
<ol start="x"><li>first</li></ol><ol start="4"><li>fourth</li><li></li></ol><ul><ul><li>only inside</li></ul></ul>
<li>an item alone</li><div>in a div <img alt="the drawing" src="x.png"><img src="y.png"></div>
<h2>A title<br>on two lines</h2><p></p><p>text<br>next line\twith a tab</p><hr><script>never()</script><style>.x{}</style>
<table><tr><td>a <p>block</p><p>another</p></td><td>b</td></tr></table><table></table><blockquote><p>said</p><ul><li>in it</li></ul></blockquote>
<pre>code\n\tindented</pre><p><a href="javascript:x()">bad link</a> <a href="https://example.com/a">good link</a></p>"""


def _doc(*pages):
    return E.Document(title="Odd", sections=[E.Section(title="All", pages=[E.Page(title=f"Page {i}", **p) for i, p in enumerate(pages)])])


def _html_page():
    return {"markdown": ODD}


def test_the_blocks_of_an_odd_page():
    blocks = E.parse_html(ODD)
    text = repr(blocks)
    for part in ("one and a half", "straight in the list", "loose words", "an item alone", "[the drawing]", "only inside", "said", "fourth"):
        assert part in text, part
    assert "never()" not in text and "y.png" not in text and ".x{}" not in text and E.parse_html("") == []


@pytest.mark.parametrize("make", ["to_docx", "to_pdf"])
def test_odd_and_long_pages_are_exported(make):
    rows = "".join(f"<tr><td>row {i}</td><td>{'words ' * (60 if i % 40 == 0 else 3)}</td></tr>" for i in range(160))
    wide = "<table><tr>" + "".join(f"<th>column{i}</th>" for i in range(14)) + "</tr><tr>" + "<td>averyveryverylongvaluewithoutaspace</td>" * 14 + "</tr></table>"
    key = "markdown"
    doc = _doc(_html_page(), {key: f"<h1>Long</h1><table><tr><th>A</th><th>B</th></tr>{rows}</table>"}, {key: wide}, {key: "".join(f"<h2>Part {i}</h2><p>{'text ' * 200}</p>" for i in range(60))})
    out = getattr(E, make)(doc)
    if make == "to_pdf":
        assert out[:5] == b"%PDF-" and out.rstrip().endswith(b"%%EOF") and len(out) > 20_000
    else:
        z = zipfile.ZipFile(io.BytesIO(out))
        x = z.read("word/document.xml").decode()
        assert z.testzip() is None and all(p in x for p in ("one and a half", "an item alone", "[the drawing]", "row 159", "column13", "Part 59")) and "javascript:" not in x


def test_an_image_as_a_page():
    from PIL import Image

    for size, info in (((400, 100), {}), ((100, 2400), {"dpi": (300, 300)}), ((3000, 200), {"dpi": (0, 0)})):
        b = io.BytesIO()
        Image.new("RGBA", size, (200, 0, 0, 120)).save(b, "PNG", **info)
        out = E.image_pdf(b.getvalue(), "A map", "read at 10:00")
        assert out[:5] == b"%PDF-" and b"%%EOF" in out[-20:]


def test_small_parts():
    assert E._share([], 10.0) == [] and abs(sum(E._share([1, 1000, 5], 300.0)) - 300) < 1 and E._safe_url("javascript:x") is False and E._safe_url("https://a.b") is True and not E._safe_url(None)
    assert E._wrun("") == "" and "<w:br/>" in E._wrun("a\nb") and "<w:tab/>" in E._wrun("a\tb")
