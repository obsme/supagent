"""The documents say what the code does: SETTINGS.md is written from the settings themselves."""

from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(name: str) -> str:
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def test_the_list_of_the_settings_is_this_version_s():
    got = subprocess.run([sys.executable, os.path.join(HERE, "lab", "make_settings_doc.py"), "--check"], capture_output=True, text=True, cwd=HERE)
    assert got.returncode == 0, got.stdout + got.stderr


def test_the_guides_name_settings_and_commands_that_exist(app):
    from supagent import settings
    from supagent.cli import supagent as group

    keys = {s.key for s in settings.SPECS}
    kinds = {k.split(".")[0] for k in keys}
    for name in ("README.md", "INSTALL.txt", os.path.join("docs", "USER-GUIDE.md"), os.path.join("docs", "START-HERE.md")):
        text = _read(name)
        for key in re.findall(r"`([a-z]+\.[a-z_.]+)`", text):
            if key.split(".")[0] in kinds and not key.endswith((".py", ".md", ".txt", ".sh", ".json")):
                assert key in keys or any(k.startswith(key.rstrip("*")) for k in keys), f"{name}: {key}"
        for command in re.findall(r"superset supagent ([a-z][a-z-]*[a-z])", text):
            assert command in group.commands, f"{name}: superset supagent {command}"


def test_every_setting_has_a_name_on_the_page(app):
    from supagent import settings

    page = _read(os.path.join("supagent", "static", "supagent", "admin.js"))
    named = set(re.findall(r'"([a-z]+\.[a-z0-9_.]+)": "', page))
    assert {s.key for s in settings.SPECS} <= named, sorted({s.key for s in settings.SPECS} - named)
