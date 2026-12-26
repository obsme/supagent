"""The words of English and French that are one slip away from a word supagent/light/spelled.py reads: they are left as typed. Writes them in that file.

    python lab/make_near_words.py /usr/share/dict/american-english /usr/share/dict/french      (packages wamerican and wfrench; UTF-8)"""
import pathlib
import re
import sys
import textwrap

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from supagent.knowledge.words import norm  # noqa: E402
from supagent.light import spelled  # noqa: E402

p = pathlib.Path(spelled.__file__)
text = p.read_text(encoding="utf-8")
for name, path in zip(("ENGLISH", "FRENCH"), sys.argv[1:]):
    found = set()
    for line in open(path, encoding="utf-8"):
        w = norm(line.strip().split("'")[0])
        if 4 <= len(w) <= 14 and w.isalpha() and w.isascii() and w not in spelled.WORDS and w not in found and spelled.meant(w):
            found.add(w)
    said = "\n".join(textwrap.wrap(" ".join(sorted(found)), 158))
    text = re.sub(rf'(?s)(\n{name} = frozenset\(""").*?(""")', lambda m: m.group(1) + said + m.group(2), text)
    print(name, len(found), "words")
p.write_text(text, encoding="utf-8")
