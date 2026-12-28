/* supagent admin page: settings, LLM test, learning runs (the knowledge is edited in the Data dictionary) */
(function () {
  "use strict";
  var S = window.supagent, el = S.el;
  var $ = function (id) { return document.getElementById(id); };
  var specs = {};
  var LABELS = {
    "grafana.mcp_url": "MCP server address", "grafana.mcp_token": "MCP server token", "grafana.grafana_token": "Grafana service account token",
    "grafana.url": "Grafana address (for the links)", "grafana.roles": "Roles that may use it", "grafana.datasource": "Datasource UID (Prometheus or Mimir)",
    "grafana.cache_seconds": "Cache (s)", "grafana.timeout": "Timeout (s)", "grafana.max_dashboards": "Dashboards read at most",
    "grafana.read_new": "New dashboards read", "osd.url": "Address (with its base path)", "osd.auth": "Sign-in", "osd.user": "User",
    "osd.secret": "Password or token", "osd.header": "Header name (sign-in by header)", "osd.tenant": "Tenant", "osd.verify_tls": "Check TLS certificates",
    "osd.ca_bundle": "CA bundle (PEM file)", "osd.roles": "Roles that may use it", "osd.max_objects": "Saved objects read at most",
    "osd.timeout": "Timeout (s)", "osd.read_new": "New dashboards read", "llm.base_url": "API base URL", "llm.model": "Model", "llm.auth": "Authentication",
    "llm.token": "Access token", "llm.middleware.token_url": "Middleware token URL", "llm.middleware.consumer_key": "Consumer key",
    "llm.middleware.consumer_secret": "Consumer secret", "llm.middleware.cert_path": "Client certificate (PEM file)",
    "llm.middleware.key_path": "Client key (PEM file)", "llm.middleware.scope": "Scope", "llm.middleware.renew_before": "Renew the token before expiry (s)",
    "llm.ca_bundle": "CA bundle (PEM file)", "llm.verify_tls": "Check TLS certificates", "llm.timeout": "Timeout (s)", "llm.temperature": "Temperature",
    "llm.thinking": "Reasoning (thinking) mode", "llm.extra_headers": "Extra HTTP headers (JSON)", "agent.now": "Fixed “now”",
    "agent.disabled_tools": "Disabled tools", "usage.keep_days": "Keep the LLM calls (days)", "agent.launcher": "Open the chat with",
    "agent.executor": "Where answers run", "agent.celery_queue": "Celery queue", "learn.enabled": "Learn once a day", "learn.hour": "Daily at (hour)",
    "learn.days": "On these days", "learn.user": "Learn as user", "learn.profile_every_days": "Statistics refreshed every (days)",
    "learn.max_requests_per_minute": "Requests per minute (each database)", "learn.request_timeout": "Request timeout (s)",
    "learn.stop_after_errors": "Stop after failures in a row", "learn.stats_max_series": "Statistics up to (series)",
    "learn.series_sample": "Series sampled per metric", "learn.sample_docs": "Documents sampled per index",
    "learn.fields_per_request": "Field statistics per request", "learn.group_rollover": "Group dated / rolled-over indices", "learn.databases": "Databases",
    "learn.indices": "Only these indices", "learn.indices_exclude": "Never these indices", "learn.metrics": "Only these metrics",
    "learn.metrics_exclude": "Never these metrics", "learn.max_minutes": "Time limit (minutes)",
    "learn.max_objects": "Metrics or indices per database at most", "learn.profile_hours": "Statistics window (hours)",
    "learn.history_days": "Keep the learning's history (days)", "backup.keep_days": "Remove backups older than (days)",
    "backup.upload_max_mb": "Largest backup file brought (MB)", "mcp.user": "User of the MCP server mode", "mcp.token": "Token other agents must send",
    "tools.email_allowed_domains": "Allowed e-mail domains", "tools.keep_days": "Keep answer files (days)",
    "embed.model": "Embedding model", "embed.base_url": "Embedding API base",
    "embed.batch": "Texts per embedding request", "embed.per_run": "Pieces embedded per run", "embed.max_minutes": "Minutes per reading of the documents",
    "search.vector_store": "Vectors kept in", "qdrant.url": "Qdrant server", "qdrant.api_key": "Qdrant API key", "qdrant.collection": "Qdrant collection",
    "docs.allowed_domains": "Allowed domains for documents", "docs.max_kb": "Largest page or file (KB)", "chats.keep_days": "Keep chats (days, 0: always)",
    "agent.queue_keep_days": "Keep delivered queue messages (days, 0: always)", "light.superset": "Read Superset",
    "light.superset_new": "New Superset dashboards read", "light.grafana": "Read Grafana", "light.kibana": "Read Kibana",
    "light.status_boards": "Production dashboards", "light.questions": "More ready questions", "reports.enabled": "Daily reports", "light.metrics": "Single metrics and fields too",
    "light.ask_data": "Ask the data themselves", "light.prepare": "Read production when the chat opens", "light.read_seconds": "Time to read the panels (s)",
    "light.max_panels": "Panels per question", "light.threads": "Panels read at once", "light.max_llm_calls": "LLM calls per question",
    "light.llm_timeout": "Wait for the LLM (s)", "light.answer_tokens": "Length of an answer (tokens)",
    "light.context_tokens": "Data given to the LLM (tokens)", "light.meaning": "Search by meaning too", "map.kinds": "Boxes on the map",
    "map.show": "Always show as a kind (one per line)", "map.hide": "Never show as a kind (one per line)", "map.seconds": "Time to read the links (s)",
    "light.refresh_minutes": "Dashboards read again every (minutes)", "reports.max_per_user": "Reports per person",
    "reports.catch_up_hours": "A late report is still made within (hours)", "learn.step_minutes": "Time limit of one step (minutes)",
    "learn.one_table_each": "One table for names of the same documents", "docs.single_page": "Only the page added",
    "agent.databases": "Databases the agent may read", "agent.osagg_max_scan_rows": "Rows read for one figure at most (OpenSearch)",
    "llm.reasoning_effort": "Reasoning effort",
    "knowledge.apply_background": "Apply a change in the background", "backup.enabled": "Back up once a day", "backup.hour": "Daily at (hour)",
    "backup.days": "On these days", "backup.keep": "Backups kept", "backup.dir": "Directory on the server", "backup.vectors": "The vectors too",
    "search.spelling": "Read misspelled words", "search.store": "Search store in PostgreSQL", "search.store_uri": "Its database (empty: Superset's)",
    "search.store_schema": "Its schema", "search.bm25": "Rank words by BM25", "search.chats": "Chats in the search box", "roles.simple": "Three roles: Admin, Editor, Viewer", "roles.viewer_data": "What a viewer may read",
    "search.chat_days": "Chats searched (days)",
    "search.chat_box_similarity": "Closeness of a chat found by meaning", "embed.query_instruction": "Text put before a question",
    "docs.repo_files": "Files read from a repository", "docs.skip_titles": "Pages never read (titles)", "api.callers": "Programs that may call",
    "api.at_once": "Questions at once", "api.seconds": "Time for one question (s)",
    "docs.verify_tls": "Check TLS certificates", "docs.ca_bundle": "CA bundle (PEM file)"
  };

  var BY_LINE = ["light.status_boards"];
  function input(spec) {
    var id = "s-" + spec.key.replace(/\./g, "-");
    var v = spec.value;
    var node;
    if (spec.kind === "bool") {
      node = el("input", { type: "checkbox", id: id });
      node.checked = !!v;
    } else if (spec.kind === "choice") {
      node = el("select", { id: id }, spec.choices.map(function (c) { return el("option", { value: c, text: c }); }));
      node.value = v;
    } else if (spec.secret) {
      node = el("input", { type: "password", id: id, autocomplete: "new-password",
                           placeholder: v ? "set — leave empty to keep it" : "not set" });
    } else if (BY_LINE.indexOf(spec.key) >= 0) {            // (0.13.0) titles: one per line, they may hold commas
      node = el("textarea", { id: id, rows: "3", spellcheck: "false" });
      node.value = (v || []).join("\n");
    } else if (spec.kind === "json" || spec.key === "agent.extra_instructions") {
      node = el("textarea", { id: id, rows: "3", spellcheck: "false" });
      node.value = spec.kind === "json" ? JSON.stringify(v || {}, null, 0) : (v || "");
    } else if (spec.kind === "int" || spec.kind === "float") {
      node = el("input", { type: "number", id: id, step: spec.kind === "float" ? "0.05" : "1" });
      node.value = v;
    } else {
      node = el("input", { type: "text", id: id });
      node.value = spec.kind === "list" ? (v || []).join(", ") : (v === null || v === undefined ? "" : v);
    }
    node.dataset.key = spec.key;
    return node;
  }

  /* a setting: its name, an "i" with what it does (shown on demand), its box */
  function fieldRow(spec) {
    var inp = input(spec);
    var name = (LABELS[spec.key] || spec.key);
    var label = el("label", { for: inp.id }, [document.createTextNode(name), el("span", { class: "key", text: spec.key })]);
    var head = el("span", { class: "field-head" }, [label, spec.help ? S.info(spec.help, name) : null]);
    if (spec.kind === "bool") {
      return el("div", { class: "field check", "data-key": spec.key }, [inp, head]);
    }
    return el("div", { class: "field", "data-key": spec.key }, [head, inp]);
  }

  /* only: the groups of the card just saved (0.11.0): the other cards keep what is typed in them and not saved yet */
  function renderSettings(list, only) {
    specs = {};
    list.forEach(function (s) { specs[s.key] = s; });
    document.querySelectorAll(".fields[data-group]").forEach(function (box) {
      var groups = box.dataset.group.split(" ");
      if (only && !groups.some(function (g) { return only.indexOf(g) >= 0; })) return;
      box.innerHTML = "";
      var mine = list.filter(function (s) { return groups.indexOf(s.key.split(".")[0]) >= 0; });
      // (0.13.0) the basics, then the others folded (in the page all the same: values() reads them)
      mine.filter(function (s) { return s.basic; }).forEach(function (s) { box.appendChild(fieldRow(s)); });
      fold(box, "Advanced", mine.filter(function (s) { return !s.basic; }));
    });
    addBoard();
    authVisibility();
  }

  var opened = {};                                     // the folds opened, kept when a card is drawn again
  function fold(box, title, list) {
    if (!list.length) return;
    var changed = list.filter(function (s) { return !s.secret && JSON.stringify(s.value) !== JSON.stringify(s.default); }).length;
    var key = box.dataset.group + title;
    var d = el("details", { class: "advanced", open: opened[key] ? "open" : null, ontoggle: function () { opened[key] = d.open; } }, [
      el("summary", { text: title + " (" + list.length + (changed ? ", " + changed + " changed" : "") + ")" }),
      el("div", { class: "fields" }, list.map(fieldRow))]);
    box.appendChild(d);
  }

  /* (0.13.0) what was read of each system, and the titles to choose the production dashboards from */
  var boards = { titles: [], systems: [] };
  function renderBoards(b) {
    boards = b || boards;
    var box = $("boards-state");
    box.innerHTML = "";
    (boards.systems || []).forEach(function (x) {
      var used = x.on && x.configured, had = x.dashboards ? S.num(x.dashboards) + " dashboards, " + S.num(x.panels || 0) + " panels" : "";
      var said = !x.on ? "off" : !x.configured ? "no address yet (its card below)" : x.error ? "not read: " + x.error + (had ? " (kept from before: " + had + ")" : "") :
        x.at ? (had || "no dashboard") + ", read " + S.when(new Date(x.at * 1000).toISOString()) : "not read yet";
      // what is missing is said, with why: a dashboard nobody finds in the chat is one that was not read
      var missing = !used || x.error ? [] : [
        x.left ? S.num(x.left) + " of " + S.num(x.listed) + " still to read: goes on by itself" : "",
        x.failed ? S.num(x.failed) + " could not be read (" + x.why + ")" : "",
        x.over ? S.num(x.over) + " past the most read" : "",
        x.broken ? S.num(x.broken) + (x.broken > 1 ? " panels" : " panel") + " not understood" : ""].filter(Boolean);
      box.appendChild(el("div", { class: "board-state" + (used && x.error ? " bad" : used && x.at ? " ok" : "") }, [
        el("strong", { text: x.name }), document.createTextNode(" " + said + (used && x.reading ? " · being read now" : "")),
        missing.length ? el("div", { class: "board-missing", text: missing.join(" · ") }) : null].filter(Boolean)));
    });
    addBoard();
    addQuestions();
  }
  /* (0.19.0) the titles chosen, each with its ×, and one box to add another; the text box under them (one title per line) is what is saved */
  function addBoard() {
    var area = $("s-light-status_boards");
    if (!area) return;
    var old = $("board-pick"), box = el("div", { id: "board-pick", class: "board-pick" });
    function have() { return area.value.split("\n").map(function (x) { return x.trim(); }).filter(Boolean); }
    function put(list) { area.value = list.join("\n"); draw(); }
    function draw() {
      var mine = have(), left = (boards.titles || []).filter(function (t) { return mine.indexOf(t) < 0; });
      box.replaceChildren.apply(box, mine.map(function (t) {
        var gone = (boards.titles || []).length && boards.titles.indexOf(t) < 0;
        return el("span", { class: "board-chip" + (gone ? " bad" : ""), title: gone ? "No dashboard has this title any more" : t }, [t,
          el("button", { type: "button", text: "\u00D7", "aria-label": "Remove " + t, onclick: function () { put(have().filter(function (x) { return x !== t; })); } })]);
      }));
      if (!left.length) return;
      var sel = el("select", { id: "board-add", "aria-label": "Add a production dashboard" }, [el("option", { value: "", text: mine.length ? "Add another\u2026" : "Choose a dashboard\u2026" })].concat(left.map(function (t) { return el("option", { value: t, text: t }); })));
      sel.addEventListener("change", function () { if (sel.value) put(have().concat([sel.value])); });
      box.appendChild(sel);
    }
    if (old) old.remove();
    area.hidden = !!(boards.titles || []).length;
    area.parentNode.appendChild(box);
    draw();
  }
  /* (0.20.0) the ready questions of the chat's opening page: each its text, its dashboards (each with its ×) and one box to add another; the text box under them is what is saved */
  function addQuestions() {
    var area = $("s-light-questions");
    if (!area) return;
    var old = $("question-pick"), box = el("div", { id: "question-pick", class: "question-pick" }), list = [];
    try { var had = JSON.parse(area.value || "{}"); list = Object.keys(had).map(function (q) { return { q: q, boards: [].concat(had[q]) }; }); } catch (e) { return; }
    function keep() {
      var out = {};
      list.forEach(function (x) { if (x.q.trim() && x.boards.length) out[x.q.trim()] = x.boards; });
      area.value = JSON.stringify(out);
    }
    function draw() {
      box.replaceChildren.apply(box, list.map(function (x, i) {
        var left = (boards.titles || []).filter(function (t) { return x.boards.indexOf(t) < 0; });
        var ask = el("input", { type: "text", value: x.q, placeholder: "How is the night batch?", "aria-label": "Ready question " + (i + 1) });
        ask.addEventListener("input", function () { x.q = ask.value; keep(); });
        var sel = el("select", { "aria-label": "Add a dashboard to question " + (i + 1) }, [el("option", { value: "", text: x.boards.length ? "Add another\u2026" : "Choose a dashboard\u2026" })].concat(left.map(function (t) { return el("option", { value: t, text: t }); })));
        sel.addEventListener("change", function () { if (sel.value) { x.boards.push(sel.value); keep(); draw(); } });
        return el("div", { class: "question-row" }, [ask].concat(x.boards.map(function (t) {
          return el("span", { class: "board-chip" }, [t, el("button", { type: "button", text: "\u00D7", "aria-label": "Remove " + t, onclick: function () { x.boards = x.boards.filter(function (y) { return y !== t; }); keep(); draw(); } })]);
        }), left.length ? [sel] : [], [el("button", { type: "button", class: "linkish", text: "Remove", "aria-label": "Remove question " + (i + 1), onclick: function () { list.splice(i, 1); keep(); draw(); } })]));
      }).concat([el("button", { type: "button", class: "btn small", id: "question-add", text: "Add a question", onclick: function () { list.push({ q: "", boards: [] }); draw(); box.querySelectorAll("input")[list.length - 1].focus(); } })]));
    }
    if (old) old.remove();
    area.hidden = !!(boards.titles || []).length;
    if (!area.hidden) return;
    area.parentNode.appendChild(box);
    draw();
  }
  $("boards-refresh").addEventListener("click", function () {
    var btn = this, res = $("boards-result");
    btn.disabled = true; res.textContent = "reading the dashboards…"; res.className = "result";
    S.admin("POST", "boards", {}).then(function (r) {
      btn.disabled = false;
      var bad = ((r.boards || {}).systems || []).filter(function (x) { return x.on && x.configured && x.error; });
      res.textContent = r.error || (bad.length ? bad.map(function (x) { return x.name; }).join(", ") + " could not be read" : "read");
      res.className = "result " + (r.error || bad.length ? "bad" : "good");
      if (r.boards) renderBoards(r.boards);
    });
  });

  function authVisibility() {
    var mode = ($("s-llm-auth") || {}).value;
    document.querySelectorAll('.field[data-key^="llm.middleware."]').forEach(function (f) { f.hidden = mode !== "middleware"; });
    var tok = document.querySelector('.field[data-key="llm.token"]');
    if (tok) tok.hidden = mode !== "token";
  }

  function values(groups) {
    var out = {};
    Object.keys(specs).forEach(function (k) {
      if (groups.indexOf(k.split(".")[0]) < 0) return;
      var node = document.querySelector('[data-key="' + k + '"]:not(.field)');
      if (!node) return;
      var spec = specs[k];
      var v;
      if (spec.kind === "bool") v = node.checked;
      else if (spec.kind === "list") v = node.value.split(BY_LINE.indexOf(k) >= 0 ? "\n" : ",").map(function (x) { return x.trim(); }).filter(Boolean);
      else if (spec.kind === "json") { try { v = JSON.parse(node.value || "{}"); } catch (e) { v = node.value; } }
      else v = node.value;
      if (spec.secret && !v) return;
      if (!spec.secret && (spec.value === null || spec.value === undefined) && v === "") return;   // empty left empty
      if (!spec.secret && JSON.stringify(v) === JSON.stringify(spec.kind === "int" || spec.kind === "float" ? String(spec.value) : spec.value)) return;
      out[k] = v;
    });
    return out;
  }

  function loadSettings() { return S.admin("GET", "settings").then(function (d) { renderSettings(d.settings || []); renderBoards(d.boards);
    if (specs["llm.base_url"] && !specs["llm.base_url"].value) $("sources-settings").open = true;      // (0.19.0) the first thing to set
  }); }

  var STEP_WORDS = { not_due: "not due", history: "history done", history_pending: "history left", "embed.embedded": "embedded", "embed.left": "left to embed",
    curated: "descriptions the team wrote", "documents.documents_read": "documents read", to_confirm_examples: "to look at first" };
  var STEP_SKIP = ["step", "at", "database", "seconds", "phase", "fallbacks", "changes", "interrupted", "last_error",
    "complete", "error", "stopped", "of"];
  function stepText(x) {
    var bits = [];
    Object.keys(x).forEach(function (k) {
      var v = x[k];
      if (STEP_SKIP.indexOf(k) >= 0 || v === null || v === undefined || typeof v === "object" || v === 0) return;
      var word = STEP_WORDS[k] || k.replace(/^(sync|embed|documents)\./, "").replace(/_/g, " ");
      if (/search index/.test(x.step) && /^(added|changed|removed|unchanged)$/.test(word)) word = "search pieces " + word;
      bits.push(typeof v === "number" ? S.num(v) + " " + word : word + ": " + v);
    });
    Object.keys(x.fallbacks || {}).forEach(function (k) {
      var f = x.fallbacks[k];
      bits.push(k + ": " + S.num(f.batches) + " batches read one metric at a time (" + f.first_error + ")");
    });
    if (x.changes && Object.keys(x.changes).length) bits.push("changes: " + Object.keys(x.changes).map(function (k) {
      return S.num(x.changes[k]) + " " + k; }).join(", "));
    ["error", "stopped", "last_error", "interrupted"].forEach(function (k) { if (x[k]) bits.push(k.replace("_", " ") + ": " + x[k]); });
    return bits.join(", ");
  }
  var openSteps = {};                                  // runs whose steps are shown (kept across refreshes)
  function stepsBox(r) {
    var steps = (r.stats || {}).steps || [];
    if (!steps.length) return null;
    var box = el("details", { class: "steps", open: openSteps[r.id] ? "open" : null,
      ontoggle: function () { openSteps[r.id] = box.open; } }, [el("summary", { text: "steps (" + steps.length + ")" })]);
    var list = el("ol", {});
    steps.forEach(function (x) {
      var when = x.at ? new Date(x.at + "Z").toLocaleTimeString() : "";
      var took = x.seconds !== undefined ? S.num(Math.round(x.seconds)) + " s" : "running" + (x.phase ? " (" + x.phase + ")" : "");
      list.appendChild(el("li", { text: [when, x.step + (x.database ? ": " + x.database : ""), took, stepText(x)]
        .filter(Boolean).join(" · ") }));
    });
    box.appendChild(list);
    return box;
  }

  var runsPage = { page: 0, size: 15, total: 0 };
  function runs() {
    return S.admin("GET", "runs?page=" + runsPage.page + "&size=" + runsPage.size).then(function (d) {
      runsPage.total = d.total || 0;
      S.pager($("runs-pager"), runsPage, runs);
      var tb = $("runs").querySelector("tbody");
      tb.innerHTML = "";
      var running = false;
      (d.runs || []).forEach(function (r) {
        var st = r.stats || {};
        var secs = st.seconds !== undefined ? Math.round(st.seconds) + " s" : "";
        var parts = [];
        Object.keys(st.databases || {}).forEach(function (name) {
          var x = st.databases[name];
          var bits = [];
          ["metrics", "labels", "indices", "fields"].forEach(function (k) { if (x[k]) bits.push(S.num(x[k]) + " " + k); });
          if (x.due) bits.push(S.num(x.profiled || 0) + " of " + S.num(x.due) + " due today profiled");
          if (x.complete === false) bits.push("stopped at its share of the time (learn.max_minutes): the next run continues");
          if (x.history_pending) bits.push(S.num(x.history_pending) + " history lookups left for the next runs");
          if (x.skipped_unchanged) bits.push(S.num(x.skipped_unchanged) + " unchanged today");
          if (x.error) bits.push("error: " + x.error);
          if (x.llm && (x.llm.written || x.llm.left)) bits.push(S.num(x.llm.written || 0) + " AI descriptions" + (x.llm.left ? " (" + S.num(x.llm.left) + " left)" : ""));
          parts.push(name + ": " + (bits.join(", ") || "nothing"));
        });
        if (st.now && (r.status === "running" || r.status === "stopping")) {       // the run in progress
          var next = (st.plan || []).filter(function (n) { return n !== st.now && !(st.databases || {})[n]; });
          var cur = (st.steps || []).filter(function (x) { return x.seconds === undefined; })[0];
          var doing = cur ? " (" + (cur.phase || cur.step) + (stepText(cur) ? ": " + stepText(cur) : "") + ")" : "";
          parts.unshift("now: " + st.now + doing + (next.length ? "; next: " + next.join(", ") : ""));
        }
        if (r.progress) parts.push("so far: " + S.num(r.progress.new_objects) + " new objects");
        if (st.during) parts.push("AI descriptions while reading: " + S.num(st.during.written) + " written by the LLM in " +
          S.num(st.during.requests) + " calls (" + S.num(st.during.tokens) + " tokens), " + S.num(st.during.copied) +
          " copied from the same name");
        Object.keys(st.skipped || {}).forEach(function (name) {
          if (/^not in /.test(st.skipped[name])) return;      // (0.13.0) left out by an admin's own list
          parts.push(name + ": not learned: " + st.skipped[name]); });
        if (r.kind === "backup" && st.name) parts.push("file " + st.name + (st.bytes ? " (" + (S.bytes ? S.bytes(st.bytes) : S.num(st.bytes)) + ")" : "") +
          ((st.removed || []).length ? " · " + st.removed.length + " older removed" : ""));
        if (r.kind === "restore" && st.name) parts.push("of " + st.name + (st.saved_first ? " · the present state saved first in " + st.saved_first : "") +
          (st.error ? " · " + st.error : ""));
        if (st.llm_use) parts.push("LLM: " + S.num(st.llm_use.calls) + " calls, " + S.num((st.llm_use.prompt_tokens || 0) + (st.llm_use.completion_tokens || 0)) +
          " tokens, " + S.num(Math.round(st.llm_use.seconds || 0)) + " s" + (st.llm_use.failed ? ", " + S.num(st.llm_use.failed) + " failed" : ""));
        if (st.llm) parts.push("AI descriptions: " + (st.llm.written || 0) + (st.llm.left ? ", " + st.llm.left +
          " left (the next run goes on)" : "") + (st.llm.error ? " (" + st.llm.error + ")" : ""));
        if (r.error && !/^stop asked at /.test(r.error)) parts.push(r.error);
        if (r.status === "running" || r.status === "stopping") running = true;
        tb.appendChild(el("tr", {}, [el("td", { text: "#" + r.id }), el("td", { text: (r.kind && r.kind !== "learn" ? r.kind + " · " : "") + r.reason }), el("td", { text: S.when(r.started_at) }),
          el("td", { text: secs }), el("td", { html: '<span class="badge ' + (r.status === "done" ? "ok" : r.status === "error" ? "bad" : "") + '">' + S.esc(r.status === "stopping" ? "stopping…" : r.status) + "</span>" }),
          el("td", { class: "num", text: S.num(r.changes) }), el("td", {}, [el("span", { text: parts.join(" · ") }), stepsBox(r)])]));
      });
      if (!(d.runs || []).length) tb.appendChild(el("tr", {}, [el("td", { colspan: "7", class: "muted", text: "No learning run yet." })]));
      running = running || !!d.running;                    // on another page too
      if ($("runs-last") && runsPage.page === 0 && (d.runs || []).length) {      // (0.18.0) the last run in a line; the others when they are asked for, or when it went wrong
        var one = d.runs[0], took = (one.stats || {}).seconds;
        $("runs-last").textContent = "Last run: " + one.status + ", " + S.when(one.started_at) + (took !== undefined ? ", " + Math.round(took) + " s" : "") + ". All the runs, with their steps";
        if (running || one.status === "error" || one.status === "partial") $("runs-box").open = true;
      }
      $("learn-stop").hidden = !running;                   // Stop while a run is running
      clearTimeout(runsTimer);                             // (0.11.0) one reading every 5 s, however many clicks asked
      runsTimer = running ? setTimeout(runs, 5000) : null;
    });
  }
  var runsTimer = null;

  document.addEventListener("change", function (ev) { if (ev.target && ev.target.id === "s-llm-auth") authVisibility(); });
  document.querySelectorAll("[data-save]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var groups = btn.dataset.save.split(" ");
      var payload = values(groups);
      var res = btn.parentNode.querySelector(".result") || btn.parentNode.appendChild(el("span", { class: "result" }));
      if (!Object.keys(payload).length) { res.textContent = "nothing changed"; res.className = "result"; return; }
      btn.disabled = true;
      S.admin("POST", "settings", { settings: payload }).then(function (r) {
        btn.disabled = false;
        // (0.11.0) refused or not answered (signed out, the CSRF token, the server, the network): nothing was saved
        if (r.error && !r.errors) { res.textContent = "not saved: " + r.error; res.className = "result bad"; return; }
        var errs = Object.keys(r.errors || {}).map(function (k) { return k + ": " + r.errors[k]; });
        res.textContent = errs.length ? errs.join("; ") : "saved " + (r.saved || []).length + " setting(s)";
        res.className = "result " + (errs.length ? "bad" : "good");
        if (r.settings) renderSettings(r.settings, groups);   // (0.11.0) this card only
      });
    });
  });
  /* (0.10.11) Grafana's MCP server and OpenSearch Dashboards, tested with the settings saved */
  document.querySelectorAll("[data-test-source]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var source = btn.dataset.testSource, res = $(source + "-result");
      res.textContent = "testing…";
      res.className = "result";
      S.admin("POST", "test-source/" + source, {}).then(function (r) {
        res.textContent = (r.ok ? "OK: " : "") + (r.said || r.error || "failed");
        res.className = "result " + (r.ok ? "good" : "bad");
      });
    });
  });
  /* (0.14.0) everything an answer needs, really tried: a line each, with what to do */
  var STATE = { ok: "\u2713 works", warn: "! look", bad: "\u2715 to correct", off: "off" };
  $("check-all").addEventListener("click", function () {
    var btn = this, res = $("check-result"), box = $("checks");
    btn.disabled = true; res.className = "result"; res.textContent = "asking every source, 25 seconds at most\u2026";
    S.admin("POST", "check", {}).then(function (r) {
      btn.disabled = false;
      res.textContent = r.error || r.summary; res.className = "result " + (r.error || !r.ready ? "bad" : "good");
      box.hidden = !r.lines;
      box.replaceChildren.apply(box, (r.lines || []).map(function (x) {
        return el("li", { class: "check is-" + x.state }, [el("span", { class: "check-state", text: STATE[x.state] }), el("strong", { text: x.name }),
          el("span", { class: "check-said" }, [x.said, x["do"] ? el("em", { text: x["do"] }) : ""])]);
      }));
    });
  });

  $("test-llm").addEventListener("click", function () {
    var res = $("llm-result");
    res.textContent = "asking the LLM…";
    res.className = "result";
    S.admin("POST", "test-llm", {}).then(function (r) {
      if (r.ok) {
        res.textContent = "OK: model " + r.model + (r.token ? ", middleware token " + r.token : "") + ", answer “" + r.answer + "” in " + r.seconds + " s";
        res.className = "result good";
        var said = (r.profile && r.profile.said) || [];       // (0.10.7) what supagent adapts to this LLM
        if (said.length) {
          res.appendChild(el("div", { class: "muted", text: "Adapted to this LLM:" }));
          res.appendChild(el("ul", { class: "llm-profile" }, said.map(function (t) { return el("li", { text: t }); })));
        }
      } else {
        res.textContent = r.error || "failed";
        res.className = "result bad";
      }
    });
  });
  $("learn-now").addEventListener("click", function () {
    var res = $("learn-result");
    S.admin("POST", "learn", {}).then(function (r) {
      res.textContent = r.error || "started (" + r.started + ")";
      res.className = "result " + (r.error ? "bad" : "good");
      setTimeout(runs, 1500);
    });
  });
  $("learn-stop").addEventListener("click", function () {
    var res = $("learn-result"), btn = $("learn-stop");
    btn.disabled = true;
    S.admin("POST", "learn/stop", {}).then(function (r) {
      btn.disabled = false;
      res.textContent = r.error || "run #" + r.stopped + " stopped: it keeps what it learned; Learn now starts a new one";
      res.className = "result " + (r.error ? "bad" : "good");
      setTimeout(runs, 1000);
    });
  });
  // ---------------------------------------------------------------- the backups of the knowledge
  var PART_WORDS = { catalog: "what the team wrote", documents: "documents", notes: "notes", reports: "daily reports",
    dictionary: "descriptions of the data", settings: "settings", vectors: "vectors" };
  var listed = [];        /* (0.11.0) the backups listed: the Restore panel's choices */
  function backups() {
    return S.admin("GET", "backups").then(function (d) {
      var tb = $("backups").querySelector("tbody");
      tb.innerHTML = "";
      listed = (d.backups || []).filter(function (b) { return !b.error; });
      fillRestore();
      $("backup-dir").textContent = d.error ? "The directory " + d.directory + " cannot be read: " + d.error :
        "Written on this server in " + d.directory;
      (d.backups || []).forEach(function (b) {
        var parts = Object.keys(b.parts || {});
        var holds = parts.map(function (p) { return (PART_WORDS[p] || p) + " " + S.num(b.parts[p]); }).join(" · ");
        var acts = el("td", { class: "row-actions" });
        var panel = el("tr", { class: "backup-restore", hidden: "hidden" });
        if (!b.error) {
          acts.appendChild(el("a", { class: "linkish", href: document.body.dataset.adminApi + "backups/" + encodeURIComponent(b.name),
                                     download: b.name, text: "Download" }));
          acts.appendChild(el("button", { type: "button", class: "linkish", text: "Restore…", "aria-expanded": "false", onclick: function (ev) {
            panel.hidden = !panel.hidden;
            ev.currentTarget.setAttribute("aria-expanded", String(!panel.hidden));
          } }));
          var boxes = parts.map(function (p) {
            var cb = el("input", { type: "checkbox", value: p });
            return el("label", { class: "backup-part" }, [cb, document.createTextNode(" " + (PART_WORDS[p] || p) + " (" + S.num(b.parts[p]) + ")")]);
          });
          var res = el("span", { class: "result", role: "status" });
          var go = el("button", { type: "button", class: "btn small primary", text: "Restore the parts chosen", onclick: function () {
            var chosen = boxes.map(function (l) { return l.firstChild; }).filter(function (c) { return c.checked; }).map(function (c) { return c.value; });
            if (!chosen.length) { res.textContent = "choose the parts to put back"; res.className = "result bad"; return; }
            S.confirm(go, "Put back " + chosen.map(function (p) { return PART_WORDS[p] || p; }).join(", ") + " as of " + S.when(b.created_at) + "?",
              { yes: "Restore", no: "Cancel", detail: "The present " + (chosen.length > 1 ? "parts are" : "part is") +
                " replaced by the backup's. The present state is saved first in a backup of its own: a restore can be undone." }).then(function (ok) {
              if (!ok) return;
              go.disabled = true;
              S.admin("POST", "backups/" + encodeURIComponent(b.name) + "/restore", { parts: chosen }).then(function (r) {
                go.disabled = false;
                res.textContent = r.error || "restore started: it is listed with the runs (Daily learning)";
                res.className = "result " + (r.error ? "bad" : "good");
                setTimeout(function () { runs(); backups(); }, 2500);
              });
            });
          } });
          panel.appendChild(el("td", { colspan: "6" }, [el("div", { class: "backup-parts" }, boxes), el("div", { class: "actions" }, [go, res])]));
        }
        tb.appendChild(el("tr", {}, [el("td", { text: b.name }), el("td", { text: S.when(b.created_at) }),
          el("td", { class: "num", text: S.bytes ? S.bytes(b.bytes) : S.num(b.bytes) }),
          el("td", { class: "muted", text: (b.reason || "") + (b.by ? " · " + b.by : "") }),
          el("td", { class: "muted", text: b.error || holds }), acts]));
        tb.appendChild(panel);
      });
      if (!(d.backups || []).length) tb.appendChild(el("tr", {}, [el("td", { colspan: "6", class: "muted",
        text: "No backup on this server yet: the daily one is made at the hour above (by the workers' beat), or Back up now." })]));
    });
  }
  /* (0.11.0) Restore…: a backup of this server, or a file brought from elsewhere, then the parts to put back */
  function fillRestore(chosen) {
    var sel = $("restore-name");
    if (!sel) return;
    var keep = chosen || sel.value;
    sel.innerHTML = "";
    listed.forEach(function (b) {
      sel.appendChild(el("option", { value: b.name, text: S.when(b.created_at) + " · " + b.name + (b.reason ? " (" + b.reason + ")" : "") }));
    });
    if (!listed.length) sel.appendChild(el("option", { value: "", text: "no backup on this server yet" }));
    if (keep && listed.some(function (b) { return b.name === keep; })) sel.value = keep;
    restoreParts();
  }
  function restoreParts() {
    var box = $("restore-parts"), b = listed.filter(function (x) { return x.name === $("restore-name").value; })[0];
    box.innerHTML = "";
    if (!b) return;
    Object.keys(b.parts || {}).forEach(function (p) {
      box.appendChild(el("label", { class: "backup-part" }, [el("input", { type: "checkbox", value: p }),
        document.createTextNode(" " + (PART_WORDS[p] || p) + " (" + S.num(b.parts[p]) + ")")]));
    });
  }
  $("restore-open").addEventListener("click", function () {
    var panel = $("restore-panel");
    panel.hidden = !panel.hidden;
    this.setAttribute("aria-expanded", String(!panel.hidden));
    if (!panel.hidden) fillRestore();
  });
  $("restore-name").addEventListener("change", restoreParts);
  $("restore-upload").addEventListener("click", function () {
    var input = $("restore-file"), res = $("restore-result"), btn = this;
    if (!input.files || !input.files.length) { res.textContent = "choose a backup file first"; res.className = "result bad"; return; }
    var form = new FormData();
    form.append("file", input.files[0]);
    btn.disabled = true;
    res.textContent = "sending " + input.files[0].name + "…"; res.className = "result";
    fetch(document.body.dataset.adminApi + "backups/upload", { method: "POST", credentials: "same-origin", body: form,
      headers: { "Accept": "application/json", "X-CSRFToken": (document.querySelector('meta[name="csrf-token"]') || {}).content || "" } })
      .then(function (r) { return r.json().catch(function () { return { error: "HTTP " + r.status }; }); },
            function (e) { return { error: "network error: " + e }; })
      .then(function (r) {
        btn.disabled = false;
        if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
        input.value = "";
        res.textContent = "kept as " + r.saved.name + ": choose the parts to put back"; res.className = "result good";
        backups().then(function () { fillRestore(r.saved.name); });
      });
  });
  $("restore-go").addEventListener("click", function () {
    var go = this, res = $("restore-result"), name = $("restore-name").value;
    var b = listed.filter(function (x) { return x.name === name; })[0];
    var chosen = Array.prototype.slice.call(document.querySelectorAll("#restore-parts input:checked")).map(function (c) { return c.value; });
    if (!b) { res.textContent = "choose a backup"; res.className = "result bad"; return; }
    if (!chosen.length) { res.textContent = "choose the parts to put back"; res.className = "result bad"; return; }
    S.confirm(go, "Put back " + chosen.map(function (p) { return PART_WORDS[p] || p; }).join(", ") + " as of " + S.when(b.created_at) + "?",
      { yes: "Restore", no: "Cancel", detail: "The present " + (chosen.length > 1 ? "parts are" : "part is") +
        " replaced by the backup's. The present state is saved first in a backup of its own: a restore can be undone." }).then(function (ok) {
      if (!ok) return;
      go.disabled = true;
      S.admin("POST", "backups/" + encodeURIComponent(name) + "/restore", { parts: chosen }).then(function (r) {
        go.disabled = false;
        res.textContent = r.error || "restore started: it is listed with the runs (Daily learning)";
        res.className = "result " + (r.error ? "bad" : "good");
        setTimeout(function () { runs(); backups(); }, 2500);
      });
    });
  });
  $("backup-now").addEventListener("click", function () {
    var res = $("backup-result");
    S.admin("POST", "backups", {}).then(function (r) {
      res.textContent = r.error || "backup started: it is listed below in a moment, and with the runs";
      res.className = "result " + (r.error ? "bad" : "good");
      setTimeout(function () { runs(); backups(); }, 2500);
    });
  });
  backups();
  // ---------------------------------------------------------------- the knowledge: in the Data dictionary
  var dictUrl = document.body.dataset.dictionaryUrl || "";
  var mapUrl = (document.body.dataset.chatApi || "").replace(/api\/$/, "") + "map";
  document.querySelectorAll("a[data-go]").forEach(function (a) {
    a.href = a.dataset.go === "map" ? mapUrl : a.dataset.go === "teach" ? mapUrl.replace(/map$/, "teach") : dictUrl + "#" + a.dataset.go;
  });
  loadSettings();
  runs();
})();
