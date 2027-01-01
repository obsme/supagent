"""(0.11.0) Browser tests of every page, tab and button of supagent, against a running Superset with supagent:

    SUPAGENT_UI_URL=https://superset.example.com SUPAGENT_UI_PASSWORD=... [SUPAGENT_UI_USER=admin] \
        python -m pytest tests/ui -q

Skipped without those settings or without Playwright (pip install playwright; playwright install chromium). They
open every page, every tab and sub-tab, every panel and every "i" explanation, check what each shows, and fail on any
error of the page's scripts. They change nothing, except with SUPAGENT_UI_WRITE=1: then a catalog entry is
made through the page and removed again (use a test instance). No question is asked to the
LLM unless SUPAGENT_UI_ASK=1 (one short question, its answer drawn)."""
from __future__ import annotations

import os
import re
import time

import pytest

URL = os.environ.get("SUPAGENT_UI_URL", "").rstrip("/")
USER = os.environ.get("SUPAGENT_UI_USER", "admin")
PASSWORD = os.environ.get("SUPAGENT_UI_PASSWORD", "")
WRITE = os.environ.get("SUPAGENT_UI_WRITE") == "1"
ASK = os.environ.get("SUPAGENT_UI_ASK") == "1"
WAIT = 60_000

pytestmark = pytest.mark.skipif(not (URL and PASSWORD), reason="SUPAGENT_UI_URL and SUPAGENT_UI_PASSWORD not set")


def _session():
    import requests

    s = requests.Session()
    s.headers["Referer"] = URL
    r = s.get(f"{URL}/login/", timeout=60)
    m = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', r.text) or re.search(
        r'id="csrf_token"[^>]*value="([^"]+)"', r.text)
    s.post(f"{URL}/login/", data={"username": USER, "password": PASSWORD, "csrf_token": m.group(1) if m else ""},
           allow_redirects=True, timeout=60)
    page = s.get(f"{URL}/supagent/", timeout=60)
    assert page.status_code == 200, f"sign-in as {USER}: HTTP {page.status_code}"
    return s


@pytest.fixture(scope="module")
def browser():
    pw = pytest.importorskip("playwright.sync_api")
    s = _session()
    with pw.sync_playwright() as p:
        b = p.chromium.launch()
        ctx = b.new_context(viewport={"width": 1500, "height": 1000})
        ctx.add_cookies([{"name": c.name, "value": c.value, "url": URL} for c in s.cookies])
        yield ctx
        b.close()


@pytest.fixture()
def page(browser):
    pg = browser.new_page()
    pg.errors = []                                          # the page's script errors: a test fails on any
    pg.on("pageerror", lambda e: pg.errors.append(str(e)))
    pg.on("console", lambda m: pg.errors.append(m.text) if m.type == "error" and "favicon" not in m.text
          and "Failed to load resource" not in m.text else None)
    yield pg
    pg.close()


def _open(pg, path: str) -> None:
    pg.goto(f"{URL}{path}", wait_until="domcontentloaded", timeout=WAIT)
    pg.wait_for_load_state("networkidle", timeout=WAIT)


def _no_errors(pg) -> None:
    assert not pg.errors, pg.errors[:5]


def _explanations(pg) -> int:
    """Every "i" button of the page shows its explanation (a card with the text of its hidden source) and Escape
    closes it."""
    n = 0
    for b in pg.locator("button.info[aria-controls]:visible").all():
        b.click()
        card = pg.locator(".pop-info").last
        card.wait_for(state="visible", timeout=10_000)
        assert card.inner_text().strip(), b.get_attribute("aria-controls")
        pg.keyboard.press("Escape")
        card.wait_for(state="detached", timeout=10_000)
        n += 1
    return n


# ------------------------------------------------------------------------------------------------ the chat
def test_the_chat_welcomes_and_lists_the_reports(page):
    _open(page, "/supagent/")
    for sel in ("#question", "#send", "#new-chat", "#toggle-convs", "#open-reports", "#messages"):
        assert page.locator(sel).count() == 1, sel
    page.click("#new-chat")
    page.wait_for_selector("text=Ask about production", timeout=WAIT)
    assert page.locator("#question").is_editable()
    page.fill("#conv-search", "zzz-nothing-matches")
    page.wait_for_timeout(800)
    page.fill("#conv-search", "")
    page.click("#open-reports")
    page.wait_for_selector("#reports-drawer:not([hidden]) #reports-list li", timeout=WAIT)
    page.keyboard.press("Escape")
    assert page.locator("#reports-drawer").is_hidden()
    _explanations(page)
    _no_errors(page)


