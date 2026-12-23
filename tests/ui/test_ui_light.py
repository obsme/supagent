"""(0.13.0) Browser tests of the light mode, against a running Superset with light.enabled on (see test_ui_pages.py for the
environment). They change nothing and ask nothing to the LLM."""
from __future__ import annotations

import os

import pytest
from test_ui_pages import URL, WAIT, _no_errors, _open, browser, page  # noqa: F401  (the fixtures)

pytestmark = pytest.mark.skipif(not (URL and os.environ.get("SUPAGENT_UI_PASSWORD")),
                                reason="SUPAGENT_UI_URL and SUPAGENT_UI_PASSWORD not set")


def _light(pg):
    _open(pg, "/supagent/")
    if not pg.locator("#open-reports").count():
        pytest.skip("the light mode is off")


def test_the_light_chat_welcomes_and_lists_the_reports(page):  # noqa: F811
    _light(page)
    page.click("#new-chat")
    page.wait_for_selector("text=Ask about production", timeout=WAIT)
    page.click("#open-reports")
    page.wait_for_selector("#reports-drawer:not([hidden]) #reports-list li", timeout=WAIT)
    page.keyboard.press("Escape")
    assert page.locator("#reports-drawer").is_hidden()
    _no_errors(page)


def test_the_light_settings_show_few_fields_first(page):  # noqa: F811
    _light(page)
    _open(page, "/supagent/admin/")
    page.wait_for_selector("#sec-chat .field", timeout=WAIT)
    shown = page.evaluate("[...document.querySelectorAll('.field')].filter(f => f.checkVisibility()).length")
    assert 10 <= shown <= 30, shown
    assert "dashboards" in page.locator("#boards-state").inner_text()
    _no_errors(page)


def test_the_light_dictionary_hides_the_full_agents_tabs(page):  # noqa: F811
    _light(page)
    _open(page, "/supagent/dictionary/")
    page.wait_for_selector("#sub-docs:not([hidden]) #doc-url-label", timeout=WAIT)
    assert not page.locator('[data-tab="review"]').is_visible() and not page.locator('[data-sub="map"]').is_visible()
    assert page.locator('[data-sub="docs"]').is_visible() and not page.locator("#doc-pages-box").is_visible()
    _no_errors(page)


def test_the_map_is_drawn_searched_and_opens_one_thing(page):  # noqa: F811
    """(0.14.0) A click on a kind, a name found, its neighbours, and the documentation: nothing breaks, nothing is empty."""
    _light(page)
    _open(page, "/supagent/map")
    page.wait_for_selector(".atlas-box", timeout=WAIT)
    assert page.locator(".atlas-box").count() >= 2
    page.locator(".atlas-box.kind").first.click()
    page.wait_for_selector(".atlas-chip", timeout=WAIT)
    name = page.locator(".atlas-chip").first.inner_text().split("\n")[0].strip()
    page.fill("#atlas-q", name)
    page.wait_for_selector("#atlas-found li", timeout=WAIT)
    page.press("#atlas-q", "Enter")
    page.locator(".atlas-box.me", has_text=name).wait_for(timeout=WAIT)
    _no_errors(page)


def test_no_link_of_the_map_passes_behind_a_box(page):  # noqa: F811
    """(0.14.0) Teams - Jobs drawn behind Applications read as Teams - Applications: a line touches its two ends only."""
    _light(page)
    _open(page, "/supagent/map")
    page.wait_for_selector(".atlas-link", timeout=WAIT, state="attached")
    hidden = page.evaluate("""() => {
      const o = document.getElementById('atlas-stage').getBoundingClientRect(), bad = [];
      const boxes = [...document.querySelectorAll('.atlas-box')].map(b => [b.innerText.split('\\n')[0], b.getBoundingClientRect()]);
      document.querySelectorAll('.atlas-link').forEach(p => {
        for (let i = 0, n = p.getTotalLength(); i <= n; i += 4) {
          const q = p.getPointAtLength(i), x = q.x + o.left, y = q.y + o.top;
          boxes.forEach(([name, r]) => { if (x > r.left + 2 && x < r.right - 2 && y > r.top + 2 && y < r.bottom - 2) bad.push(p.dataset.a + '-' + p.dataset.b + ' behind ' + name); });
        }
      });
      return [...new Set(bad)];
    }""")
    assert hidden == []
