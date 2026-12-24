/* supagent chat page: conversations, answers with their query results (table / chart,
   copy, CSV, Excel, PNG), files (screenshots, Excel extracts), feedback, stop. */
(function () {
  "use strict";
  var S = window.supagent, V = window.supagentViz, el = S.el;
  var list = document.getElementById("conv-list");
  var box = document.getElementById("messages");
  var form = document.getElementById("ask");
  var input = document.getElementById("question");

  /* the question box's height: dragged from its top edge (up: taller), the arrow keys on the edge, double-click for
     the default; kept in this browser */
  (function () {
    var grip = document.getElementById("question-grip"), KEY = "supagent-question-height", MIN = 44;
    if (!grip || !input) return;
    function max() { return Math.max(MIN, Math.round(window.innerHeight * 0.7)); }
    function set(h, keep) {
      var v = Math.min(Math.max(Math.round(h), MIN), max());
      input.style.height = v + "px";
      grip.setAttribute("aria-valuenow", String(v));
      if (keep) { try { window.localStorage.setItem(KEY, String(v)); } catch (e) { /* private mode */ } }
    }
    try { var saved = parseInt(window.localStorage.getItem(KEY) || "", 10); if (saved) set(saved, false); } catch (e) { /* none */ }
    grip.setAttribute("aria-valuemin", String(MIN));
    grip.addEventListener("pointerdown", function (e) {
      if (e.button !== 0) return;
      e.preventDefault();
      var y0 = e.clientY, h0 = input.getBoundingClientRect().height;
      grip.classList.add("dragging");
      grip.setPointerCapture(e.pointerId);
      function move(ev) { set(h0 + (y0 - ev.clientY), false); }
      function up(ev) {
        grip.classList.remove("dragging");
        grip.removeEventListener("pointermove", move);
        grip.removeEventListener("pointerup", up);
        grip.removeEventListener("pointercancel", up);
        set(input.getBoundingClientRect().height, true);
      }
      grip.addEventListener("pointermove", move);
      grip.addEventListener("pointerup", up);
      grip.addEventListener("pointercancel", up);
    });
    grip.addEventListener("keydown", function (e) {
      var h = input.getBoundingClientRect().height;
      if (e.key === "ArrowUp") { e.preventDefault(); set(h + 24, true); }
      else if (e.key === "ArrowDown") { e.preventDefault(); set(h - 24, true); }
    });
    grip.addEventListener("dblclick", function () {
      input.style.height = "";
      grip.removeAttribute("aria-valuenow");
      try { window.localStorage.removeItem(KEY); } catch (e) { /* none */ }
    });
  })();
  var send = document.getElementById("send");
  var current = null;          // conversation id
  var running = null;          // id of the answer being computed
  var polling = null;
  var openSteps = {};          // answer id -> its tool list opened by the user (kept through the refreshes)
  var STORE = "supagent.conversation";

  function remember(id) { try { if (id) localStorage.setItem(STORE, String(id)); else localStorage.removeItem(STORE); } catch (e) { /* private mode */ } }
  function remembered() { try { return parseInt(localStorage.getItem(STORE) || "", 10) || null; } catch (e) { return null; } }
  /* (0.10.11.1) the chat being drawn: still marked at the next load of the page, it never finished (the page froze
     on it, or was reloaded while it drew): it is then not opened again by itself, the page says so */
  var OPENING = "supagent.opening";
  function opening(id) { try { if (id) localStorage.setItem(OPENING, String(id)); else localStorage.removeItem(OPENING); } catch (e) { /* private mode */ } }
  function unfinished() { try { return parseInt(localStorage.getItem(OPENING) || "", 10) || null; } catch (e) { return null; } }

  // ---------------------------------------------------------------- copy (clipboard API needs HTTPS: fallback)
  function toast(msg) {
    var t = el("div", { class: "toast", role: "status", text: msg });
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 1600);
  }
  function copy(text, what) {
    var done = function () { toast((what || "Text") + " copied"); };
    var fallback = function () {
      var ta = el("textarea", { style: "position:fixed;left:-9999px;top:0", "aria-hidden": "true" });
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      ta.remove();
      if (ok) done(); else toast("Copy is blocked by the browser: select the text and press Ctrl+C");
    };
    if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, fallback);
    else fallback();
  }
  function copyButton(label, getText, what) {
    return el("button", { type: "button", class: "linkish", text: label, onclick: function () { copy(getText(), what); } });
  }

  // ---------------------------------------------------------------- conversations
  // select: a conversation id to open, undefined for the welcome page, null to keep the page
  function loadConversations(select) {
    return S.chat("GET", "conversations").then(function (data) {
      var rows = data.conversations || [];
      list.innerHTML = "";
      rows.forEach(function (c) {
        list.appendChild(el("li", { class: c.id === current ? "on" : "", "data-id": c.id }, [
          el("a", { href: "#", title: c.title || "", text: c.title || "Conversation " + c.id,
                    onclick: function (ev) { ev.preventDefault(); open(c.id); } }),
          el("button", { type: "button", title: "Delete this conversation", "aria-label": "Delete " + (c.title || "this conversation"),
                         text: "×", onclick: function (ev) { askRemove(ev.currentTarget, c); } })
        ]));
      });
      if (select === null) return;
      if (select && rows.some(function (c) { return c.id === select; })) open(select);
      else welcome();
    });
  }

  function markList() {
    list.querySelectorAll("li").forEach(function (li) { li.classList.toggle("on", parseInt(li.dataset.id, 10) === current); });
  }

  function welcome() {
    current = null;
    remember(null);
    stopPolling();
    busy(null);
    box.innerHTML = "";
    var t = document.getElementById("welcome").content.cloneNode(true);
    t.querySelectorAll(".chip").forEach(function (b) {
      b.addEventListener("click", function () { askThis(b.textContent); });
    });
    box.appendChild(t);
    markList();
    focusInput();
    glance(0);
  }

  // (0.14.0) production at a glance on the empty chat: the state, the few unusual things, each a question ready to ask
  var MARK = { alert: "\u25B2 ", unusual: "\u25B2 ", stale: "\u25B2 ", warning: "\u25B2 ", normal: "\u2713 " }, watching = null;
  function glance(turn) {
    clearTimeout(watching);
    var at = document.getElementById("now");
    if (!at || current !== null) return;
    S.chat("GET", "now").then(function (d) {
      if (!at.isConnected || current !== null || d.error || d.level === "off") return;
      at.hidden = false;
      at.className = "now " + d.level;
      at.replaceChildren.apply(at, [
        el("div", { class: "now-head" }, [el("strong", { text: (MARK[d.level] || "") + d.title }),
          el("span", { text: d.level === "none" ? "choose them in Settings" : d.period + (d.until ? ", until " + d.until : "") })]),
        d.level === "reading" ? el("progress", { max: d.total, value: d.read, "aria-label": "Panels read" }) : null,
        (d.items || []).length ? el("ul", {}, d.items.map(function (x) {
          return el("li", {}, [el("button", { type: "button", class: "now-item " + x.state, title: "Ask: " + x.ask, onclick: function () { askThis(x.ask); } }, [
            el("span", { class: "now-what" }, [el("b", { text: x.title }), x.name ? " " + x.name : "", x.others > 0 ? el("small", { text: " +" + x.others }) : ""]),
            el("span", { class: "now-text", text: x.text })])]);
        })) : null,
        d.more ? el("p", { class: "now-more" }, [el("button", { type: "button", class: "linkish", text: "and " + d.more + " more: ask how production is", onclick: function () { askThis("How is production?"); } })]) : null,
        (d.together || []).length ? el("p", { class: "now-more", text: "At the same time, " + d.together[0] }) : null,
        (d.better || []).length ? el("p", { class: "now-more", text: "Better than usual: " + d.better.join("; ") }) : null].filter(Boolean));
      // while it is being read: every two seconds; then every two minutes as long as the page stays on it
      watching = setTimeout(function () { glance(turn + 1); }, d.level === "reading" && turn < 60 ? 2000 : 120000);
    }).catch(function () { /* the chat works without it */ });
  }

  // focus: a message to show (a chat found by the search), else the end of the conversation
  function open(id, focus) {
    stopPolling();
    opening(id);
    S.chat("GET", "conversations/" + id).then(function (data) {
      if (data.error) { opening(null); welcome(); return; }
      current = id;
      remember(id);
      box.innerHTML = "";
      var msgs = data.messages || [];
      msgs.forEach(function (m, i) { box.appendChild(render(m, msgs[i - 1])); });
      markSubjects();
      var last = msgs[msgs.length - 1];
      if (last && last.role === "assistant" && /^(pending|running|cancelling)$/.test(last.status)) poll(last.id);
      else busy(null);
      var node = focus ? box.querySelector('.msg[data-id="' + focus + '"]') : null;
      if (node) {
        var prev = node.previousElementSibling;
        (node.classList.contains("assistant") && prev && prev.classList.contains("user") ? prev : node).scrollIntoView({ block: "start" });
        node.classList.add("found-flash");
        setTimeout(function () { node.classList.remove("found-flash"); }, 2500);
      } else {
        scrollDown();
      }
      markList();
      opening(null);
    });
  }

  function reopenNote(id) {
    var note = el("div", { class: "reopen-note", role: "status" }, [
      el("p", { text: "The chat that was open last time did not finish opening (it may hold more than this page can " +
                      "draw), so it was not opened again." }),
      el("div", {}, [
        el("button", { type: "button", class: "btn small", text: "Open it", onclick: function () { open(id); } }),
        el("button", { type: "button", class: "btn small", text: "Delete it", onclick: function (ev) {
          S.confirm(ev.currentTarget, "Delete this chat?", { detail: "Its messages, results and files go for good; " +
            "what the agent learned from it stays." }).then(function (ok) {
            if (ok) S.chat("DELETE", "conversations/" + id).then(function () { note.remove(); loadConversations(null); });
          });
        } })])]);
    box.insertBefore(note, box.firstChild);
  }

  // ---------------------------------------------------------------- search in the user's own chats
  var search = document.getElementById("conv-search"), found = document.getElementById("conv-found");
  var searchTimer = null, searchSeq = 0;
  function searchChats() {
    var q = search.value.trim();
    if (q.length < 2) { searchSeq++; found.hidden = true; found.innerHTML = ""; list.hidden = false; return; }
    var seq = ++searchSeq;
    S.chat("GET", "chats/search?q=" + encodeURIComponent(q)).then(function (d) {
      if (seq !== searchSeq) return;                  // a newer search was typed meanwhile
      found.innerHTML = "";
      (d.results || []).forEach(function (r) {
        found.appendChild(el("li", { class: "found" }, [el("a", { href: "#", title: r.title,
          onclick: function (ev) { ev.preventDefault(); open(r.conversation_id, r.message_id); } }, [
            el("span", { class: "found-title", text: r.title }),
            el("span", { class: "found-text", text: r.question && r.question !== r.title ? r.question : r.snippet }),
            el("span", { class: "found-when", text: S.when(r.at) })])]));
      });
      if (!(d.results || []).length) found.appendChild(el("li", { class: "found-none", text: d.error || "No chat found." }));
      list.hidden = true;
      found.hidden = false;
    });
  }
  search.addEventListener("input", function () { clearTimeout(searchTimer); searchTimer = setTimeout(searchChats, 300); });
  search.addEventListener("keydown", function (ev) { if (ev.key === "Escape") { search.value = ""; searchChats(); } });

  function remove(id) {
    S.chat("DELETE", "conversations/" + id).then(function () {
      if (id === current) loadConversations(undefined); else loadConversations(null);
    });
  }
  /* a chat is deleted after a second confirmation, which says what goes (and that an answer is running) */
  function askRemove(btn, c) {
    var busyHere = c.id === current && running;
    S.confirm(btn, "Delete \u201c" + (c.title || "Conversation " + c.id) + "\u201d?", {
      detail: (busyHere ? "Its answer being written stops. " : "") + "Its messages, results and files go for good; what " +
              "the agent learned from it (Helpful answers, memory) stays." }).then(function (ok) {
      if (!ok) return;
      if (busyHere) S.chat("POST", "messages/" + running + "/cancel", {});
      remove(c.id);
    });
  }

  // ---------------------------------------------------------------- one answer
  function cut(t, n) { return t.length > n ? t.slice(0, n) + " …" : t; }
  function stepsView(steps, key) {
    steps = (steps || []).filter(function (s) { return s.tool !== "understood"; });
    if (!steps.length) return null;
    var d = el("details", { class: "steps" });
    if (key !== undefined && openSteps[key]) d.open = true;
    if (key !== undefined) d.addEventListener("toggle", function () { openSteps[key] = d.open; });
    var light = steps.every(function (s) { return DOING[s.tool]; });      // (0.13.0) the light mode: in words
    d.appendChild(el("summary", { text: light ? "How this was answered" :
      steps.length + (steps.length === 1 ? " tool call: " : " tool calls: ") + steps.map(function (s) { return s.tool; }).join(", ") }));
    steps.forEach(function (s) {
      if (DOING[s.tool] && s.args && s.args.state) {      // (0.13.0) what a follow-up goes on from: not to read
        s = Object.assign({}, s, { args: Object.assign({}, s.args) });
        delete s.args.state;
      }
      var st = el("div", { class: "step " + (s.status || "") }, [
        el("div", {}, [el("span", { class: "name", text: DOING[s.tool] || s.tool }),
          document.createTextNode(s.status === "running" ? "  running…" :
            (s.seconds !== undefined && s.seconds !== null ? "  " + s.seconds + " s" : "") + (s.status === "error" ? "  failed" : ""))])
      ]);
      if (s.tool === "search_knowledge" && s.found) {      // what the search found, readable (0.9.6)
        var q = s.args && (s.args.query || (s.args.request && s.args.request.query));
        if (q) st.appendChild(el("div", { class: "found-q", text: "Searched for: " + q + S.readAs(s.read) }));
        if (!s.found.length) st.appendChild(el("div", { class: "found-none", text: "Nothing found." }));
        else st.appendChild(el("ul", { class: "found" }, s.found.map(function (f) {
          return el("li", {}, [el("span", { class: "badge", text: f.kind || "item" }), " " + f.title]);
        })));
        d.appendChild(st);
        return;
      }
      if (s.args && Object.keys(s.args).length) st.appendChild(el("pre", { text: cut(JSON.stringify(s.args, null, 2), 4000) }));
      if (s.result) st.appendChild(el("pre", { text: cut(String(s.result), 4000) }));
      d.appendChild(st);
    });
    return d;
  }

  // how the question was understood (0.9.6): the router's reading in the team's names, the earlier requests like it
  // (and how they were answered), or a general question answered without the platform's data
  function understoodView(steps) {
    var u = null;
    (steps || []).forEach(function (s) { if (s.tool === "understood" && s.args) u = s.args; });
    if (!u || !(u.as || u.general || (u.similar && u.similar.length))) return null;
    var box = el("div", { class: "understood" });
    if (u.general) box.appendChild(el("div", { text: "A general question: answered without this platform's data." }));
    if (u.as) box.appendChild(el("div", {}, [el("span", { class: "lbl", text: "Understood as: " }), u.as]));
    if (u.similar && u.similar.length) {
      box.appendChild(el("div", { class: "lbl", text: "Similar earlier requests (their way was reused):" }));
      box.appendChild(el("ul", {}, u.similar.map(function (r) {
        var how = [r.status, r.uses ? "used " + r.uses + (r.uses === 1 ? " time" : " times") : null].filter(Boolean).join(", ");
        return el("li", { text: r.question + (how ? " (" + how + ")" : "") });
      })));
    }
    return box;
  }

  // the work plan of a big request (0.9.2): the tasks the agent keeps, their state and what each found
  var PLAN_MARK = { pending: "\u25cb", in_progress: "\u25b6", done: "\u2713", dropped: "\u2013" };
  function planView(steps, live) {
    var last = null;
    (steps || []).forEach(function (s) { if (s.tool === "work_plan" && (s.ledger || s.result)) last = s; });
    if (!last) return null;
    var d = el("details", { class: "plan" });
    if (live) d.open = true;
    var tasks = last.ledger && last.ledger.tasks;
    if (!tasks) {                                   // while it works: the plan as the system gave it back
      d.appendChild(el("summary", { text: "Work plan" }));
      d.appendChild(el("pre", { text: String(last.result || "").replace(/^Work plan kept[^\n]*\n/, "") }));
      return d;
    }
    var done = tasks.filter(function (t) { return t.status === "done" || t.status === "dropped"; }).length;
    d.appendChild(el("summary", { text: "Work plan: " + done + " of " + tasks.length + " tasks done" }));
    var ol = el("ol");
    tasks.forEach(function (t) {
      var li = el("li", { class: "task " + (t.status || "pending") }, [
        el("span", { class: "mark", text: PLAN_MARK[t.status] || "\u25cb" }),
        el("span", { class: "title", text: " " + t.title })]);
      if (t.note) li.appendChild(el("span", { class: "note", text: " \u2014 " + t.note }));
      if (t.by === "system") li.title = "Added by the system (the investigation's steps, a finding to explain)";
      ol.appendChild(li);
    });
    d.appendChild(ol);
    return d;
  }

  function filesView(files) {
    if (!files || !files.length) return null;
    var f = el("div", { class: "files" });
    files.forEach(function (x) {
      var card = el("div", { class: "file-card" });
      var image = x.url && /^image\//.test(x.mime || "");
      var head = el("div", { class: "file-head" }, [el("span", { class: "file-name", text: x.name || "file" })]);
      if (x.rows !== undefined && x.rows !== null) head.appendChild(el("span", { class: "muted", text: S.num(x.rows) + " rows" + (x.truncated ? " (cut at the row limit)" : "") }));
      if (x.size) head.appendChild(el("span", { class: "muted", text: S.bytes(x.size) }));
      if (x.url) {
        head.appendChild(el("a", { class: "btn small primary", href: x.url + "?download=1", download: x.name, text: image ? "Download image" : "Download" }));
        if (image) head.appendChild(el("a", { class: "btn small", href: x.url, target: "_blank", rel: "noopener", text: "Open" }));
      } else {
        head.appendChild(el("span", { class: "muted", text: x.note || "not kept" }));
      }
      card.appendChild(head);
      if (image) {
        card.appendChild(el("a", { href: x.url, target: "_blank", rel: "noopener", title: "Open the full image" },
                            [el("img", { src: x.url, alt: x.name, loading: "lazy" })]));
      }
      f.appendChild(card);
    });
    return f;
  }

  function resultsView(m) {
    var results = m.results || [];
    if (!results.length) return null;
    var card = el("div", { class: "result-card" });
    var tabs = el("div", { class: "result-tabs", role: "tablist" });
    var holder = el("div", {});
    var show = function (n) {
      tabs.querySelectorAll("button").forEach(function (b, i) { b.classList.toggle("on", i === n); });
      holder.innerHTML = "";
      holder.appendChild(resultView(m, n, results[n]));
    };
    if (results.length > 1) {
      results.forEach(function (r, i) {
        var rows = S.num(r.row_count) + (r.row_count === 1 ? " row" : " rows");
        tabs.appendChild(el("button", { type: "button", role: "tab", text: (r.title || "Result " + (i + 1)) + " · " + rows,
                                        title: (r.title ? r.title + "\n" : "") + (r.sql || "").slice(0, 300),
                                        onclick: function () { show(i); } }));
      });
      card.appendChild(tabs);
    }
    card.appendChild(holder);
    show(results.length - 1);
    if (results[results.length - 1].tool === "read_dashboard" || results[results.length - 1].tool === "read_metric") {
      var many = results.reduce(function (n, r) { return n + (r.row_count || 0); }, 0);
      var fold = el("details", { class: "figures" }, [el("summary", { text: "All the figures read (" + many + (many === 1 ? " row" : " rows") + ", Excel and CSV)" })]);
      fold.addEventListener("toggle", function () { if (fold.open) show(results.length - 1); });     // drawn at its real width
      fold.appendChild(card);
      return fold;
    }
    return card;
  }

  /* (0.10.11.1) an earlier answer of the chat: its rows are read when asked (the chat opens with the last ones only) */
  function laterView(node, bubble, m) {
    var b = el("button", { type: "button", class: "btn small", text: "Show the query results" });
    b.addEventListener("click", function () {
      b.disabled = true;
      b.textContent = "Reading the results…";
      S.chat("GET", "messages/" + m.id).then(function (full) {
        if (full.error || !full.id) { b.disabled = false; b.textContent = "Show the query results"; toast(full.error || "Not read"); return; }
        m.results = full.results || [];
        m.results_later = false;
        node._sig = null;
        fill(node, bubble, m);
      });
    });
    return el("div", { class: "results-later" }, [b]);
  }

  function resultView(m, n, res) {
    var p = V.plan(res);
    var wrap = el("div", {});
    var mode = p.kind === "none" ? "table" : "chart";
    var measure = (p.nums || [])[0];
    var bar = el("div", { class: "viz-toolbar" });
    var body = el("div", { class: "viz-body" });
    var caption = (res.title ? res.title + " · " : "") + S.num(res.row_count) + " row" + (res.row_count === 1 ? "" : "s") +
                  (res.database ? " · " + res.database : "") +
                  (res.truncated ? " · first " + S.num((res.rows || []).length) + " rows here" +
                   (res.cut_for_page ? ", long values cut" : "") + ": ask for an Excel extract for all" :
                   res.cut_for_page ? " · long values cut here: an Excel extract has them whole" : "");
    bar.appendChild(el("span", { class: "caption", text: caption }));
    var seg = el("span", { class: "seg", role: "group", "aria-label": "View" });
    var bTable = el("button", { type: "button", text: "Table" });
    var bChart = el("button", { type: "button", text: "Chart" });
    if (p.kind === "none") { bChart.disabled = true; bChart.title = "No chart: " + p.why; }
    seg.appendChild(bTable);
    seg.appendChild(bChart);
    bar.appendChild(seg);
    var pick = null;
    if (p.kind !== "none" && p.kind !== "figures" && (p.nums || []).length > 1) {
      pick = el("select", { "aria-label": "Value to draw" }, p.nums.map(function (c, i) { return el("option", { value: i, text: c.name }); }));
      pick.addEventListener("change", function () { measure = p.nums[+pick.value]; draw(); });
      bar.appendChild(pick);
    }
    bar.appendChild(copyButton("Copy", function () { return V.csvText(res, "\t"); }, "Table"));
    bar.appendChild(el("button", { type: "button", class: "linkish", text: "CSV", title: "Download the rows as CSV",
      onclick: function () { V.download(new Blob(["﻿" + V.csvText(res, ",")], { type: "text/csv;charset=utf-8" }), "result-" + m.id + "-" + (n + 1) + ".csv"); } }));
    bar.appendChild(el("a", { class: "linkish", href: "api/messages/" + m.id + "/results/" + n + ".xlsx", text: "Excel",
      download: "result-" + m.id + "-" + (n + 1) + ".xlsx", title: "Download the rows as an Excel file" }));
    var bPng = el("button", { type: "button", class: "linkish", text: "PNG", title: "Download the chart as an image",
      onclick: function () {
        var node = body.querySelector("svg.viz-svg");
        if (node) V.png(node, "chart-" + m.id + "-" + (n + 1) + ".png").catch(function (e) { toast(String(e.message || e)); });
      } });
    bar.appendChild(bPng);
    function draw() {
      body.innerHTML = "";
      bTable.classList.toggle("on", mode === "table");
      bChart.classList.toggle("on", mode === "chart");
      if (pick) pick.hidden = mode !== "chart";
      var drawn = false;
      if (mode === "chart") {
        if (p.kind === "line") drawn = V.drawLine(body, res, p, measure);
        else if (p.kind === "bar") drawn = V.drawBars(body, res, p, measure);
        else if (p.kind === "figures") drawn = V.drawFigures(body, res, p);
        if (!drawn) { body.appendChild(el("div", { class: "viz-note", text: "Nothing to draw with these rows: here is the table." })); V.drawTable(body, res); }
      } else {
        V.drawTable(body, res);
      }
      bPng.hidden = !(mode === "chart" && body.querySelector("svg.viz-svg"));
    }
    bTable.addEventListener("click", function () { mode = "table"; draw(); });
    bChart.addEventListener("click", function () { if (!bChart.disabled) { mode = "chart"; draw(); } });
    wrap.appendChild(bar);
    wrap.appendChild(body);
    if (res.sql) {
      var d = el("details", { class: "sql" }, [el("summary", { text: res.tool === "promql_query" ? "PromQL" : "SQL" }),
        el("pre", { text: res.sql }), copyButton(res.tool === "promql_query" ? "Copy the PromQL" : "Copy the SQL", function () { return res.sql; }, "Query")]);
      wrap.appendChild(d);
    }
    // drawn once in the page (its width is known then)
    requestAnimationFrame(draw);
    return wrap;
  }

  function feedbackView(m) {
    var wrap = el("span", { class: "fb-wrap" });
    var why = el("form", { class: "fb-why", hidden: true });
    var light = !!document.getElementById("open-reports"), teaches = "";      // (0.18.0) light mode: what is right is taught, by who may
    var input = el("input", { type: "text", maxlength: "1000", "aria-label": light ? "What is right?" : "What was wrong",
      placeholder: light ? "What is right? e.g. failed jobs = runs with STATUS=FAILED or KILLED" : "What was wrong? e.g. killed jobs count as failed too (optional)" });
    why.appendChild(input);
    why.appendChild(el("button", { type: "submit", class: "fb", text: light ? "OK" : "Send" }));
    var lesson = el("div", { class: "teach-said fb-lesson", role: "status", hidden: true });
    var said = el("span", { class: "fb-said muted" });
    function showReason() {
      said.textContent = m.feedback === -1 && m.feedback_reason ? "Your note: " + m.feedback_reason : "";
      why.hidden = !(m.feedback === -1 && !m.feedback_reason);
    }
    why.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var reason = input.value.trim();
      if (!reason) { why.hidden = true; return; }
      if (teaches) { S.teach(reason, lesson, { edit: function (t) { input.value = t; input.focus(); }, done: function () { why.hidden = true; taught(); } }); return; }
      S.chat("POST", "messages/" + m.id + "/feedback", { value: -1, reason: reason }).then(function (r) {
        m.feedback_reason = r.feedback_reason;
        showReason();
        toast(light ? "Thank you: the people who teach the chat see it" : "Thank you: the admins see it, and the agent learns what it says about the data");
      });
    });
    function taught() {                                        // kept: the same question, answered the right way
      var node = wrap.closest(".msg"), q = node && node._question;
      lesson.hidden = false;
      lesson.replaceChildren(el("p", {}, ["Kept in ", el("a", { href: (document.body.dataset.chatApi || "").replace(/api\/$/, "") + "teach", text: "Teach" }), "."]),
        q ? el("div", { class: "actions" }, [el("button", { type: "button", class: "btn small primary", text: "Ask again", onclick: function () { lesson.hidden = true; askThis(q); } })]) : el("span"));
    }
    function always(sentence) {                                // Helpful: the way it was read can be kept, in one click
      lesson.hidden = false;
      var yes = el("button", { type: "button", class: "btn small primary", text: "Yes, keep it", onclick: function () {
        yes.disabled = true;
        S.chat("POST", "teach/read", { text: sentence }).then(function (d) {
          return d.error ? d : S.chat("POST", "teach", { keep: d.keep });
        }).then(function (r) { if (r.error) lesson.replaceChildren(el("p", { class: "teach-bad", text: r.error })); else { lesson.hidden = true; toast("Kept in Teach"); } });
      } });
      lesson.replaceChildren(el("p", {}, ["Always answer it this way? ", el("b", { text: sentence })]), el("div", { class: "actions" }, [yes, el("button", { type: "button", class: "btn small", text: "No", onclick: function () { lesson.hidden = true; } })]));
    }
    [[1, "Helpful"], [-1, light ? "Not right?" : "Not helpful"]].forEach(function (p) {
      var b = el("button", { type: "button", class: "fb" + (m.feedback === p[0] ? " on" : ""), text: p[1],
        title: light ? (p[0] === 1 ? "This answer helped me" : "Say what is right") : p[0] === 1 ? "Keep this answer's SQL as an example for similar questions" : "Mark this answer as not helpful",
        onclick: function () {
          var value = m.feedback === p[0] ? 0 : p[0];
          S.chat("POST", "messages/" + m.id + "/feedback", { value: value }).then(function (r) {
            m.feedback = r.feedback;
            m.feedback_reason = r.feedback_reason;
            wrap.querySelectorAll(".fb").forEach(function (x) { x.classList.remove("on"); });
            if (r.feedback === p[0]) b.classList.add("on");
            if (r.example_kept) toast("Kept as an example for similar questions");
            showReason();
            lesson.hidden = true; teaches = r.feedback === -1 ? r.teach || "" : "";
            if (r.feedback === 1 && r.teach) always(r.teach);
            if (r.feedback === -1) { if (teaches && !input.value) input.value = teaches; input.focus(); }
          });
        } });
      wrap.appendChild(b);
    });
    wrap.appendChild(why);
    wrap.appendChild(said);
    wrap.appendChild(lesson);
    showReason();
    return wrap;
  }

  function codeCopyButtons(answer) {
    answer.querySelectorAll("pre").forEach(function (pre) {
      var code = pre.textContent;
      pre.appendChild(el("button", { type: "button", class: "linkish copy-code", text: "Copy", onclick: function () { copy(code, "Code"); } }));
    });
  }

  /* the chat's subjects (0.8): a thin line where a question starts a new subject or goes back to an earlier one
     (each answer is given the messages of its own subject only) */
  function markSubjects() {
    box.querySelectorAll(".subject-line").forEach(function (x) { x.remove(); });
    var first = {}, prev = null;
    box.querySelectorAll(".msg.user").forEach(function (node) {
      var t = node.dataset.topic;
      if (!t) return;
      var text = (node.querySelector(".bubble") || {}).textContent || "";
      var known = Object.prototype.hasOwnProperty.call(first, t);
      if (prev !== null && t !== prev) {
        var back = known ? first[t] : "";
        node.parentNode.insertBefore(el("div", { class: "subject-line", role: "separator",
          title: known ? "This question is about an earlier subject: the answer was given that subject's messages" :
            "A new subject: the answer was given none of the earlier messages",
          text: known ? "Back to: " + (back.length > 70 ? back.slice(0, 70) + "…" : back) : "New subject" }), node);
      }
      if (!known) first[t] = text;
      prev = t;
    });
  }

  function render(m, prev) {
    if (m.role === "user") {
      return el("div", { class: "msg user", "data-id": m.id, "data-topic": m.topic === null || m.topic === undefined ? null : String(m.topic) }, [
        el("div", { class: "bubble", text: m.content }),
        el("div", { class: "stamp", text: "Asked " + S.whenFull(m.created_at || new Date()) }),
        el("div", { class: "tools" }, [copyButton("Copy", function () { return m.content; }, "Question"),
          el("button", { type: "button", class: "linkish", text: "Ask again", onclick: function () { askThis(m.content); } })])
      ]);
    }
    var node = el("div", { class: "msg assistant" + (m.status === "error" ? " error" : ""), "data-id": m.id,
                           "data-topic": m.topic === null || m.topic === undefined ? null : String(m.topic) });
    node._question = prev && prev.role === "user" ? prev.content : "";
    var bubble = el("div", { class: "bubble" });
    node.appendChild(bubble);
    fill(node, bubble, m);
    return node;
  }

  function waited(m) {
    return m.created_at ? (Date.now() - new Date(String(m.created_at).replace(" ", "T") + "Z")) / 1000 : 99;
  }

  function elapsed(m) {
    if (!m.created_at) return "";
    var secs = Math.round((Date.now() - new Date(String(m.created_at).replace(" ", "T") + "Z")) / 1000);
    return secs >= 0 ? " (" + (secs < 60 ? secs + " s" : Math.floor(secs / 60) + " min " + (secs % 60) + " s") + ")" : "";
  }

  /* (0.13.0) the light mode's steps in words */
  var DOING = { find: "Finding what the question is about", plan: "Choosing the data and what to calculate", read_dashboard: "Reading the panels", read_metric: "Reading the metric",
                explain: "Writing the explanation", search: "Looking for other dashboards", report: "Preparing the report" };
  function doing(step) {
    var said = step.tool === "read_dashboard" && step.args && step.args.same ? "Asking the data, as this panel does" : DOING[step.tool];
    if (!said) return "Running " + step.tool + "…";
    return said + (/^\d+ \/ \d+$/.test(step.result || "") ? " (" + step.result + ")" : "") + "…";
  }

  /* (0.14.0) the light mode: what one asks next, one click each (under the last answer only: the style hides the others') */
  function nextView(m) {
    var state = null;
    (m.steps || []).forEach(function (s) { if (DOING[s.tool] && s.args && s.args.state) state = s.args.state; });
    if (!state || m.status !== "done") return null;
    var fr = !!state.french, asks = [];
    if ((state.names || []).length) asks = state.names.slice(0, 6);
    else if ((state.cards || []).length || (state.measures || []).length) {
      var who = Object.keys(state.where || {}).map(function (k) { return state.where[k]; })[0];
      if (/\battention\b|\bsurveiller\b/.test(m.content || "")) asks.push(fr ? "Pourquoi ?" : "Why did it happen?");
      if ((state.measures || []).some(function (x) { return x[2] && typeof x[2] === "object"; })) asks.push(fr ? "Pourquoi ?" : "Why?", fr ? "Et la semaine d\u2019avant ?" : "And the week before?");
      else asks.push(fr ? "Et hier ?" : "And yesterday?", fr ? "Depuis lundi ?" : "Since Monday?");
      if (who) asks.push(fr ? "À quoi est lié " + who + " ?" : "What is " + who + " linked to?");
    }
    if (!asks.length) return null;
    return el("div", { class: "next", role: "group", "aria-label": "Ask next" }, asks.map(function (q) {
      return el("button", { type: "button", class: "chip", text: q, onclick: function () { askThis(q); } });
    }));
  }

  function fill(node, bubble, m) {
    // redraw only what changed: an opened tool list, a selection, a scroll position stay as they are
    var sig = JSON.stringify([m.status, m.steps, m.content, m.feedback, (m.files || []).length, (m.results || []).length]);
    var ticking = /^(pending|running|cancelling)$/.test(m.status);
    if (node._sig === sig && bubble.childNodes.length) {
      if (ticking) {
        var w = bubble.querySelector(".working .what");
        if (w) w.textContent = w.dataset.base + elapsed(m);
      }
      return;
    }
    node._sig = sig;
    bubble.innerHTML = "";
    if (ticking) {
      var steps = m.steps || [];
      var last = steps[steps.length - 1];
      var what = m.status === "cancelling" ? "Stopping…" : m.status === "pending" ? "Waiting for the agent…" :
        (last && last.status === "running" ? doing(last) : "Thinking…");
      var label = el("span", { class: "what", text: what + elapsed(m) });
      label.dataset.base = what;
      bubble.appendChild(el("div", { class: "working" }, [el("span", { class: "dots", "aria-hidden": "true" }, [el("i"), el("i"), el("i")]), label]));
      if (m.content && m.html) {                    // (0.13.0) the figures are read: shown while the explanation is written
        var early = el("div", { class: "answer early", html: m.html });
        S.fitTables(early);
        bubble.insertBefore(early, bubble.firstChild);
      }
      var uv = understoodView(steps);
      if (uv) bubble.appendChild(uv);
      var pv = planView(steps, true);
      if (pv) bubble.appendChild(pv);
      var sv = stepsView(steps, m.id);
      if (sv) bubble.appendChild(sv);
      return;
    }
    var answer = el("div", { class: "answer", html: m.html || S.esc(m.content) });
    S.fitTables(answer);
    codeCopyButtons(answer);
    bubble.appendChild(answer);
    var rv = resultsView(m);
    if (rv) bubble.appendChild(rv);
    else if (m.results_later) bubble.appendChild(laterView(node, bubble, m));
    var fv = filesView(m.files);
    if (fv) bubble.appendChild(fv);
    var meta = el("div", { class: "meta" });
    meta.appendChild(copyButton("Copy answer", function () { return m.content || ""; }, "Answer"));
    if (m.status === "done") meta.appendChild(feedbackView(m));
    if (m.status === "error" || m.status === "cancelled") {
      meta.appendChild(el("button", { type: "button", class: "linkish", text: "Ask again", onclick: function () {
        if (node._question) askThis(node._question);
      } }));
    }
    if (m.finished_at) {
      var secs = m.created_at ? Math.round((new Date(String(m.finished_at).replace(" ", "T") + "Z") -
                                            new Date(String(m.created_at).replace(" ", "T") + "Z")) / 1000) : -1;
      meta.appendChild(el("span", { class: "stamp", text: "Answered " + S.whenFull(m.finished_at) + (secs >= 0 ? " \u00b7 " + secs + " s" : "") }));
    }
    bubble.appendChild(meta);
    var nv = nextView(m);
    if (nv) bubble.appendChild(nv);
    var uv2 = understoodView(m.steps);
    if (uv2) bubble.insertBefore(uv2, bubble.firstChild);
    var pv2 = planView(m.steps, false);
    if (pv2) bubble.appendChild(pv2);
    var sv2 = stepsView(m.steps, m.id);
    if (sv2) bubble.appendChild(sv2);
  }

  // ---------------------------------------------------------------- asking, polling, stopping
  function busy(id) {
    running = id;
    send.textContent = id ? "Stop" : "Send";
    send.classList.toggle("stop", !!id);
    send.classList.toggle("primary", !id);
    send.title = id ? "Stop this answer" : "Send (Enter)";
  }

  /* Each poll belongs to the chat on screen: opening another chat (or a new one) ends it, and a
     poll already on its way is then ignored, so that it never turns Send into Stop elsewhere. */
  var pollRound = 0;
  function stopPolling() {
    pollRound += 1;
    if (polling) { clearTimeout(polling); polling = null; }
  }

  function poll(id) {
    stopPolling();
    var round = pollRound;
    busy(id);
    S.chat("GET", "messages/" + id).then(function (m) {
      if (round !== pollRound) return;
      var node = box.querySelector('.msg.assistant[data-id="' + id + '"]');
      if (m.error && !m.id) { polling = setTimeout(function () { poll(id); }, 4000); return; }
      if (node) {
        var nearBottom = box.scrollHeight - box.scrollTop - box.clientHeight < 80;
        node.className = "msg assistant" + (m.status === "error" ? " error" : "");
        var last = !/^(pending|running|cancelling)$/.test(m.status);
        if (last) opening(current);               // the finished answer drawn: marked like an opening (0.10.11.1)
        fill(node, node.querySelector(".bubble"), m);
        if (last) opening(null);
        if (m.topic !== null && m.topic !== undefined && node.dataset.topic !== String(m.topic)) {
          node.dataset.topic = String(m.topic);         // its subject is known once the answer starts
          var q = node.previousElementSibling;
          while (q && !q.classList.contains("user")) q = q.previousElementSibling;
          if (q) q.dataset.topic = String(m.topic);
          markSubjects();
        }
        if (nearBottom) scrollDown();
      }
      if (/^(pending|running|cancelling)$/.test(m.status)) {
        polling = setTimeout(function () { poll(id); }, waited(m) < 15 ? 500 : 1500);    // (0.13.0) most answers are quick
      } else {
        busy(null);
        focusInput();
        /* the agent names the chat after its first answer (a short generic title): show it */
        [6000, 20000].forEach(function (ms) { setTimeout(function () { loadConversations(null).then(markList); }, ms); });
      }
    });
  }

  function scrollDown() { box.scrollTop = box.scrollHeight; }

  /* (0.11.0) the question box takes the focus only when this page has it: docked on Superset's pages (a frame of the
     same site), a focus() here would take the keyboard from the page being typed in (SQL Lab: Enter would send it) */
  function focusInput() { if (document.hasFocus()) input.focus(); }

  /* (0.11.0) a question asked by a click (a suggestion, Ask again): never while one is on its way (a double click asks
     once), never while an answer is written (Send is Stop then: it would stop that answer), said so */
  function askThis(text) {
    if (sending) return;
    if (running) { toast("An answer is being written: wait for it, or press Stop first"); return; }
    input.value = text;
    submit();
  }

  var sending = false;                    // (0.11.0) a question or a /note on its way: Enter, a click, a chip again do nothing
  function submit() {
    if (running) {                        // the button says Stop
      var stopping = running;
      S.chat("POST", "messages/" + stopping + "/cancel", {}).then(function () {
        if (running === stopping) poll(stopping);
      });
      return;
    }
    if (sending) return;
    var q = input.value.trim();
    if (!q) return;
    var cmd = /^\s*\/(note|mynote)\b[ \t]*:?\s*/i.exec(q);     // "/note ..." (team), "/mynote ..." (me): saved, no LLM
    if (cmd) {
      var noteText = q.slice(cmd[0].length).trim(), scope = cmd[1].toLowerCase() === "mynote" ? "user" : "team";
      if (!noteText) { openNotes(); return; }
      send.disabled = true;
      sending = true;
      S.chat("POST", "notes", { text: noteText, scope: scope, source: "command" }).then(function (r) {
        send.disabled = false;
        sending = false;
        var said = r.error ? r.error : (scope === "team" ? "Note saved for the team" : "Note saved for you") +
          ": \u201c" + (r.note.title || "") + "\u201d (Notes, on the left)";
        box.appendChild(el("div", { class: "msg assistant notice" + (r.error ? " error" : "") }, [el("div", { class: "bubble", text: said })]));
        scrollDown();
        if (!r.error) input.value = "";
      }, function () { send.disabled = false; sending = false; });
      return;
    }
    send.disabled = true;
    sending = true;
    S.chat("POST", "ask", { question: q, conversation_id: current }).then(function (r) {
      send.disabled = false;
      sending = false;
      if (r.error) {
        box.appendChild(el("div", { class: "msg assistant error" }, [el("div", { class: "bubble", text: r.error })]));
        scrollDown();
        return;
      }
      input.value = "";
      if (current !== r.conversation_id) {
        current = r.conversation_id;
        remember(current);
        box.innerHTML = "";
        loadConversations(null).then(markList);
      }
      var qm = { id: -1, role: "user", content: q };
      box.appendChild(render(qm));
      box.appendChild(render({ id: r.message_id, role: "assistant", status: "pending", steps: [] }, qm));
      scrollDown();
      poll(r.message_id);
    }, function () { send.disabled = false; sending = false; });    // (0.11.0) an answer cut on the way: Send again
  }

  // ---------------------------------------------------------------- memory
  /* canEdit: Edit; canForget: Forget (0.11.0: a team's memory is forgotten by an AI Admin only, as the server allows) */
  function memoryItem(m, canEdit, canForget) {
    var text = el("span", { class: "memory-text", text: m.text });
    var li = el("li", {}, [text,
      el("span", { class: "muted", text: " \u00b7 " + m.kind + (m.category ? ", " + m.category : "") + (m.source === "chat" ? " \u00b7 learned from a chat" : "") })]);
    if (canEdit) {             /* (0.10.9.1) edited in place: the text as written, its kind */
      li.appendChild(el("button", { class: "link", type: "button", text: "Edit", onclick: function () {
        var box = el("textarea", { class: "memory-edit", rows: Math.min(12, Math.max(2, (m.text || "").split("\n").length + 1)) });
        box.value = m.text || "";
        var kind = el("select", {}, ["preference", "rule", "fact"].map(function (k) {
          return el("option", { value: k, text: k, selected: k === m.kind ? "selected" : null });
        }));
        var msg = el("span", { class: "result" });
        var form = el("div", { class: "memory-form" }, [box, kind,
          el("button", { type: "button", text: "Save", onclick: function () {
            S.chat("PUT", "memory/" + m.id, { text: box.value, kind: kind.value }).then(function (r) {
              if (r.error) { msg.textContent = r.error; msg.className = "result bad"; return; }
              loadMemory();
            });
          } }),
          el("button", { class: "link", type: "button", text: "Cancel", onclick: function () { loadMemory(); } }), msg]);
        li.innerHTML = "";
        li.appendChild(form);
        box.focus();
      } }));
    }
    if (canForget) {
      li.appendChild(S.sureButton("Forget", function () { S.chat("DELETE", "memory/" + m.id).then(loadMemory); }, {
        ask: "Forget this?", yes: "Forget", detail: m.scope === "team" ? "The team's agent no longer uses it." :
          "The agent no longer uses it in your answers." }));
    }
    return li;
  }
  function loadMemory() {
    S.chat("GET", "memory").then(function (d) {
      var mine = document.getElementById("memory-mine"), team = document.getElementById("memory-team"),
          prop = document.getElementById("memory-proposed");
      mine.innerHTML = ""; team.innerHTML = ""; prop.innerHTML = "";
      (d.mine || []).forEach(function (m) { mine.appendChild(memoryItem(m, true, true)); });
      (d.team || []).forEach(function (m) { team.appendChild(memoryItem(m, d.is_admin, d.is_admin && S.canDelete)); });
      (d.proposed || []).forEach(function (m) { prop.appendChild(memoryItem(m, true, true)); });
      if (!(d.mine || []).length) mine.appendChild(el("li", { class: "muted", text: "Nothing yet." }));
      if (!(d.team || []).length) team.appendChild(el("li", { class: "muted", text: "Nothing yet." }));
      document.getElementById("memory-proposed-box").hidden = !(d.proposed || []).length;
    });
  }
  document.getElementById("open-memory").addEventListener("click", function () {
    // (0.11.0) an editor's team memory is approved at once: no approval to wait for
    forWhom("memory-scope", S.canEdit ? "For the team" : "For the team (after an admin's approval)");
    document.getElementById("memory-drawer").hidden = false;
    loadMemory();
  });
  document.getElementById("memory-close").addEventListener("click", function () { document.getElementById("memory-drawer").hidden = true; });
  document.getElementById("memory-save").addEventListener("click", function () {
    var res = document.getElementById("memory-result"), text = document.getElementById("memory-text");
    var who = scopeOf(document.getElementById("memory-scope").value);
    S.chat("POST", "memory", { text: text.value, scope: who.scope, group_id: who.group_id }).then(function (r) {
      if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
      res.textContent = r.memory.status === "proposed" ? "saved: waiting for an admin's approval" : "remembered";
      res.className = "result good";
      text.value = "";
      loadMemory();
    });
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") { document.getElementById("memory-drawer").hidden = true; document.getElementById("notes-drawer").hidden = true; }
  });

  // ---------------------------------------------------------------- notes (0.7)
  var notes = { q: "", offset: 0, seq: 0, timer: null };
  function noteItem(n, admin) {
    var body = el("div", { class: "note-body" + ((n.text || "").length > 280 ? " folded" : ""), text: n.text || "" });
    body.addEventListener("click", function () { body.classList.remove("folded"); });
    var meta = [n.author, n.day, n.scope === "user" ? "for you only" : n.scope === "group" ? "group " + (n.group || "") : "team"];
    if ((n.tags || []).length) meta.push("#" + n.tags.join(" #"));
    if (n.pinned) meta.push("pinned");
    if (n.entry_id) meta.push("made a catalog entry");
    var li = el("li", { class: n.pinned ? "pinned" : "" }, [el("div", { class: "note-title", text: n.title || "Note" }),
      el("div", { class: "note-meta", text: meta.join(" \u00b7 ") }), body]);
    var acts = el("div", { class: "note-acts" });
    if (n.can_change) acts.appendChild(el("button", { type: "button", class: "linkish", text: "Edit", onclick: function () { editNote(li, n); } }));
    if (n.can_change && (n.mine || S.canDelete)) {      // (0.11.0) another's note: deleted by an AI Admin only (as the server)
      acts.appendChild(S.sureButton("Delete", function () { S.chat("DELETE", "notes/" + n.id).then(function () { loadNotes(true); }); }, {
        ask: "Delete the note \u201c" + (n.title || "Note") + "\u201d?", detail: "It cannot be restored." }));
    }
    if (admin && n.scope === "team") {
      acts.appendChild(el("button", { type: "button", class: "linkish", text: n.pinned ? "Unpin" : "Pin for everyone",
        onclick: function () { S.chat("POST", "notes/" + n.id, { pinned: !n.pinned }).then(function () { loadNotes(true); }); } }));
      if (!n.entry_id) acts.appendChild(el("button", { type: "button", class: "linkish", text: "Make a catalog entry",
        onclick: function () {
          S.chat("POST", "notes/" + n.id + "/promote", {}).then(function (r) {
            if (r.error) { acts.appendChild(el("span", { class: "result bad", text: r.error })); return; }
            loadNotes(true);
          });
        } }));
    }
    if (acts.childNodes.length) li.appendChild(acts);
    return li;
  }
  function editNote(li, n) {
    var title = el("input", { type: "text", maxlength: "300", "aria-label": "Title" });
    var text = el("textarea", { rows: "6", maxlength: "50000", "aria-label": "The note" });
    var tags = el("input", { type: "text", maxlength: "200", "aria-label": "Tags" });
    title.value = n.title || ""; text.value = n.text || ""; tags.value = (n.tags || []).join(", ");
    var res = el("span", { class: "result" });
    li.innerHTML = "";
    [title, text, tags].forEach(function (x) { li.appendChild(x); });
    li.appendChild(el("div", { class: "note-acts" }, [
      el("button", { type: "button", class: "btn primary", text: "Save", onclick: function () {
        S.chat("POST", "notes/" + n.id, { title: title.value, text: text.value, tags: tags.value }).then(function (r) {
          if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
          loadNotes(true);
        });
      } }),
      el("button", { type: "button", class: "btn", text: "Cancel", onclick: function () { loadNotes(true); } }), res]));
    text.focus();
  }
  function loadNotes(reset) {
    if (reset) notes.offset = 0;
    var seq = ++notes.seq, ul = document.getElementById("notes-list");
    var path = "notes?limit=20&offset=" + notes.offset + (notes.q ? "&q=" + encodeURIComponent(notes.q) : "");
    return S.chat("GET", path).then(function (d) {
      if (seq !== notes.seq) return;                       // an older search answering late
      if (reset) ul.innerHTML = "";
      (d.notes || []).forEach(function (n) { ul.appendChild(noteItem(n, d.is_admin)); });
      if (!ul.childNodes.length) ul.appendChild(el("li", { class: "muted", text: notes.q ? "No note with these words." : "No note yet." }));
      document.getElementById("notes-count").textContent = d.total ? "Notes (" + S.num(d.total) + ")" : "Notes";
      notes.offset = (d.offset || 0) + (d.notes || []).length;
      document.getElementById("notes-more").hidden = notes.offset >= (d.total || 0);
      if (d.catalog) {
        var cat = document.getElementById("notes-catalog");
        cat.innerHTML = "";
        d.catalog.forEach(function (e) {
          var b = el("div", { class: "note-body folded", text: e.text || "" });
          b.addEventListener("click", function () { b.classList.remove("folded"); });
          cat.appendChild(el("li", { class: "catalog" }, [el("div", { class: "note-title", text: e.title }),
            el("div", { class: "note-meta", text: (e.category || "catalog") + " \u00b7 " + S.when(e.updated_at) }), b]));
        });
        document.getElementById("notes-catalog-box").hidden = !d.catalog.length;
      }
    });
  }
  /* who a note or a memory may be for (0.9.6): yourself; everyone and your groups (teams) when your role shares */
  var sharing = null;
  function forWhom(selectId, teamLabel) {
    var sel = document.getElementById(selectId);
    function fill(d) {
      var keep = sel.value;
      sel.innerHTML = "";
      if (d.can_share) sel.appendChild(el("option", { value: "team", text: teamLabel }));
      (d.can_share ? d.groups || [] : []).forEach(function (g) {
        sel.appendChild(el("option", { value: "group:" + g.id, text: "For the group " + g.name }));
      });
      sel.appendChild(el("option", { value: "user", text: "For me only" }));
      if (keep && Array.prototype.some.call(sel.options, function (o) { return o.value === keep; })) sel.value = keep;
    }
    if (!sharing && !S.canShare) sharing = { can_share: false, groups: [] };   // for yourself only: nothing to ask
    if (sharing) { fill(sharing); return; }
    // (refused: the role does not share, an AI Viewer: for yourself only)
    S.chat("GET", "sharing").then(function (d) { sharing = d.error ? { can_share: false, groups: [] } : d; fill(sharing); });
  }
  function scopeOf(value) {        // "group:12" -> {scope: "group", group_id: 12}
    return value && value.indexOf("group:") === 0 ? { scope: "group", group_id: +value.slice(6) } : { scope: value };
  }
  function openNotes() {
    forWhom("note-scope", "For the team");
    document.getElementById("notes-drawer").hidden = false;
    loadNotes(true);
    document.getElementById("note-text").focus();
  }
  function saveNote() {
    var res = document.getElementById("note-result"), text = document.getElementById("note-text");
    var fields = ["note-title", "note-tags", "note-day"].map(function (id) { return document.getElementById(id); });
    var who = scopeOf(document.getElementById("note-scope").value);
    S.chat("POST", "notes", { text: text.value, title: fields[0].value, tags: fields[1].value, meeting_on: fields[2].value || null,
                              scope: who.scope, group_id: who.group_id }).then(function (r) {
      if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
      res.textContent = r.note.scope === "team" ? "saved for the team" : r.note.scope === "group" ?
        "saved for the group " + (r.note.group || "") : "saved for you";
      res.className = "result good";
      text.value = "";
      fields.forEach(function (f) { f.value = ""; });
      loadNotes(true);
    });
  }
  document.getElementById("open-notes").addEventListener("click", openNotes);
  document.getElementById("notes-close").addEventListener("click", function () { document.getElementById("notes-drawer").hidden = true; });
  document.getElementById("note-save").addEventListener("click", saveNote);
  document.getElementById("note-text").addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); saveNote(); }   // Ctrl+Enter saves
  });
  document.getElementById("notes-more").addEventListener("click", function () { loadNotes(false); });
  document.getElementById("notes-search").addEventListener("input", function () {
    clearTimeout(notes.timer);
    var v = this.value.trim();
    notes.timer = setTimeout(function () { notes.q = v; loadNotes(true); }, 250);
  });

  // ---------------------------------------------------------------- (0.13.0) the daily reports
  function reportItem(r) {
    var said = [r.when, (r.boards || []).length ? r.boards.join(", ") : "the production dashboards"];
    if (r.email) said.push("e-mail to " + r.email);
    if (!r.enabled) said.push("paused");
    var last = !r.last_at ? "Not made yet." : "Last: " + S.when(r.last_at) + (r.last_status === "error" ? " · failed" :
      r.last_status === "running" ? " · being made" : r.last_seconds ? " · made in " + Math.round(r.last_seconds) + " s" : "");
    var acts = el("div", { class: "note-acts" });
    function act(text, run) { acts.appendChild(el("button", { type: "button", class: "linkish", text: text, onclick: run })); }
    act("Run now", function () {
      this.disabled = true;
      S.chat("POST", "reports/" + r.id + "/run", {}).then(function (a) {
        if (a.error) { loadReports(a.error); return; }
        document.getElementById("reports-drawer").hidden = true;
        loadConversations(a.conversation_id);
      });
    });
    if (r.conversation_id) act("Open", function () { document.getElementById("reports-drawer").hidden = true; open(r.conversation_id); });
    act(r.enabled ? "Pause" : "Resume", function () { S.chat("POST", "reports/" + r.id, { enabled: !r.enabled }).then(function () { loadReports(); }); });
    acts.appendChild(S.sureButton("Delete", function () { S.chat("DELETE", "reports/" + r.id).then(function () { loadReports(); }); },
      { ask: "Delete this report?", detail: "The reports already made stay in their conversation." }));
    return el("li", {}, [el("div", { class: "note-title", text: r.title }), el("div", { class: "note-meta", text: said.join(" · ") }),
      el("div", { class: "note-meta", text: last }), r.last_error ? el("div", { class: "result bad", text: r.last_error }) : null, acts]);
  }
  function loadReports(error) {
    var res = document.getElementById("report-result");
    res.textContent = error || ""; res.className = error ? "result bad" : "result";
    S.chat("GET", "reports").then(function (d) {
      var ul = document.getElementById("reports-list"), warn = document.getElementById("reports-warning");
      ul.innerHTML = "";
      (d.reports || []).forEach(function (r) { ul.appendChild(reportItem(r)); });
      if (!(d.reports || []).length) ul.appendChild(el("li", { class: "muted", text: "No report yet." }));
      document.getElementById("report-email-box").hidden = !d.can_email;
      warn.hidden = d.enabled !== false && d.running;
      warn.textContent = d.enabled === false ? "The daily reports are off (setting reports.enabled)." :
        "No scheduler has looked for the reports lately: an administrator must start Celery beat or a worker. Until then, use Run now.";
    });
  }
  if (document.getElementById("open-reports")) {
    // the page stays open while people talk: the production dashboards are kept ready for the next question
    var readyAt = Date.now();
    var keepReady = function () {
      if (document.visibilityState !== "visible" || Date.now() - readyAt < 235000) return;
      readyAt = Date.now();
      S.chat("POST", "prepare", {}).catch(function () { /* the next question reads them itself */ });
    };
    setInterval(keepReady, 30000);
    document.addEventListener("visibilitychange", keepReady);
    var reportsBox = document.getElementById("reports-drawer");
    document.getElementById("open-reports").addEventListener("click", function () { reportsBox.hidden = false; loadReports(); });
    document.getElementById("reports-close").addEventListener("click", function () { reportsBox.hidden = true; });
    document.addEventListener("keydown", function (ev) { if (ev.key === "Escape") reportsBox.hidden = true; });
    document.getElementById("report-add").addEventListener("click", function () {
      S.chat("POST", "reports", { time: document.getElementById("report-time").value, email: document.getElementById("report-email").checked,
        days: document.getElementById("report-weekdays").checked ? [0, 1, 2, 3, 4] : [] }).then(function (r) { loadReports(r.error); });
    });
  }

  form.addEventListener("submit", function (ev) { ev.preventDefault(); submit(); });
  input.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing && !running) { ev.preventDefault(); submit(); }
  });
  document.getElementById("new-chat").addEventListener("click", welcome);
  // a question written by another page (the Map): in the box, sent by the user
  function askedElsewhere() {
    var m = /^#ask=(.+)$/.exec(window.location.hash);
    if (!m) return;
    try { input.value = decodeURIComponent(m[1]).slice(0, 8000); } catch (e) { return; }
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
    input.focus();
  }
  setTimeout(askedElsewhere, 0);

  // in the panel docked on Superset's pages: the conversations behind a button; Superset's pages
  // open in the main page (base target _top), other sites in a new tab
  // (0.14.0: on a phone too)
  var convs = document.querySelector(".convs"), toggle = document.getElementById("toggle-convs");
  var fold = function (open) { convs.classList.toggle("open", open); toggle.setAttribute("aria-expanded", open ? "true" : "false"); };
  toggle.addEventListener("click", function () { fold(!convs.classList.contains("open")); });
  list.addEventListener("click", function (ev) { if (ev.target.closest("a")) fold(false); });
  found.addEventListener("click", function (ev) { if (ev.target.closest("a")) fold(false); });
  search.addEventListener("input", function () { if (search.value.trim()) fold(true); });
  document.getElementById("new-chat").addEventListener("click", function () { fold(false); });
  if (window.innerWidth <= 760) input.placeholder = "Ask: how is production?";
  if (document.body.dataset.embed === "yes") {
    input.placeholder = "Ask about your data (Enter: send, Shift+Enter: new line)";
    document.addEventListener("click", function (ev) {
      var a = ev.target.closest && ev.target.closest("a[href]");
      if (!a || a.target || a.hasAttribute("download")) return;
      var url;
      try { url = new URL(a.getAttribute("href"), location.href); } catch (e) { return; }
      if (url.origin !== location.origin) a.target = "_blank";
    }, true);
  }
  var stuck = unfinished(), last = remembered();
  opening(null);
  if (stuck && stuck === last) {
    remember(null);
    loadConversations(undefined).then(function () { reopenNote(stuck); });
  } else {
    loadConversations(last || undefined);
  }
})();