@pytest.mark.skipif(not ASK, reason="SUPAGENT_UI_ASK not set: no question asked to the LLM")
def test_a_question_is_answered_on_the_page(page):
    _open(page, "/supagent/")
    page.click("#new-chat")
    before = page.locator(".msg.assistant").count()
    page.fill("#question", "Which databases can you query? One line.")
    page.click("#send")
    page.wait_for_function("document.querySelector('#send').classList.contains('stop')", timeout=WAIT)   # answering
    page.wait_for_function("!document.querySelector('#send').classList.contains('stop')", timeout=600_000)  # written
    answers = page.locator(".msg.assistant")
    assert answers.count() > before and len(answers.last.inner_text().strip()) > 10, answers.last.inner_text()
    assert page.locator(".msg.assistant.error").count() == 0
    _no_errors(page)


# ------------------------------------------------------------------------------------------------ teaching
def test_a_sentence_is_understood_before_it_is_kept(page):
    """The teaching page: its list, and a question typed there says where it goes; nothing is kept."""
    _open(page, "/supagent/teach")
    page.wait_for_selector("#teach-list", timeout=WAIT)
    page.fill("#teach-text", "how many errors yesterday?")
    page.locator("#teach-form").evaluate("f => f.requestSubmit()")
    page.wait_for_selector(".teach-understood", timeout=WAIT)
    _no_errors(page)


def test_several_lines_are_taught_at_once_and_what_is_not_understood_stays(page):
    """(0.19.0) A list pasted in the box: the lines that are not understood, and the ones after the 60th, are still in the box. The server is played: nothing is kept."""
    import json

    def read(route):
        t = json.loads(route.request.post_data)["text"]
        route.fulfill(json={"error": "no such field"} if "BAD" in t else {"keep": {"t": t}, "words": [t.split(" = ")[0]], "means": "x", "kind": "figure"})

    page.route("**/teach/read", read)
    page.route("**/teach", lambda route: route.fulfill(json={"ok": True}) if route.request.method == "POST" else route.continue_())
    _open(page, "/supagent/teach")
    page.wait_for_selector("#teach-list .teach-head", timeout=WAIT)
    page.fill("#teach-text", "\n".join([f"word {n} = documents in x" for n in range(59)] + ["wrong = BAD", "after = documents in x"]))
    page.locator("#teach-form").evaluate("f => f.requestSubmit()")
    page.get_by_role("button", name="Keep all (59)").click(timeout=WAIT)
    page.wait_for_function("document.querySelector('.teach-done') !== null", timeout=WAIT)
    assert page.input_value("#teach-text").split("\n") == ["after = documents in x", "wrong = BAD"] and "Still in the box: 2" in page.inner_text(".teach-done")


# ------------------------------------------------------------------------------------------------ the map
def test_the_map_is_drawn_searched_and_opens_one_thing(page):
    """(0.14.0) A click on a kind, a name found, its neighbours, and the documentation: nothing breaks, nothing is empty."""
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
    page.click("#atlas-tab-doc")
    page.wait_for_function("document.getElementById('atlas-doc').textContent.length > 200", timeout=WAIT)
    _no_errors(page)


def test_no_link_of_the_map_passes_behind_a_box(page):
    """(0.14.0) Teams - Jobs drawn behind Applications read as Teams - Applications: a line touches its two ends only."""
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


# ------------------------------------------------------------------------------------------------ the dictionary
@pytest.mark.parametrize("sub", ("catalog", "docs", "dashboards", "notes", "browse"))
def test_every_part_of_the_data_dictionary(page, sub):
    _open(page, f"/supagent/dictionary/#{sub}")
    page.wait_for_selector(f"#sub-{sub}:not([hidden])", timeout=WAIT)
    page.wait_for_timeout(1500)                              # its lists read
    _explanations(page)
    _no_errors(page)


def test_the_page_of_an_index_says_by_which_date_it_is_read_and_why(page):
    """(0.22.0) "Dated by @timestamp_date (said in the catalog)"."""
    _open(page, "/supagent/dictionary/#browse")
    page.wait_for_selector("#sub-browse:not([hidden])", timeout=WAIT)
    page.select_option("#f-kind", "index")
    page.wait_for_timeout(1500)
    for row in page.locator("#sub-browse tbody tr").all()[:12]:
        row.click()
        page.wait_for_timeout(700)
        said = page.locator("#d-body").inner_text()
        page.click("#d-close")
        if "Dated by" in said:
            assert re.search(r"Dated by\s+\S+ \((?:said in the catalog|the main date of its dataset|dashboards \(\d+ panels?\)|chosen from its dates)\)", said), said[:600]
            break
    else:
        pytest.skip("no index with a date was learned here")
    _no_errors(page)


