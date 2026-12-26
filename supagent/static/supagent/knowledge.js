/* supagent data dictionary: what the team gives the chat. The catalog, the documents and sites, the dashboards it looks
   at, the notes; for admins with their actions, for the others read only. A save answers at once; the search follows in
   the background: the line next to the tabs says when it is up to date. */
(function () {
  "use strict";
  var S = window.supagent, el = S.el, D = S.dictionary;
  var $ = function (id) { return document.getElementById(id); };
  var admin = S.canEdit, canDelete = S.canDelete;   // an editor writes; deleting is an admin's (0.9.6)
  if (!D) return;

  var READ_AFTER = "This document is being read now: it is read again with your change when that reading ends.";
  function result(node, r, good) {
    node.textContent = r && r.error ? r.error : good;
    node.className = "result " + (r && r.error ? "bad" : "good");
  }
  function badge(text, cls) { return el("span", { class: "badge" + (cls ? " " + cls : ""), text: text }); }
  /* what cannot be undone: confirmed in a small card next to the button (common.js) */
  function sureButton(label, fn, ask, detail, yes) {
    return S.sureButton(label, fn, { ask: ask || label + "?", detail: detail, yes: yes || label });
  }
  // ------------------------------------------------------------------ the search after a save
  var applyBox = $("apply-state"), applyTimer = null, applyUntil = 0;
  function applyShow(cls, text) {
    applyBox.hidden = false;
    applyBox.className = "apply-state " + cls;
    applyBox.textContent = text;
  }
  function pollApply() {
    S.admin("GET", "apply").then(function (st) {
      clearTimeout(applyTimer);
      if (st.error && st._status) { applyBox.hidden = true; return; }
      if (st.pending && !st.stale && Date.now() < applyUntil) {
        applyShow("busy", "Saved · updating the search…");
        applyTimer = setTimeout(pollApply, 1000);
        return;
      }
      if (st.pending) {
        applyShow("warn", "Still updating the search; if the server restarted, the hourly indexing catches up");
        return;
      }
      if (st.error) {
        applyShow("warn", "Saved, but the search was not updated (" + st.error + "); the hourly indexing catches up");
        return;
      }
      applyShow("ok", "Saved · the search is up to date");
      applyTimer = setTimeout(function () { applyBox.hidden = true; }, 6000);
    });
  }
  function saved() {
    if (!admin) return;
    applyUntil = Date.now() + 120000;
    applyShow("busy", "Saved · updating the search…");
    clearTimeout(applyTimer);
    applyTimer = setTimeout(pollApply, 600);
  }
  D.saved = saved;
  if (admin) {
    S.admin("GET", "apply").then(function (st) { if (st.pending && !st.error) { applyUntil = Date.now() + 120000; pollApply(); } });
  }

  // ------------------------------------------------------------------ Catalog
  var cat = { entries: [], classifications: {}, current: null, loaded: false };
  function catLoad(keep) {
    if (!admin) {
      return S.dict("GET", "knowledge").then(function (d) {
        cat.entries = (d.entries || []).map(function (e, i) {
          return { id: e.id || -1 - i, title: e.title, classification: e.classification, category: e.category, enabled: true,
                   updated_at: e.updated_at, updated_by: e.by, content: e.content, agent: e.by === "agent" };
        });
        catFilters(Object.keys(cat.entries.reduce(function (o, e) { o[e.classification] = 1; return o; }, {})),
                   Object.keys(cat.entries.reduce(function (o, e) { if (e.category) o[e.category] = 1; return o; }, {})));
        catRender();
      });
    }
    return S.admin("GET", "entries").then(function (d) {
      cat.entries = d.entries || [];
      cat.classifications = d.classifications || {};
      var ec = $("e-class"), dl = $("e-categories"), ve = ec.value;
      if (!ec.options.length) {          // built once: rebuilding it would reset an open editor's classification
        Object.keys(cat.classifications).forEach(function (k) { ec.appendChild(el("option", { value: k, text: k })); });
      } else if (ve) {
        ec.value = ve;
      }
      dl.innerHTML = "";
      (d.categories || []).forEach(function (c) { dl.appendChild(el("option", { value: c })); });
      catFilters(Object.keys(cat.classifications), d.categories || []);
      var w = $("cat-warnings");
      w.innerHTML = "";
      (d.errors || []).forEach(function (e) { w.appendChild(el("div", { class: "warn", text: "Skipped (invalid): “" + e.entry + "” — " + e.error })); });
      (d.conflicts || []).forEach(function (c) { w.appendChild(el("div", { class: "warn", text: "Defined twice: " + c.kind + " " + c.name + " in “" + c.entries.join("” and “") + "”; the most recent change is used (“" + c.kept + "”)" })); });
      catRender();
      if (keep && cat.current) { var e = cat.entries.filter(function (x) { return x.id === cat.current.id; })[0]; if (e) catOpen(e); }
    });
  }
  function catFilters(classes, categories) {
    var sc = $("cat-class"), sg = $("cat-category"), vc = sc.value, vg = sg.value;
    sc.innerHTML = '<option value="">All classifications</option>';
    classes.forEach(function (k) { sc.appendChild(el("option", { value: k, text: k })); });
    sg.innerHTML = '<option value="">All categories</option>';
    categories.forEach(function (c) { sg.appendChild(el("option", { value: c, text: c })); });
    sc.value = vc; sg.value = vg;
  }
  function catRender() {
    var tb = $("cat-list").querySelector("tbody"), c = $("cat-class").value, g = $("cat-category").value, q = $("cat-q").value.trim().toLowerCase();
    var a = $("cat-author").value;
    tb.innerHTML = "";
    var rows = cat.entries.filter(function (e) {
      return (!c || e.classification === c) && (!g || e.category === g) &&
        (!a || (a === "agent") === !!e.agent) &&
        (!q || (e.title + " " + (e.content || "")).toLowerCase().indexOf(q) >= 0);
    });
    rows.forEach(function (e) {
      var title = el("td", { text: e.title + " " });
      if (e.agent) title.appendChild(el("span", { class: "badge agent", text: "agent", title: "Written by the agent" }));
      else if (e.origin) title.appendChild(el("span", { class: "badge", text: "learned, taken over", title: "Learned by the agent, then changed by a person: the agent no longer changes it" }));
      var open = function () { catOpen(e); };
      tb.appendChild(el("tr", { class: "link", tabindex: "0", onclick: open, onkeydown: function (ev) { if (ev.key === "Enter") open(); } }, [
        title, el("td", {}, [badge(e.classification)]),
        el("td", { text: e.category || "" }),
        el("td", {}, [admin && !cat.classifications[e.classification] ? badge("not used", "off") : e.enabled ? badge("enabled", "ok") : badge("disabled", "off")]),
        el("td", { class: "muted when", text: S.when(e.updated_at) + (e.updated_by ? " · " + e.updated_by : "") + (e.version ? " · v" + e.version : "") })
      ]));
    });
    if (!rows.length) tb.appendChild(D.emptyRow(5, cat.entries.length ? "No entry matches." : admin ? "No entry yet: add one, or import a catalog (YAML)." : "No catalog entry yet."));
  }
  function catHelp() { $("e-help").textContent = cat.classifications[$("e-class").value] || ""; }
  function evidenceText(e) {
    var v = e.evidence || {}, why;
    if (v.source === "answers") {
      why = "the same calculation in " + v.confirmed + " answer" + (v.confirmed > 1 ? "s" : "") + " confirmed as helpful (used " +
        v.uses + " time" + (v.uses > 1 ? "s" : "") + ")" + (v.database ? ", on database " + v.database : "") +
        (v.messages && v.messages.length ? "; answers #" + v.messages.slice(-5).join(", #") : "");
    } else if (v.source === "team memory") {
      why = "a team " + (e.classification === "rule" ? "rule" : "fact") + " approved by " + (v.approved_by || "an admin");
    } else if (v.source === "document") {
      why = v.terms + " definition" + (v.terms > 1 ? "s" : "") + " quoted word for word from “" + (v.title || v.url || "a document") + "”";
    } else {
      why = "its evidence";
    }
    return (e.agent ? "Written by the agent from " + why + ". Edit and save it to take it over (the agent will not change it any more); delete it and the agent will not write it again."
                    : "Learned by the agent from " + why + ", then changed by " + (e.updated_by || "a person") + ": the agent no longer changes it.");
  }
  function catOpen(e) {
    if (!admin) {
      D.textDrawer(e.title, e.classification + (e.category ? " · " + e.category : "") + " · by " + (e.updated_by || "?"), e.content);
      return;
    }
    cat.current = e;
    $("entry-title-h").textContent = e ? e.title : "New entry";
    $("e-title").value = e ? e.title : "";
    $("e-class").value = e ? e.classification : "rule";
    $("e-category").value = e ? (e.category || "") : "";
    $("e-fmt").value = e ? (e.fmt || "yaml") : "text";
    $("e-enabled").checked = e ? e.enabled : true;
    $("e-content").value = e ? (e.content || "") : "";
    $("e-result").textContent = ""; $("e-result").className = "result";
    $("e-delete").hidden = !e || !canDelete;
    $("e-history-box").hidden = !e; $("e-history").innerHTML = ""; $("e-history-box").open = false;
    $("e-evidence").hidden = !(e && e.origin);
    $("e-evidence").textContent = e && e.origin ? evidenceText(e) : "";
    catHelp();
    $("entry-drawer").hidden = false;
    $("e-title").focus();
  }
  function catHistory() {
    if (!cat.current) return;
    S.admin("GET", "entries/" + cat.current.id + "/history").then(function (d) {
      var box = $("e-history"); box.innerHTML = "";
      (d.versions || []).forEach(function (v) {
        var pre = el("pre", { text: v.content, hidden: true });
        box.appendChild(el("div", { class: "version" }, [
          el("div", {}, [el("strong", { text: "v" + v.version }), document.createTextNode(" · " + S.when(v.changed_at) + " · " + (v.changed_by || "") + (v.deleted ? " · deleted" : "") + (v.enabled === false ? " · disabled" : "") + " "),
            el("button", { type: "button", class: "linkish", text: "view", onclick: function () { pre.hidden = !pre.hidden; } }),
            v.deleted || v.version === cat.current.version ? null : el("button", { type: "button", class: "linkish", text: "restore this version", onclick: function () {
              S.admin("POST", "entries/" + cat.current.id + "/restore", { version: v.version }).then(function (r) {
                if (r.error) { $("e-result").textContent = r.error; $("e-result").className = "result bad"; return; }
                cat.current = r.entry; saved(); catLoad(true);
              });
            } })]), pre]));
      });
    });
  }
  D.openEntry = function (id) {
    var find = function () { return cat.entries.filter(function (x) { return x.id === id; })[0]; };
    var e = find();
    if (e) { catOpen(e); return; }
    catLoad(false).then(function () { var x = find(); if (x) catOpen(x); });
  };

  if (admin) {
    $("cat-export").href = document.body.dataset.adminApi + "catalog/export";
    $("e-history-box").addEventListener("toggle", function () { if ($("e-history-box").open) catHistory(); });
    $("e-class").addEventListener("change", function () {
      catHelp();
      if (!cat.current) $("e-fmt").value = ["rule", "guide", "formula"].indexOf($("e-class").value) >= 0 ? "text" : "yaml";
    });
    $("e-save").addEventListener("click", function () {
      var body = { title: $("e-title").value, classification: $("e-class").value, category: $("e-category").value,
                   fmt: $("e-fmt").value, enabled: $("e-enabled").checked, content: $("e-content").value };
      if (cat.current) body.version = cat.current.version;
      var res = $("e-result"), btn = $("e-save");
      btn.disabled = true;
      res.textContent = "saving…"; res.className = "result";
      S.admin(cat.current ? "PUT" : "POST", cat.current ? "entries/" + cat.current.id : "entries", body).then(function (r) {
        btn.disabled = false;
        if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
        cat.current = r.entry;
        res.textContent = "saved (v" + r.entry.version + ")" + (r.applied && r.applied.curated ? ", applied to " + r.applied.curated + " objects" : "");
        res.className = "result good";
        $("entry-title-h").textContent = r.entry.title; $("e-delete").hidden = !canDelete; $("e-history-box").hidden = false;
        saved();
        catLoad(false);
      });
    });
    $("e-delete").addEventListener("click", function () {
      if (!cat.current) return;
      S.confirm($("e-delete"), "Delete \u201c" + cat.current.title + "\u201d?", { detail: "The chat no longer uses it. " +
          "It can be restored from its history (Export YAML keeps a copy too)." }).then(function (ok) {
        if (!ok) return;
        S.admin("DELETE", "entries/" + cat.current.id + "?version=" + cat.current.version).then(function (r) {
          if (r.error) { $("e-result").textContent = r.error; $("e-result").className = "result bad"; return; }
          $("entry-drawer").hidden = true; cat.current = null; saved(); catLoad(false);
        });
      });
    });
    $("entry-close").addEventListener("click", function () { $("entry-drawer").hidden = true; });
    $("cat-new").addEventListener("click", function () { catOpen(null); });
    $("cat-import").addEventListener("click", function () { $("import-result").textContent = ""; $("import-drawer").hidden = false; });
    $("import-close").addEventListener("click", function () { $("import-drawer").hidden = true; });
    $("import-go").addEventListener("click", function () {
      var res = $("import-result"), btn = $("import-go");
      btn.disabled = true;
      res.textContent = "importing…"; res.className = "result";
      S.admin("POST", "catalog", { content: $("import-text").value, mode: $("import-replace").checked ? "replace" : "merge" }).then(function (r) {
        btn.disabled = false;
        if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
        var i = r.imported || {};
        res.textContent = "added " + (i.added || 0) + ", updated " + (i.updated || 0) + ", unchanged " + (i.unchanged || 0) +
                          (i.deleted ? ", deleted " + i.deleted : "") + " entries";
        res.className = "result good";
        saved();
        catLoad(false);
      });
    });
  }
  ["cat-class", "cat-category", "cat-author"].forEach(function (id) { $(id).addEventListener("change", catRender); });
  $("cat-q").addEventListener("input", catRender);

  // ------------------------------------------------------------------ Documents and sites
  /* (0.10.12) a document's number of pages: a wiki of thousands is sent with its number, not its list */
  function pageCount(x) { return x.page_count !== undefined && x.page_count !== null ? x.page_count : (x.pages || []).length; }
  var READS = { web: "web page or site", confluence: "Confluence wiki", bitbucket: "Bitbucket repository", upload: "uploaded file" };
  var SIGNIN = { bearer: "token (Bearer)", basic: "user and password or token", header: "token in a header" };
  function inSearch(x) {
    if (x.pieces) return S.num(x.pieces) + " piece" + (x.pieces === 1 ? "" : "s");
    return x.status === "ok" ? "not yet" : "";
  }
  /* the sign-in fields: shown for the kind chosen (a user for basic, a header's name for header) */
  function signInFields(box, auth) {
    auth = auth || {};
    var type = el("select", { "aria-label": "Sign-in" }, [["", "None (a public site)"], ["bearer", "Token (Bearer)"],
      ["basic", "User and password or app token (Basic)"], ["header", "Token in a header of its own"]].map(function (o) {
        return el("option", { value: o[0], text: o[1], selected: (auth.type || "") === o[0] ? "selected" : null }); }));
    var user = el("input", { type: "text", "aria-label": "User", placeholder: "user", autocomplete: "off" });
    user.value = auth.user || "";
    var header = el("input", { type: "text", "aria-label": "Header name", placeholder: "header, e.g. Private-Token", autocomplete: "off" });
    header.value = auth.header || "";
    var secret = el("input", { type: "password", "aria-label": "Token or password", autocomplete: "new-password",
      placeholder: auth.secret_set ? "set: leave empty to keep it" : "token or password" });
    var sync = function () {
      user.hidden = type.value !== "basic";
      header.hidden = type.value !== "header";
      secret.hidden = !type.value;
    };
    type.addEventListener("change", sync);
    sync();
    [type, user, header, secret].forEach(function (x) { box.appendChild(x); });
    return function () {
      var out = { auth: { type: type.value, user: user.value, header: header.value } };
      if (secret.value) out.secret = secret.value;
      return out;
    };
  }
  var onePage = false;
  function docEditor(x, row) {
    var cell = el("td", { colspan: "8" }), rowEd = el("tr", { class: "editing" }, [cell]);
    var cat = el("input", { type: "text", "aria-label": "Category", placeholder: "category" }); cat.value = x.category || "";
    var pages = el("input", { type: "number", min: "1", max: "50000", "aria-label": "Pages or files at most" }); pages.value = x.max_pages || 1;
    var days = el("input", { type: "number", min: "1", "aria-label": "Read again every (days)" }); days.value = x.refresh_days || 7;
    var reader = el("select", { "aria-label": "Read as" }, [["", "detected (" + (READS[x.reads_as] || x.reads_as) + ")"],
      ["web", READS.web], ["confluence", READS.confluence], ["bitbucket", READS.bitbucket]].map(function (o) {
        return el("option", { value: o[0], text: o[1], selected: (x.reader || "") === o[0] ? "selected" : null }); }));
    var auth = el("span", { class: "signin" });
    var signIn = x.kind === "url" ? signInFields(auth, x.auth) : null;
    var a0 = x.auth || {};
    var tls = el("select", { "aria-label": "The site's certificate" }, [["", "certificate: as in Settings"], ["yes", "certificate checked"],
      ["no", "certificate not checked"]].map(function (o) {
        var cur = a0.verify_tls === true ? "yes" : a0.verify_tls === false ? "no" : "";
        return el("option", { value: o[0], text: o[1], selected: cur === o[0] ? "selected" : null }); }));
    var ca = el("input", { type: "text", "aria-label": "CA file on the server", placeholder: "CA file on the server (optional)", autocomplete: "off" });
    ca.value = a0.ca_bundle || "";
    var files = el("select", { "aria-label": "A repository: read" }, [["docs", "repository: documentation and text files"],
      ["code", "repository: all the code too (secrets masked)"]].map(function (o) {
        return el("option", { value: o[0], text: o[1], selected: (a0.files || "code") === o[0] ? "selected" : null }); }));
    files.hidden = !(x.reads_as === "bitbucket" || x.reader === "bitbucket");
    reader.addEventListener("change", function () { files.hidden = !(reader.value === "bitbucket" || (!reader.value && x.reads_as === "bitbucket")); });
    var res = el("span", { class: "result" });
    var save = el("button", { type: "button", class: "btn small primary", text: "Save", onclick: function () {
      var body = { category: cat.value };
      if (x.kind === "url") {
        if (!onePage) body.max_pages = +pages.value;
        body.refresh_days = +days.value; body.reader = reader.value;
        Object.assign(body, signIn());
        body.verify_tls = tls.value === "" ? null : tls.value === "yes";
        body.ca_bundle = ca.value; body.files = files.value;
      }
      save.disabled = true;
      S.admin("POST", "docs/" + x.id, body).then(function (r) {
        save.disabled = false;
        // (0.11.9) being read now: the change is read right after that reading (the answer says so)
        result(res, r, r.read_after_current ? READ_AFTER : x.kind === "url" ? "saved: reading it again" : "saved");
        if (r.error) return;
        saved();
        // (0.11.9) read after the current reading: the list not reloaded, so the notice stays (reloaded when wanted)
        if (!r.read_after_current) setTimeout(docsLoad, x.kind === "url" ? 2500 : 300);
      });
    } });
    cell.appendChild(el("div", { class: "doc-edit" }, [
      el("div", { class: "nm muted", text: x.url || x.title || "" }),
      el("div", { class: "filters" }, x.kind === "url" ? [cat, onePage ? null : el("label", { class: "inline" }, ["Pages ", pages]),
        el("label", { class: "inline" }, ["Every ", days, " days"]), reader] : [cat]),
      x.kind === "url" ? el("div", { class: "filters" }, [el("span", { class: "muted", text: "Sign-in:" }), auth]) : null,
      x.kind === "url" ? el("div", { class: "filters" }, [tls, ca, files]) : null,
      x.kind === "url" ? el("p", { class: "muted small-note", text: "The token is kept encrypted and sent only to this site; " +
        "what it reads becomes searchable by everyone who can open the Data dictionary." }) : null,
      el("div", { class: "actions" }, [save, el("button", { type: "button", class: "btn small", text: "Cancel",
        onclick: function () { rowEd.replaceWith(row); } }), res])]));
    row.replaceWith(rowEd);
  }
  /* (0.10.7) the pages of a document, under its row: each page read (its title, address, size, links), the pages
     not read and why, and the limit reached with pages left unread */
  var PAGE_ROWS = 500;                              /* (0.11.0) rows drawn at a time: 50,000 at once froze the page */
  function docPages(x, row, btn) {
    var open = row.nextSibling && row.nextSibling.className === "doc-pages" ? row.nextSibling : null;
    if (open) { open.remove(); btn.textContent = "Pages"; return; }
    var cell = el("td", { colspan: "8" }, [el("div", { class: "muted", text: "Reading the list of pages…" })]);
    var box = el("tr", { class: "doc-pages" }, [cell]);
    row.after(box); btn.textContent = "Hide pages";
    var shown = null;                               /* (0.10.9.2) the list as last shown */
    var view = null;                                /* (0.11.0) the rows drawn: a removal takes only its rows away */
    var read = function () { return S.admin("GET", "docs/" + x.id + "/pages").then(render); };
    /* (0.10.9.1) a page removed by an admin: not read again, its text, its search pieces and what was learned from
       it deleted at once; given back from the list of the removed pages */
    var removeBtn = function (p, tr) {
      var b = el("button", { type: "button", class: "linkish", text: "Remove", title: "Not read again; its text, its search pieces and what was learned from it deleted" });
      b.addEventListener("click", function () {
        var td = b.parentNode, res = el("span", { class: "result", role: "status" });
        var yes = el("button", { type: "button", class: "btn small danger", text: "Remove it" });
        var no = el("button", { type: "button", class: "btn small", text: "Cancel" });
        td.innerHTML = "";
        td.appendChild(el("div", { class: "doc-page-confirm" }, [el("span", { text: "Remove this page from the document? " }), yes, no, res]));
        no.addEventListener("click", function () { td.innerHTML = ""; td.appendChild(removeBtn(p, tr)); });
        yes.addEventListener("click", function () {
          yes.disabled = no.disabled = true;
          S.admin("POST", "docs/" + x.id + "/pages/remove", { page_id: p.page_id || "", path: p.path || "", url: p.url || "" }).then(function (r) {
            if (!r || r.error) { res.textContent = (r && r.error) || "not removed"; res.className = "result bad"; yes.disabled = no.disabled = false; return; }
            /* (0.10.9.2) the list changed in place (never read again from the server, the place kept); (0.11.0) its row
               only: the list is not drawn again (50,000 pages took seconds at each removal) */
            if (view) view.drop([p], [{ key: r.removed, title: r.title || p.title || "", url: p.url || "" }]);
            else read();
          });
        });
      });
      return b;
    };
    /* (0.10.11.1) several pages removed at once: a filter (title, address, space), "all shown", Remove picked;
       (0.11.0) "all shown" picks the rows drawn: the first ones that match (Show more draws the next ones) */
    var bulkBar = function (v) {
      var filter = el("input", { type: "search", placeholder: "Filter the pages (title, address, space)", "aria-label": "Filter the pages" });
      var all = el("input", { type: "checkbox", "aria-label": "Pick every page shown" });
      var go = el("button", { type: "button", class: "btn small danger", text: "Remove picked pages" });
      var res = el("span", { class: "result", role: "status" });
      var bar = el("div", { class: "doc-pages-bulk" }, [el("label", {}, [all, document.createTextNode(" all shown ")]), filter, go, res]);
      var picked = function () { return v.rows.filter(function (r) { return r.box && r.box.checked; }); };
      var count = function () {
        var n = picked().length;
        go.disabled = !n;
        go.textContent = n ? "Remove " + S.num(n) + " picked page" + (n === 1 ? "" : "s") : "Remove picked pages";
      };
      v.count = count;                              // a row's box, made when the row is first drawn, calls it
      filter.addEventListener("input", function () {
        v.filter = filter.value.trim().toLowerCase();
        v.limit = PAGE_ROWS;
        all.checked = false;
        v.paint();
      });
      all.addEventListener("change", function () {
        v.drawn().forEach(function (r) { r.box.checked = all.checked; });
        count();
      });
      go.addEventListener("click", function () {
        var chosen = picked();
        if (!chosen.length) return;
        var yes = el("button", { type: "button", class: "btn small danger", text: "Remove " + S.num(chosen.length) });
        var no = el("button", { type: "button", class: "btn small", text: "Cancel" });
        var ask = el("span", { class: "doc-page-confirm" }, [el("span", { text: "Remove " + S.num(chosen.length) + " page" +
          (chosen.length === 1 ? "" : "s") + " from the document (not read again; their text, search pieces and what was learned from them deleted)? " }), yes, no]);
        go.replaceWith(ask);
        no.addEventListener("click", function () { ask.replaceWith(go); });
        yes.addEventListener("click", function () {
          yes.disabled = no.disabled = true;
          res.textContent = "Removing…"; res.className = "result";
          S.admin("POST", "docs/" + x.id + "/pages/remove", { pages: chosen.map(function (r) {
            return { page_id: r.p.page_id || "", path: r.p.path || "", url: r.p.url || "" }; }) }).then(function (r) {
            ask.replaceWith(go);
            if (!r || r.error || !(r.removed || []).length) {
              res.textContent = (r && r.error) || "not removed"; res.className = "result bad"; return;
            }
            res.textContent = S.num(r.removed.length) + " removed"; res.className = "result good";
            all.checked = false;
            if (view) view.drop(chosen.map(function (c) { return c.p; }), r.removed.map(function (k) {
              return { key: k.key, title: k.title || "", url: k.url || "" }; }));
            else read();
          });
        });
      });
      count();
      return bar;
    };
    function render(d) {
      cell.innerHTML = "";
      view = null;
      if (d.error) { cell.appendChild(el("div", { class: "result bad", text: d.error })); return; }
      shown = d;
      shown.pages = d.pages || [];
      shown.excluded = d.excluded || [];
      var last = d.last_reading || {}, can = !!d.can_remove;
      var head = el("div", { class: "doc-pages-head" });
      var sayHead = function () {
        var pages = shown.pages, gone = shown.excluded;
        var said = S.num(pages.length) + " page" + (pages.length === 1 ? "" : "s") + " read";
        if (last.not_read) said += " · " + S.num(last.not_read) + " not read (listed below)";
        if (gone.length) said += " · " + S.num(gone.length) + " removed";
        if (last.at) said += " · last read " + S.when(last.at);
        head.textContent = said;
      };
      sayHead();
      cell.appendChild(head);
      if (last.limit_reached) {
        cell.appendChild(el("div", { class: "result warn", text: "The limit of " + S.num(d.max_pages) + " pages was reached" +
          (last.left ? ": at least " + S.num(last.left) + " more linked page" + (last.left === 1 ? " was" : "s were") + " not read" : "") +
          ". Raise “Pages” (Edit) to read more of the site." }));
      }
      var heads = (can ? [""] : []).concat(["Page", "Space", "Size", "Links", "Images"]).concat(can ? [""] : []);
      var table = el("table", { class: "grid compact" }, [el("thead", {}, [el("tr", {}, heads.map(function (h) {
        return el("th", { text: h }); }))])]);
      var tb = el("tbody", {});
      /* (0.11.0) every page has its line in `rows` (what it is searched by); its row in the table is made when it is
         first drawn: the first PAGE_ROWS that match the filter, Show more for the next ones */
      var v = view = { filter: "", limit: PAGE_ROWS, count: function () {}, rows: shown.pages.map(function (p) {
        return { p: p, text: [p.title, p.path, p.url, p.space].filter(Boolean).join(" ").toLowerCase() };   // (0.10.11.1)
      }) };
      var make = function (r) {
        if (r.tr) return r.tr;
        var p = r.p;
        var name = p.url ? el("a", { href: p.url, target: "_blank", rel: "noopener", text: p.title || p.path || p.url }) :
          el("span", { text: p.title || p.path || "" });
        var tr = el("tr", {}, [el("td", {}, [name, p.url ? el("div", { class: "muted nm", text: p.url }) : null]),
          el("td", { text: p.space || "" }), el("td", { class: "num", text: S.bytes(p.chars || 0) }),
          el("td", { class: "num", text: p.links ? S.num(p.links) : "" }), el("td", { class: "num", text: p.images ? S.num(p.images) : "" })]);
        if (can) {
          var pick = el("input", { type: "checkbox", "aria-label": "Pick this page" });
          pick.addEventListener("change", function () { v.count(); });
          tr.insertBefore(el("td", {}, [pick]), tr.firstChild);
          tr.appendChild(el("td", { class: "row-actions" }, [removeBtn(p, tr)]));
          r.box = pick;
        }
        r.tr = tr;
        return tr;
      };
      var matching = function () {
        return v.filter ? v.rows.filter(function (r) { return r.text.indexOf(v.filter) >= 0; }) : v.rows;
      };
      var more = el("button", { type: "button", class: "btn small", hidden: "hidden",
        onclick: function () { v.limit += PAGE_ROWS; v.fill(); } });
      var none = null;
      /* the rows drawn are always the first ones that match, in order: a removal takes rows away, fill() adds the next */
      v.fill = function () {
        var list = matching(), want = Math.min(list.length, v.limit), k = 0;
        if (none) { none.remove(); none = null; }
        while (k < list.length && list[k].tr && list[k].tr.parentNode === tb) k++;
        for (var i = k; i < want; i++) tb.appendChild(make(list[i]));
        if (!list.length) tb.appendChild(none = D.emptyRow(heads.length, v.rows.length ? "No page matches." : "No page read yet."));
        more.hidden = list.length <= v.limit;
        more.textContent = "Show " + S.num(Math.min(PAGE_ROWS, list.length - v.limit)) + " more (" + S.num(Math.max(0, list.length - v.limit)) + " not shown)";
      };
      v.paint = function () { tb.innerHTML = ""; none = null; v.fill(); };     // the filter changed: drawn again
      v.drawn = function () { return v.rows.filter(function (r) { return r.tr && r.tr.parentNode === tb; }); };
      /* pages removed (one, or picked ones): their rows go, the next pages take their places, the counts follow */
      v.drop = function (ps, entries) {
        ps.forEach(function (p) { p._gone = true; });
        shown.pages = shown.pages.filter(function (q) { return !q._gone; });
        v.rows = v.rows.filter(function (r) {
          if (!r.p._gone) return true;
          if (r.tr) r.tr.remove();
          return false;
        });
        var at = new Date().toISOString();
        entries.forEach(function (k) { shown.excluded.push({ key: k.key, title: k.title, url: k.url, by: "you", at: at }); });
        v.fill();
        sayHead();
        sayGone();
        v.count();
      };
      if (can && v.rows.length) cell.appendChild(bulkBar(v));
      table.appendChild(tb);
      cell.appendChild(el("div", { class: "table-wrap" }, [table]));
      cell.appendChild(more);
      v.fill();
      var goneBox = el("div", { class: "doc-pages-gone" });
      var sayGone = function () {
        var gone = shown.excluded;
        goneBox.innerHTML = "";
        if (!gone.length) return;
        goneBox.appendChild(el("div", { class: "doc-pages-head", text: "Removed (not read again)" }));
        goneBox.appendChild(el("p", { class: "muted small-note", text: "Their text, their search pieces and what was learned from them " +
          "were deleted; what the map read in them goes at the next learning." }));
        var rt = el("tbody", {});
        gone.slice().reverse().forEach(function (k) {
          var back = el("button", { type: "button", class: "linkish", text: "Read again", title: "Read at the document's next reading (Read again on its row: now)" });
          back.addEventListener("click", function () {
            back.disabled = true;
            S.admin("POST", "docs/" + x.id + "/pages/restore", { key: k.key }).then(function (r) {
              if (!r || r.error) { back.disabled = false; back.textContent = (r && r.error) || "not given back"; return; }
              read();
            });
          });
          rt.appendChild(el("tr", {}, [el("td", {}, [el("div", { text: k.title || k.url || k.key }),
            k.url ? el("div", { class: "muted nm", text: k.url }) : null]),
            el("td", { class: "muted", text: [k.by, k.at ? S.when(k.at) : ""].filter(Boolean).join(" · ") }),
            el("td", { class: "row-actions" }, [back])]));
        });
        goneBox.appendChild(el("div", { class: "table-wrap" }, [el("table", { class: "grid compact" }, [el("thead", {}, [el("tr", {}, [
          el("th", { text: "Page" }), el("th", { text: "Removed" }), el("th", { text: "" })])]), rt])]));
      };
      sayGone();
      cell.appendChild(goneBox);
      if ((last.skipped || []).length) {
        cell.appendChild(el("div", { class: "doc-pages-head", text: "Not read" }));
        var nt = el("tbody", {});
        last.skipped.forEach(function (k) {
          nt.appendChild(el("tr", {}, [el("td", {}, [el("div", { text: k.title || k.url || "" }),
            k.title && k.url ? el("div", { class: "muted nm", text: k.url }) : null]), el("td", { class: "muted", text: k.why || "" })]));
        });
        cell.appendChild(el("div", { class: "table-wrap" }, [el("table", { class: "grid compact" }, [el("thead", {}, [el("tr", {}, [
          el("th", { text: "Page" }), el("th", { text: "Why" })])]), nt])]));
      }
    }
    read();
  }
  function docsLoad() {
    var tb = $("docs").querySelector("tbody");
    if (!admin) {
      return S.dict("GET", "knowledge").then(function (d) {
        tb.innerHTML = "";
        (d.docs || []).forEach(function (x) {
          tb.appendChild(D.row(function () {
            D.textDrawer(x.title, (x.url || "uploaded file") + (x.category ? " · " + x.category : ""),
              x.excerpt + (x.chars > (x.excerpt || "").length ? "\n… (" + S.num(x.chars) + " characters in all)" : ""));
          }, [el("td", {}, [el("div", { text: x.title || x.url || "document" }), x.url ? el("div", { class: "muted nm", text: x.url }) : null]),
              el("td", { text: x.category || "" }), el("td", { class: "num", text: S.num(x.pages || (x.kind === "url" ? 0 : 1)) }),
              el("td", { class: "num", text: S.bytes(x.chars) }), el("td", { class: "num", text: inSearch(x) }),
              el("td", {}, [badge(x.status || "", x.status === "ok" ? "ok" : x.status === "error" ? "bad" : "")]),
              el("td", { class: "muted", text: S.when(x.fetched_at) }), el("td", {})]));
        });
        if (!(d.docs || []).length) tb.appendChild(D.emptyRow(8, "No document or site yet."));
      });
    }
    return S.admin("GET", "docs").then(function (d) {
      tb.innerHTML = "";
      (d.docs || []).forEach(function (x) {
        var acts = el("td", { class: "row-actions" });
        var row = el("tr", {});
        if (x.kind === "url") {
          var again = el("span", { class: "result", role: "status" });   // (0.11.9) a Read again refused (409) said
          acts.appendChild(el("button", { type: "button", class: "linkish", text: "Read again", onclick: function () {
            var b = this;
            b.disabled = true; again.textContent = ""; again.className = "result";
            S.admin("POST", "docs/" + x.id + "/refresh", {}).then(function (r) {
              // (0.11.9) being read now (409, busy): information, in the page's plain notice style; errors in red
              if (r && r.busy) { b.disabled = false; again.textContent = r.error; again.className = "result"; return; }
              if (r && r.error) { b.disabled = false; result(again, r, ""); return; }
              setTimeout(docsLoad, 3000);
            });
          } }));
          acts.appendChild(again);
        }
        if (x.kind === "url") acts.appendChild(el("button", { type: "button", class: "linkish doc-pages-btn", text: "Pages",
          title: "Every page read, with its details, and the pages not read and why", "aria-label": "Pages read: details",
          onclick: function () { docPages(x, row, this); } }));
        acts.appendChild(el("button", { type: "button", class: "linkish", text: "Edit", title: "Category, pages, how it is read, its sign-in",
          onclick: function () { docEditor(x, row); } }));
        if (canDelete) {
          var gone = el("span", { class: "result", role: "status" });   // (0.11.8.3) said while it runs, and why it did not
          acts.appendChild(sureButton("Delete", function (b) {
            b.disabled = true; gone.textContent = "Deleting…"; gone.className = "result";
            S.admin("DELETE", "docs/" + x.id).then(function (r) {
              if (r.error) { b.disabled = false; gone.textContent = "Not deleted: " + r.error; gone.className = "result bad"; return; }
              saved(); docsLoad(); }); },
            "Delete “" + (x.title || x.url || "this document") + "”?",
            (pageCount(x) > 1 ? "Its " + S.num(pageCount(x)) + " pages leave" : "It leaves") + " the search" +
            (x.kind === "url" ? (x.auth && x.auth.type ? ", and its saved sign-in is deleted" : "") + "; the site can be added again." :
              "; upload it again to get it back.")));
          acts.appendChild(gone);
        }
        var how = x.kind === "url" ? (READS[x.reads_as] || x.reads_as) + (x.auth && x.auth.type ? " · signed in with a " +
          (SIGNIN[x.auth.type] || x.auth.type) + (x.auth.user ? " (" + x.auth.user + ")" : "") : "") +
          (x.auth && x.auth.verify_tls === false ? " · certificate not checked" : x.auth && x.auth.ca_bundle ? " · CA file " + x.auth.ca_bundle : "") +
          (x.reads_as === "bitbucket" && x.auth && x.auth.files === "code" ? " · all the code" : "") : READS.upload;
        [el("td", {}, [el("div", { text: x.title || x.url || "document" }),
            x.url ? el("div", { class: "muted nm", text: x.url }) : null, el("div", { class: "muted small-note", text: how })]),
          el("td", { text: x.category || "" }), el("td", { class: "num", text: S.num(pageCount(x) || (x.kind === "upload" ? 1 : 0)) }),
          el("td", { class: "num", text: S.bytes(x.chars) }), el("td", { class: "num", text: inSearch(x) }),
          el("td", {}, [badge(x.status || "", x.status === "ok" ? "ok" : x.status === "error" ? "bad" : ""), x.error ? el("div", { class: "muted", text: x.error }) : null,
            x.read && x.read.limit_reached ? el("div", { class: "muted", text: "limit of " + S.num(x.max_pages) + " pages reached" +
              (x.read.left ? " (" + S.num(x.read.left) + "+ not read)" : "") }) : null,
            x.read && x.read.not_read ? el("div", { class: "muted", text: S.num(x.read.not_read) + " page" + (x.read.not_read === 1 ? "" : "s") + " not read: see Pages" }) : null]),
          el("td", { class: "muted", text: x.fetched_at ? S.when(x.fetched_at) : "" }), acts].forEach(function (c) { row.appendChild(c); });
        tb.appendChild(row);
      });
      onePage = !!d.single_page;                         // (0.13.0) only the page added is read
      $("doc-pages-box").hidden = onePage; $("doc-one").hidden = !onePage;
      $("doc-url-label").textContent = onePage ? "Address of the page" : "Address of a page, a site, a wiki space or a repository";
      if (!(d.docs || []).length) tb.appendChild(D.emptyRow(8, "No document yet."));
    });
  }
  // ------------------------------------------------------------------ (0.10.10) Dashboards and visualizations
  /* The dashboards of Grafana and OpenSearch Dashboards with their panels or visualizations, and which of them the
     chat reads: each one switched on or off (an admin's), all off then the needed ones on, the last modified date to
     choose from. A switch saves at once. */
  var DASH = { source: null, q: "", kind: "dashboard", state: "", sort: "updated", rows: [], total: 0, sources: [],
               can: false, poll: null, qTimer: null, seq: 0, asked: {} };
  var DASH_PAGE = 200;
  var KID_NAMES = { grafana: ["panel", "panels"], osd: ["visualization", "visualizations"], superset: ["chart", "charts"] };
  var DASH_WORDS = { grafana: ["Folder", "Panel", "Panels", "By folder"], superset: ["State", "Chart", "Charts", "By state"],
                     osd: ["Index patterns", "Visualization", "Visualizations and saved searches", "By index pattern"] };
  function dashWord(i) { return (DASH_WORDS[DASH.source] || DASH_WORDS.osd)[i]; }
  function dashSource() { return DASH.sources.filter(function (x) { return x.source === DASH.source; })[0]; }
  function dashKid(n) { var k = KID_NAMES[DASH.source] || ["item", "items"]; return n === 1 ? k[0] : k[1]; }
  function dashLoad() {
    var box = $("dash");
    if (!box || !admin) return null;
    return S.admin("GET", "dashlist").then(function (d) {
      if (!d || d.error) { box.innerHTML = ""; box.appendChild(el("div", { class: "result bad", text: (d && d.error) || "not read" })); return; }
      DASH.can = !!d.can_change;
      DASH.sources = d.sources || [];
      var known = DASH.sources.filter(function (x) { return x.source === DASH.source; }).length;
      if (!known) {
        var set = DASH.sources.filter(function (x) { return x.configured || x.dashboards; });
        DASH.source = (set[0] || DASH.sources[0] || {}).source || null;
      }
      dashRender();
    });
  }
  function dashPollJob() {
    clearTimeout(DASH.poll);
    DASH.poll = setTimeout(function () {
      S.admin("GET", "dashlist").then(function (d) {
        if (!d || d.error) return;
        DASH.sources = d.sources || DASH.sources;
        var s = dashSource();
        if (s && s.job && s.job.running) { dashHead(); dashPollJob(); } else { dashRender(); }
      });
    }, 3000);
  }
  function dashRender() {
    var box = $("dash");
    box.innerHTML = "";
    if (!DASH.sources.length) return;
    box.appendChild(el("div", { class: "dash-tabs", role: "tablist", "aria-label": "Source" }, DASH.sources.map(function (x) {
      var on = x.source === DASH.source;
      return el("button", { type: "button", role: "tab", class: "btn small" + (on ? " on" : ""), "aria-selected": on ? "true" : "false",
        text: x.name + (x.dashboards ? " · " + S.num(x.dashboards_read) + " of " + S.num(x.dashboards) + " read" : ""),
        onclick: function () { if (on) return; DASH.source = x.source; DASH.q = ""; DASH.kind = "dashboard"; DASH.state = ""; dashRender(); } });
    })));
    box.appendChild(el("div", { id: "dash-head", class: "dash-head" }));
    box.appendChild(el("div", { id: "dash-body" }));
    dashHead();
    dashBody();
  }
  function dashHead() {
    var head = $("dash-head"), s = dashSource();
    if (!head || !s) return;
    head.innerHTML = "";
    var job = s.job || {};
    var said = [];
    if (s.url) said.push(s.url);
    said.push(s.listed_at ? "listed " + S.when(s.listed_at) : "not listed yet");
    if (s.dashboards) said.push(S.num(s.dashboards_read) + " of " + S.num(s.dashboards) + " dashboards read · " + S.num(s.kids_read) + " of " + S.num(s.kids) + " " + s.kid + " read");
    if (s.gone) said.push(S.num(s.gone) + " gone from " + s.name);
    head.appendChild(el("div", { class: "muted", text: said.join(" · ") }));
    if (!s.configured) {
      head.appendChild(el("div", { class: "result warn", text: s.name + " is not set up: " + (s.source === "grafana" ?
        "grafana.mcp_url (its MCP server)" : "osd.url and its sign-in (osd.auth, osd.user, osd.secret)") + " in Settings." }));
    }
    if (s.off) {
      head.appendChild(el("div", { class: "result warn", text: s.name + " is switched off in Settings (Read " + (s.source === "osd" ? "Kibana" : s.name) + "): the chat looks at none of these." }));
    }
    if (job.running) {
      head.appendChild(el("div", { class: "result", role: "status", text: (job.what === "list" ? "Listing" : job.what === "chat" ? "The chat reads them" : "Writing the pages") + " since " + S.when(job.started) + "…" }));
    } else if (job.error) {
      head.appendChild(el("div", { class: "result bad", text: "Last " + (job.what === "list" ? "listing" : job.what === "chat" ? "reading" : "writing") + ": " + job.error }));
    }
    if (!DASH.can) return;
    var res = el("span", { class: "result", role: "status" });
    var listNow = el("button", { type: "button", class: "btn small", text: "List now", disabled: !s.configured || job.running ? "disabled" : null,
      title: "Read the list again from " + s.name + " (no AI, no page written)",
      onclick: function () {
        listNow.disabled = true;
        S.admin("POST", "dashlist/" + s.source + "/list", {}).then(function (r) {
          result(res, r, "listing…");
          if (!r.error) { s.job = { running: true, what: "list", started: new Date().toISOString() }; dashHead(); dashPollJob(); }
          else listNow.disabled = false;
        });
      } });
    var all = function (on) {
      return function () {
        S.admin("POST", "dashlist/" + s.source + "/all", { active: on }).then(function (r) {
          result(res, r, on ? "all on: the chat reads them now" : "all off: the chat looks at none of them");
          if (!r.error) { saved(); dashLoad(); }
        });
      };
    };
    var offAll = sureButton("Deactivate all", all(false), "Deactivate every dashboard of " + s.name + "?",
      "The chat, the daily report and the map stop looking at them now, and new dashboards wait until someone switches them on. Your data are still asked. Switch on the ones needed after.", "Deactivate all");
    var onAll = sureButton("Activate all", all(true), "Activate every dashboard of " + s.name + "?",
      "The chat looks at them all again in a moment, and at new dashboards too.", "Activate all");
    var nw = el("select", { "aria-label": "New dashboards" }, [["1", "New ones: read"], ["0", "New ones: not read until activated"]].map(function (o) {
      return el("option", { value: o[0], text: o[1], selected: (s.read_new ? "1" : "0") === o[0] ? "selected" : null }); }));
    nw.addEventListener("change", function () {
      S.admin("POST", "dashlist/" + s.source + "/default", { active: nw.value === "1" }).then(function (r) {
        result(res, r, nw.value === "1" ? "new ones are read" : "new ones wait until activated");
        if (!r.error) s.read_new = nw.value === "1";
      });
    });
    head.appendChild(el("div", { class: "actions" }, [listNow, offAll, onAll, nw, res]));
    if (s.configured && !s.off && !s.listed_at && !job.running && !job.error && !DASH.asked[s.source]) { DASH.asked[s.source] = true; listNow.click(); }      // the first time: listed at once
  }
  function dashBody() {
    var body = $("dash-body"), s = dashSource();
    if (!body || !s) return;
    body.innerHTML = "";
    var q = el("input", { type: "search", "aria-label": "Search the dashboards", placeholder: "Search a title, a folder, a type" });
    q.value = DASH.q;
    var kind = el("select", { "aria-label": "Show" }, [["dashboard", "Dashboards"], ["kids", dashWord(2)]].map(function (o) {
      return el("option", { value: o[0], text: o[1], selected: DASH.kind === o[0] ? "selected" : null }); }));
    var state = el("select", { "aria-label": "Read or not" }, [["", "Read or not"], ["read", "Read by the agent"], ["unread", "Not read"]].map(function (o) {
      return el("option", { value: o[0], text: o[1], selected: DASH.state === o[0] ? "selected" : null }); }));
    var sort = el("select", { "aria-label": "Sort" }, [["updated", "Last modified first"], ["title", "By title"], ["folder", dashWord(3)]].map(function (o) {
      return el("option", { value: o[0], text: o[1], selected: DASH.sort === o[0] ? "selected" : null }); }));
    var reload = function () { DASH.q = q.value; DASH.kind = kind.value; DASH.state = state.value; DASH.sort = sort.value; dashRows(false); };
    q.addEventListener("input", function () { clearTimeout(DASH.qTimer); DASH.qTimer = setTimeout(reload, 300); });
    [kind, state, sort].forEach(function (x) { x.addEventListener("change", reload); });
    body.appendChild(el("div", { class: "filters" }, [q, kind, state, sort]));
    body.appendChild(el("div", { id: "dash-bulk", class: "actions" }));
    var table = el("table", { class: "grid compact", id: "dash-table" }, [el("thead", {}, [el("tr", {})]), el("tbody", {})]);
    body.appendChild(el("div", { class: "table-wrap" }, [table]));
    body.appendChild(el("div", { id: "dash-more" }));
    dashRows(false);
  }
  function dashRows(more) {
    var s = dashSource(), tb = document.querySelector("#dash-table tbody"), th = document.querySelector("#dash-table thead tr");
    if (!s || !tb) return;
    var offset = more ? DASH.rows.length : 0, seq = ++DASH.seq;
    var path = "dashlist/" + s.source + "?kind=" + encodeURIComponent(DASH.kind) + "&q=" + encodeURIComponent(DASH.q) +
      "&state=" + encodeURIComponent(DASH.state) + "&sort=" + encodeURIComponent(DASH.sort) + "&offset=" + offset + "&limit=" + DASH_PAGE;
    S.admin("GET", path).then(function (d) {
      if (seq !== DASH.seq) return;                 // (0.11.0) a later search or Show more answers: an older one never draws
      if (!d || d.error) {
        var again = more ? document.querySelector("#dash-more button") : null;
        if (again) {                                // (0.11.0) the rows shown stay; Show more can be clicked again
          again.disabled = false; again.textContent = again.dataset.label || again.textContent; again.title = (d && d.error) || "not read";
          return;
        }
        tb.innerHTML = ""; tb.appendChild(D.emptyRow(6, (d && d.error) || "not read")); return;
      }
      var boards = DASH.kind === "dashboard";
      th.innerHTML = "";
      (boards ? ["Read", "Dashboard", dashWord(0), s.kid.charAt(0).toUpperCase() + s.kid.slice(1), "Last modified"]
              : ["Read", dashWord(1), "Type", s.source === "osd" ? "On dashboards" : "Dashboard", "Last modified"]).forEach(function (h) {
        th.appendChild(el("th", { text: h })); });
      if (!more) { tb.innerHTML = ""; DASH.rows = []; }
      DASH.total = d.total || 0;
      (d.rows || []).forEach(function (x) { DASH.rows.push(x); tb.appendChild(dashRow(x, boards)); });
      if (!DASH.rows.length) tb.appendChild(D.emptyRow(5, s.listed_at ? "Nothing matches." : "Not listed yet: List now (or the next learning) reads the list."));
      var left = DASH.total - DASH.rows.length;
      var moreBox = $("dash-more");
      moreBox.innerHTML = "";
      if (left > 0) moreBox.appendChild(el("button", { type: "button", class: "btn small", text: "Show " + S.num(Math.min(left, DASH_PAGE)) + " more (" + S.num(left) + " left)",
        onclick: function (ev) {                    // (0.11.0) one click reads one page: a double click appended it twice
          var b = ev.currentTarget;
          b.disabled = true; b.dataset.label = b.textContent; b.textContent = "Reading…";
          dashRows(true);
        } }));
      dashBulk();
    });
  }
  function dashBulk() {
    var box = $("dash-bulk"), s = dashSource();
    if (!box || !s) return;
    box.innerHTML = "";
    if (!DASH.can || !DASH.total) return;
    var what = DASH.kind === "dashboard" ? "dashboard" + (DASH.total === 1 ? "" : "s") : dashKid(DASH.total);
    var res = el("span", { class: "result", role: "status" });
    var go = function (on) {
      return function () {
        S.admin("POST", "dashlist/" + s.source + "/matching", { active: on, q: DASH.q, kind: DASH.kind, state: DASH.state }).then(function (r) {
          result(res, r, (on ? "read: " : "not read: ") + S.num(r.items || 0) + " " + what + (r.cascaded ? " (and " + S.num(r.cascaded) + " of their " + dashKid(2) + ")" : ""));
          if (!r.error) { saved(); dashLoad(); }
        });
      };
    };
    box.appendChild(el("span", { class: "muted", text: S.num(DASH.total) + " " + what + " shown:" }));
    box.appendChild(el("button", { type: "button", class: "btn small", text: "Activate the " + S.num(DASH.total) + " shown", onclick: go(true) }));
    box.appendChild(el("button", { type: "button", class: "btn small", text: "Deactivate the " + S.num(DASH.total) + " shown", onclick: go(false) }));
    box.appendChild(res);
  }
  /* one row: its switch (an admin's), its title and link, where it is, its panels (a dashboard: shown under it on a
     click), when it was last modified and by whom */
  function dashRow(x, boards) {
    var s = dashSource();
    var tr = el("tr", { class: x.read ? "" : "dash-off" });
    var box = el("input", { type: "checkbox", "aria-label": "Read by the agent: " + (x.title || x.ref) });
    box.checked = !!x.active;
    box.disabled = !DASH.can;
    var note = el("div", { class: "muted small-note" });
    if (x.active && !x.read && x.kind === "panel") note.textContent = "its dashboard is not read";
    box.addEventListener("change", function () {
      var on = box.checked;
      box.disabled = true;
      S.admin("POST", "dashlist/" + s.source + "/set", { ids: [x.id], active: on }).then(function (r) {
        box.disabled = !DASH.can;
        if (!r || r.error) { box.checked = !on; note.textContent = (r && r.error) || "not saved"; note.className = "result bad"; return; }
        x.active = on;
        x.read = on && !(x.kind === "panel" && note.textContent);
        tr.className = x.read ? "" : "dash-off";
        note.className = "muted small-note";
        note.textContent = (on ? "on: the chat reads it now" : "off: the chat no longer looks at it") + (r.cascaded ? " (and " + S.num(r.cascaded) + " " + dashKid(r.cascaded) + ")" : "");
        saved();
        S.admin("GET", "dashlist").then(function (d) { if (d && !d.error) { DASH.sources = d.sources || DASH.sources; dashTabsCount(); } });
        var open = tr.nextSibling && tr.nextSibling.className === "dash-kids" ? tr.nextSibling : null;
        if (open && x.kind === "dashboard") { open.remove(); dashKids(x, tr, null); }
      });
    });
    var name = x.link ? el("a", { href: x.link, target: "_blank", rel: "noopener", text: x.title || x.ref }) : el("span", { text: x.title || x.ref });
    var who = x.updated_by ? " by " + x.updated_by : "";
    var cells = [el("td", {}, [box]), el("td", {}, [name, note])];
    if (boards) {
      cells.push(el("td", { class: "muted", text: x.folder || "" }));
      var kids = x.children || 0;
      cells.push(el("td", {}, [kids ? el("button", { type: "button", class: "linkish", text: S.num(kids) + " " + dashKid(kids), "aria-expanded": "false",
        onclick: function () { dashKids(x, tr, this); } }) : el("span", { class: "muted", text: x.children === 0 ? "none" : "" })]));
    } else {
      cells.push(el("td", { class: "muted", text: x.type || "" }));
      var on = (x.dashboards || []).map(function (b) { return b.title; });
      if (!on.length && x.dashboard) on = [x.dashboard];
      cells.push(el("td", { class: "muted", text: on.length ? on.slice(0, 3).join(", ") + (on.length > 3 ? " +" + (on.length - 3) : "") : (s.source === "osd" ? "on no dashboard" : "") }));
    }
    cells.push(el("td", { class: "muted", text: x.updated_at ? S.when(x.updated_at) + who : "" }));
    cells.forEach(function (c) { tr.appendChild(c); });
    return tr;
  }
  function dashTabsCount() {
    var tabs = document.querySelectorAll("#dash .dash-tabs button");
    DASH.sources.forEach(function (x, i) {
      if (tabs[i]) tabs[i].textContent = x.name + (x.dashboards ? " · " + S.num(x.dashboards_read) + " of " + S.num(x.dashboards) + " read" : "");
    });
    dashHead();
  }
  function dashKids(x, tr, btn) {
    var open = tr.nextSibling && tr.nextSibling.className === "dash-kids" ? tr.nextSibling : null;
    if (open) { open.remove(); if (btn) btn.setAttribute("aria-expanded", "false"); return; }
    var s = dashSource();
    var cell = el("td", { colspan: "5" }, [el("div", { class: "muted", text: "Reading its " + dashKid(2) + "…" })]);
    var row = el("tr", { class: "dash-kids" }, [cell]);
    tr.after(row);
    if (btn) btn.setAttribute("aria-expanded", "true");
    S.admin("GET", "dashlist/" + s.source + "/children?ref=" + encodeURIComponent(x.ref)).then(function (d) {
      cell.innerHTML = "";
      if (!d || d.error) { cell.appendChild(el("div", { class: "result bad", text: (d && d.error) || "not read" })); return; }
      var t = el("tbody", {});
      (d.rows || []).forEach(function (k) { t.appendChild(dashRow(k, false)); });
      if (!(d.rows || []).length) t.appendChild(D.emptyRow(5, "None listed."));
      cell.appendChild(el("div", { class: "table-wrap" }, [el("table", { class: "grid compact" }, [el("thead", {}, [el("tr", {}, ["Read",
        s.source === "grafana" ? "Panel" : "Visualization", "Type", s.source === "grafana" ? "Dashboard" : "On dashboards", "Last modified"].map(function (h) {
          return el("th", { text: h }); }))]), t])]));
    });
  }
  if (admin) {
    var docAuth = function () {
      var t = $("doc-auth").value;
      $("doc-user-box").hidden = t !== "basic";
      $("doc-header-box").hidden = t !== "header";
      $("doc-secret-box").hidden = !t;
      $("doc-auth-note").hidden = !t;
    };
    $("doc-auth").addEventListener("change", docAuth);
    docAuth();
    var docFiles = function () {             // a repository's choice: shown for a Bitbucket address
      var r = $("doc-reader").value, u = $("doc-url").value;
      $("doc-files-box").hidden = !(r === "bitbucket" || (!r && /bitbucket|\brepos\b/i.test(u)));
    };
    $("doc-reader").addEventListener("change", docFiles);
    $("doc-url").addEventListener("input", docFiles);
    docFiles();
    $("doc-add").addEventListener("click", function () {
      var res = $("doc-result"), btn = $("doc-add");
      if (!$("doc-url").value.trim()) { res.textContent = "write the address first (or upload a file)"; res.className = "result bad"; return; }
      btn.disabled = true;
      var body = { url: $("doc-url").value, category: $("doc-category").value, reader: $("doc-reader").value,
                   max_pages: onePage ? 1 : +$("doc-pages").value, refresh_days: +$("doc-days").value,
                   auth: { type: $("doc-auth").value, user: $("doc-user").value, header: $("doc-header").value },
                   verify_tls: $("doc-tls").value === "" ? null : $("doc-tls").value === "yes",
                   ca_bundle: $("doc-ca").value, files: $("doc-files").value };
      if ($("doc-secret").value) body.secret = $("doc-secret").value;
      S.admin("POST", "docs", body).then(function (r) {
        btn.disabled = false;
        result(res, r, "added: reading it now");
        if (!r.error) {
          ["doc-url", "doc-secret", "doc-user", "doc-header", "doc-ca"].forEach(function (id) { $(id).value = ""; });
          $("doc-tls").value = ""; $("doc-files").value = "code";
          $("doc-auth").value = ""; docAuth();
          saved(); setTimeout(docsLoad, 3000);
        }
        docsLoad();
      });
    });
    $("doc-file").addEventListener("change", function () {
      var f = this.files && this.files[0], res = $("doc-result");
      if (!f) return;
      if (f.size > 20 * 1024 * 1024) { res.textContent = "file too large (20 MB at most)"; res.className = "result bad"; return; }
      var reader = new FileReader();
      reader.onload = function () {
        S.admin("POST", "docs", { name: f.name, title: f.name, category: $("doc-category").value, content: String(reader.result) }).then(function (r) {
          result(res, r, "uploaded: " + f.name);
          if (!r.error) saved();
          docsLoad();
        });
      };
      reader.readAsText(f);
      this.value = "";
    });
  }

  // ------------------------------------------------------------------ Notes (0.7): every user's, read here too
  var notePage = { page: 0, size: 25, total: 0 };
  function notesLoad() {
    var p = ["limit=" + notePage.size, "offset=" + notePage.page * notePage.size];
    if ($("note-q").value.trim()) p.push("q=" + encodeURIComponent($("note-q").value.trim()));
    if ($("note-who").value === "mine") p.push("mine=1");
    return S.chat("GET", "notes?" + p.join("&")).then(function (d) {
      var tb = $("notes").querySelector("tbody");
      tb.innerHTML = "";
      notePage.total = d.total || 0;
      (d.notes || []).forEach(function (n) {
        var post = function (path, body) {
          return S.chat("POST", "notes/" + n.id + path, body).then(function (r) { if (!r.error) saved(); notesLoad(); return r; });
        };
        var acts = el("td", { class: "row-actions" });
        if (admin && n.scope === "team") {
          acts.appendChild(el("button", { type: "button", class: "linkish", text: n.pinned ? "Unpin" : "Pin for everyone",   // (0.11.0) as in the chat
            onclick: function () { post("", { pinned: !n.pinned }); } }));
          if (!n.entry_id) acts.appendChild(el("button", { type: "button", class: "linkish", text: "Make a catalog entry",
            onclick: function () { post("/promote", {}); } }));
        }
        if (n.can_change && (n.mine || canDelete)) acts.appendChild(sureButton("Delete", function () {
          S.chat("DELETE", "notes/" + n.id).then(function () { saved(); notesLoad(); });
        }, "Delete the note \u201c" + (n.title || "Note") + "\u201d?", "It cannot be restored" +
           (n.entry_id ? " (its catalog guide stays)." : ".")));
        var tags = (n.tags || []).length ? "#" + n.tags.join(" #") : "";
        tb.appendChild(el("tr", {}, [
          el("td", {}, [el("button", { type: "button", class: "linkish nm", text: n.title || "Note", onclick: function () {
              D.textDrawer(n.title || "Note", [n.author, n.day, tags].filter(Boolean).join(" · "), n.text);
            } }),
            n.pinned ? badge("pinned", "ok") : null, n.entry_id ? badge("in the catalog", "ok") : null,
            tags ? el("div", { class: "muted", text: tags }) : null]),
          el("td", { text: n.author }), el("td", { text: n.day }),
          el("td", { text: n.scope === "team" ? "the team" : "its author only" }), acts]));
      });
      if (!(d.notes || []).length) tb.appendChild(D.emptyRow(5, "No note yet: in the chat, Notes (or /note … in the question box)."));
      S.pager($("note-pager"), notePage, notesLoad);
    });
  }
  var noteTimer = null;
  $("note-q").addEventListener("input", function () {
    clearTimeout(noteTimer);
    noteTimer = setTimeout(function () { notePage.page = 0; notesLoad(); }, 250);
  });
  $("note-who").addEventListener("change", function () { notePage.page = 0; notesLoad(); });

  // ------------------------------------------------------------------ the tabs of this file
  D.register("catalog", function () { catLoad(false); });
  D.register("docs", docsLoad);
  D.register("dashboards", dashLoad);
  D.register("notes", notesLoad);
})();