def test_the_catalog_entry_panel_and_the_import_panel(page):
    _open(page, "/supagent/dictionary/#catalog")
    page.wait_for_selector("#sub-catalog:not([hidden])", timeout=WAIT)
    page.click("#cat-new")
    page.wait_for_selector("#entry-drawer:not([hidden])", timeout=WAIT)
    for sel in ("#e-title", "#e-class", "#e-content", "#e-save"):
        assert page.locator(sel).is_visible(), sel
    page.click("#entry-close")
    assert page.locator("#entry-drawer").is_hidden()
    page.click("#cat-import")
    page.wait_for_selector("#import-go", state="visible", timeout=WAIT)
    page.click("#import-close")
    _no_errors(page)


def test_the_search_tab_answers(page):
    _open(page, "/supagent/dictionary/#search")
    page.wait_for_selector("#tab-search:not([hidden])", timeout=WAIT)
    page.fill("#k-q", "error")
    page.locator("#k-form").evaluate("f => f.requestSubmit ? f.requestSubmit() : f.submit()")
    page.wait_for_function("document.querySelector('#k-results') && document.querySelector('#k-results').textContent.length > 0",
                           timeout=WAIT)
    _no_errors(page)


# ------------------------------------------------------------------------------------------------ the settings
def test_the_settings_page_every_section(page):
    _open(page, "/supagent/admin/")
    for sec in ("#sec-check", "#sec-chat", "#sec-llm", "#sec-grafana", "#sec-osd", "#sec-docs", "#sec-learn", "#sec-backup", "#sec-agent", "#sec-tools", "#sec-search"):
        assert page.locator(sec).count() == 1, sec
    page.wait_for_selector(".fields[data-group] .field, .fields[data-group] label, .fields[data-group] input",
                           timeout=WAIT)
    assert page.locator(".fields[data-group] input, .fields[data-group] select").count() > 20
    _explanations(page)
    _no_errors(page)


def test_the_restore_panel_opens_and_says_what_is_missing(page):
    _open(page, "/supagent/admin/")
    page.evaluate("document.getElementById('more-settings').open = true")      # (0.13.0) folded there
    page.click("#restore-open")
    page.wait_for_selector("#restore-panel:not([hidden])", timeout=WAIT)
    assert page.locator("#restore-name option").count() >= 1
    page.click("#restore-upload")                            # no file chosen: said, nothing sent
    page.wait_for_function("document.querySelector('#restore-result').textContent.indexOf('choose') >= 0", timeout=WAIT)
    page.click("#restore-open")
    assert page.locator("#restore-panel").is_hidden()
    _no_errors(page)


def test_the_backups_and_runs_lists(page):
    _open(page, "/supagent/admin/")
    page.evaluate("document.getElementById('more-settings').open = true")      # (0.13.0) folded there
    page.evaluate("document.getElementById('runs-box').open = true")
    page.wait_for_selector("#backups tbody tr", timeout=WAIT)
    page.wait_for_selector("#runs tbody tr, #runs tr", timeout=WAIT)
    assert page.locator("#backup-dir").text_content().strip()
    _no_errors(page)


# ------------------------------------------------------------------------------------------------ the usage page
def test_the_usage_page(page):
    _open(page, "/supagent/admin/usage")
    page.wait_for_function("document.querySelectorAll('#tiles .tile').length >= 6", timeout=WAIT)
    assert page.locator("#answer-tiles .tile").count() >= 4
    page.wait_for_selector("table#hosts thead th", timeout=WAIT)
    heads = " ".join(page.locator("table#hosts thead th").all_text_contents())
    assert "Superset's disk" in heads
    page.select_option("#preset", index=1)
    page.wait_for_timeout(1500)
    for b in page.locator("[data-measure]").all():
        b.click()
    _explanations(page)
    _no_errors(page)


# ------------------------------------------------------------------------------------------------ the chat panel
def test_the_chat_panel_on_superset_pages(page):
    _open(page, "/superset/welcome/")
    page.wait_for_function("!!window.supagentDock", timeout=WAIT)
    page.evaluate("window.supagentDock.show()")
    page.wait_for_selector("iframe[src*='/supagent/']", timeout=WAIT)
    _no_errors(page)


def test_the_robot_opens_the_chat(page):
    """(0.11.3) agent.launcher = robot (the default): a round button at the bottom right of Superset's pages opens the
    chat panel and hides while it is open; the top bar's Chat tab is hidden. With agent.launcher = tab: no robot, the
    tab is there."""
    _open(page, "/chart/list/")
    page.wait_for_function("!!window.supagentDock", timeout=WAIT)
    launcher = page.get_attribute("script[data-launcher]", "data-launcher")
    robot = page.locator("#supagent-launcher")
    tab = page.locator('li.ant-menu-item:has(a[href$="/supagent/"])')
    if launcher == "tab":
        assert robot.count() == 0 and tab.first.is_visible()
        return
    robot.wait_for(state="visible", timeout=WAIT)
    assert all(t.is_hidden() for t in tab.all())
    box, view = robot.bounding_box(), page.viewport_size
    assert box["x"] + box["width"] >= view["width"] - 40 and box["y"] + box["height"] >= view["height"] - 40
    robot.click()
    page.wait_for_selector("#supagent-dock:not([hidden]) iframe[src*='/supagent/']", timeout=WAIT)
    assert robot.is_hidden()
    page.click("#supagent-dock button[title='Close the chat']")
    robot.wait_for(state="visible", timeout=WAIT)
    _no_errors(page)


def test_the_opening_page_has_the_questions_that_were_set_and_no_other(page):
    """(0.20.0) "How is production?" and those of the settings: at most eight, each one a button."""
    _open(page, "/supagent/")
    page.click("#new-chat")                                  # (the page comes back to the conversation that was open)
    page.wait_for_selector(".welcome", timeout=WAIT)
    chips = [x.inner_text() for x in page.locator(".welcome .chip").all()]
    assert len(chips) <= 8 and not [x for x in chips if x.startswith("Analyse ") or x == "Errors last night?"], chips
    _no_errors(page)


def test_a_ready_question_is_written_with_its_dashboards(page):
    """(0.20.0) Settings: a question, the dashboards chosen from the list; what is saved is under it. Nothing is saved here."""
    _open(page, "/supagent/admin/")
    page.wait_for_selector("#question-pick #question-add", timeout=WAIT)
    n = page.locator("#question-pick .question-row").count()
    page.click("#question-add")
    row = page.locator("#question-pick .question-row").nth(n)
    row.locator("input").fill("How is the UI test?")
    title = row.locator("select option").nth(1).get_attribute("value")
    row.locator("select").select_option(title)
    row = page.locator("#question-pick .question-row").nth(n)
    assert row.locator("input").input_value() == "How is the UI test?" and title in row.locator(".board-chip").inner_text()
    assert page.evaluate("JSON.parse(document.getElementById('s-light-questions').value)['How is the UI test?'][0]") == title
    row.locator("text=Remove").last.click()
    assert page.locator("#question-pick .question-row").count() == n
    assert "How is the UI test?" not in page.input_value("#s-light-questions")
    _no_errors(page)


def test_bars_are_drawn_one_or_two_for_each_name(page):
    """(0.20.0) The chart that a question asks for."""
    _open(page, "/supagent/")
    drawn = page.evaluate("""() => {
      const V = window.supagentViz, host = document.createElement("div"); host.style.width = "600px"; document.body.appendChild(host);
      const res = {columns: ["ROBOT", "today", "yesterday"], rows: [["robot-3", 9, 3], ["robot-1", 1, null]], more: 2};
      const ok = V.drawBars(host, res, {cats: [{name: "ROBOT", index: 0}]}, [{name: "today", index: 1}, {name: "yesterday", index: 2}], "Failed runs");
      return [ok, host.querySelectorAll(".viz-bar").length, host.querySelectorAll(".viz-bar path").length, host.textContent];
    }""")
    assert drawn[0] and drawn[1] == 2 and drawn[2] == 3 and all(x in drawn[3] for x in ("Failed runs by ROBOT", "yesterday", "+ 2 more rows")), drawn
    _no_errors(page)


# ------------------------------------------------------------------------------------------------ writing
@pytest.mark.skipif(not WRITE, reason="SUPAGENT_UI_WRITE not set: nothing written")
def test_a_catalog_entry_made_and_deleted(page):
    title = f"UI test entry {int(time.time())}"
    _open(page, "/supagent/dictionary/#catalog")
    page.wait_for_selector("#sub-catalog:not([hidden])", timeout=WAIT)
    page.click("#cat-new")
    page.fill("#e-title", title)
    page.select_option("#e-class", "glossary")
    page.fill("#e-content", "UI test word: a word used by the UI test only.")   # (a glossary: term: meaning)
    page.click("#e-save")
    page.wait_for_function("/good|bad/.test((document.querySelector('#e-result') || {}).className || '')",
                           timeout=WAIT)
    assert page.locator("#e-result.good").count() == 1, page.locator("#e-result").text_content()
    page.click("#e-delete")                                  # deleted again, after its confirmation
    page.locator(".pop button", has_text=re.compile("^(Delete|Yes)$")).first.click()
    page.wait_for_selector("#entry-drawer", state="hidden", timeout=WAIT)
    _no_errors(page)


