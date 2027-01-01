/* supagent data dictionary page: the tabs (one controller, deep links #catalog, #docs, ...), the data learned, the
   search. The knowledge editors are in knowledge.js, which registers its tabs here. */
(function () {
  "use strict";
  var S = window.supagent, el = S.el, esc = S.esc;
  var state = { page: 0, size: 50, total: 0, admin: S.canEdit };
  var $ = function (id) { return document.getElementById(id); };
  var KIND = { metric: "metric", label: "label", family: "family", index: "index", field: "field" };

  // ------------------------------------------------------------------ tabs: one controller for the page
  var MAIN = ["knowledge", "data", "search"];
  var SUBS = { knowledge: ["catalog", "docs", "dashboards", "notes"], data: ["browse"] };
  var ADMIN_ONLY = ["dashboards"];
  var loaders = {}, current = {}, active = null;

  function mainOf(name) {
    if (MAIN.indexOf(name) >= 0) return name;
    return Object.keys(SUBS).filter(function (k) { return SUBS[k].indexOf(name) >= 0; })[0] || null;
  }
  function allowed(name) {
    return !!mainOf(name) && (state.admin || ADMIN_ONLY.indexOf(name) < 0);
  }

  function show(name, quiet) {
    var redirected = !allowed(name);              // an admin's tab asked by someone else: the catalog, said so
    if (redirected) name = "catalog";
    var main = mainOf(name);
    var sub = SUBS[main] ? (SUBS[main].indexOf(name) >= 0 ? name : current[main] || SUBS[main][0]) : null;
    if (sub && !allowed(sub)) sub = SUBS[main][0];
    MAIN.forEach(function (t) { $("tab-" + t).hidden = t !== main; });
    document.querySelectorAll(".maintabs button[data-tab]").forEach(function (b) {
      var on = b.dataset.tab === (sub || main);
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
    });
    if (SUBS[main]) {
      SUBS[main].forEach(function (s) { $("sub-" + s).hidden = s !== sub; });
      current[main] = sub;
    }
    active = sub || main;
    if (!quiet || redirected) {
      try { history.replaceState(null, "", "#" + active); } catch (e) { /* not in a browser that allows it */ }
    }
    if (loaders[active]) loaders[active]();
  }

  document.querySelectorAll(".maintabs button[data-tab]").forEach(function (b) {
    b.addEventListener("click", function () { show(b.dataset.tab); });
  });
  if (!state.admin) document.querySelectorAll(".admin-only").forEach(function (x) { x.hidden = true; });

  function summary() {
    return S.dict("GET", "summary").then(function (data) {
      var box = $("sources");
      box.innerHTML = "";
      var sel = $("f-source");
      (data.sources || []).forEach(function (s) {
        var c = s.counts || {};
        var parts = [];
        if (s.backend === "promagg") parts = [["metrics", c.metric], ["labels", c.label], ["families", c.family]];
        else parts = [["indices", c.index], ["fields", c.field]];
        var card = el("div", { class: "source" }, [
          el("div", { class: "name", text: s.database }),
          el("div", { class: "muted", text: (s.backend === "promagg" ? "Prometheus / Mimir metrics" : s.backend === "osagg" ? "OpenSearch indices" : s.backend) +
                                             (s.last_learned_at ? " · learned " + S.when(s.last_learned_at) : " · not learned yet") }),
          el("div", { class: "counts" }, parts.filter(function (p) { return p[1]; }).map(function (p) {
            return el("span", { text: S.num(p[1]) + " " + p[0] });
          }).concat([el("span", { text: S.num(s.described) + " described" }),
                     s.unverified ? el("button", { type: "button", class: "linkish", html: S.num(s.unverified) + ' <span class="badge llm">AI-written</span>',
                       title: "Browse them in Data, to correct the ones that matter", onclick: function () { browseUnverified(s.id); } }) : null]))
        ]);
        box.appendChild(card);
        if (!sel.querySelector('option[value="' + s.id + '"]')) sel.appendChild(el("option", { value: s.id, text: s.database }));
      });
      if (!(data.sources || []).length) {
        box.appendChild(el("div", { class: "source muted", text: "Nothing learned yet for the databases you may query. An admin can start a learning run in Settings → Chat settings." }));
      }
      var src = data.sources || [], learned = src.filter(function (s) { return s.last_learned_at; }).length;
      var described = src.reduce(function (n, s) { return n + (s.described || 0); }, 0);
      var unverified = src.reduce(function (n, s) { return n + (s.unverified || 0); }, 0);
      $("sources-line").textContent = src.length ? S.num(src.length) + " database" + (src.length > 1 ? "s" : "") + " you may query · " +
        S.num(learned) + " learned · " + S.num(described) + " objects described" +
        (unverified ? " · " + S.num(unverified) + " of them AI-written" : "") : "No database learned yet";
      if (!learned) $("sources-box").open = true;
    });
  }

  // ------------------------------------------------------------------ Data: browse
  function query() {
    var p = ["page=" + state.page, "size=" + state.size];
    [["source", "f-source"], ["kind", "f-kind"], ["show", "f-show"], ["q", "f-q"]].forEach(function (x) {
      var v = $(x[1]).value.trim();
      if (v) p.push(x[0] + "=" + encodeURIComponent(v));
    });
    return p.join("&");
  }

  function nameCell(o) {
    return el("td", { class: "nm" }, [o.parent ? el("span", { class: "parent", text: o.parent + " › " }) : null,
                                      document.createTextNode(o.name)]);
  }

  function size(o) {
    if (o.series !== null && o.series !== undefined) return S.num(o.series) + " series";
    if (o.docs !== null && o.docs !== undefined) return S.num(o.docs) + " docs";
    if (o.cardinality !== null && o.cardinality !== undefined) return S.num(o.cardinality) + " values";
    return "";
  }

  function load() {
    return S.dict("GET", "objects?" + query()).then(function (data) {
      var tb = $("objects").querySelector("tbody");
      tb.innerHTML = "";
      state.total = data.total || 0;
      (data.objects || []).forEach(function (o) {
        var desc = el("td", { class: "desc" });
        desc.innerHTML = (o.description ? esc(o.description.length > 220 ? o.description.slice(0, 220) + "…" : o.description) + " " : o.holds ? esc(o.holds) + " " : '<span class="muted">no description</span> ') +
                         S.sourceBadge(o.description_source, o.verified) + (o.gone ? ' <span class="badge gone">gone</span>' : "") +
                         (o.deactivated ? ' <span class="badge gone deact">deactivated</span>' : "");
        tb.appendChild(el("tr", { class: "link", tabindex: "0", "data-id": String(o.id), onclick: function () { detail(o.id); },
                                  onkeydown: function (ev) { if (ev.key === "Enter") detail(o.id); } }, [
          nameCell(o), el("td", { text: KIND[o.kind] || o.kind }),
          el("td", { text: o.metric_type || o.data_type || "" }), el("td", { text: o.unit || "" }), desc,
          el("td", { class: "num", text: size(o) })
        ]));
      });
      if (!(data.objects || []).length) tb.appendChild(el("tr", {}, [el("td", { colspan: "6", class: "muted", text: "Nothing matches." })]));
      var first = state.total ? state.page * state.size + 1 : 0;
      $("page-info").textContent = first + "–" + Math.min(state.total, (state.page + 1) * state.size) + " of " + S.num(state.total);
      $("prev").disabled = state.page === 0;
      $("next").disabled = (state.page + 1) * state.size >= state.total;
    });
  }

  function kv(obj, keys) {
    var dl = el("dl", { class: "kv" });
    keys.forEach(function (k) {
      var v = obj[k[0]];
      if (v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length)) return;
      if (Array.isArray(v)) v = v.map(function (x) { return Array.isArray(x) ? x.join(": ") : x; }).join(", ");
      else if (typeof v === "object") v = JSON.stringify(v);
      else if (typeof v === "number") v = S.num(v);
      else if (/^(first_seen|last_seen)$/.test(k[0])) v = S.when(v);
      dl.appendChild(el("dt", { text: k[1] }));
      dl.appendChild(el("dd", { text: String(v) }));
    });
    return dl;
  }

  var STAT_KEYS = [["series", "Series"], ["docs", "Documents"], ["data_from", "Data from"], ["data_to", "Data to"],
    ["time_field", "Dated by"], ["time_range", "Time range"], ["window", "Statistics over"], ["rate_total", "Rate, all series (/s)"],
    ["rate_max_series", "Rate, busiest series (/s)"], ["min", "Min"], ["max", "Max"], ["avg", "Average"], ["p50", "p50"], ["p95", "p95"],
    ["cardinality", "Distinct values"], ["filled_pct", "Filled in (% of documents)"], ["values", "Values"], ["sample", "Sample values"],
    ["top", "Most frequent"], ["labels", "Labels"], ["parts", "Parts"], ["sampled_docs", "Documents sampled"], ["note", "Note"],
    ["profiled_at", "Profiled"]];

  function openDrawer() {
    $("drawer").hidden = false;
    $("d-close").focus();
  }

  /* an object of the dictionary in the side panel; after: called when an admin saved or approved it */
  function detail(id, after) {
    return S.dict("GET", "objects/" + id).then(function (o) {
      if (o.error) return;
      var b = $("d-body");
      b.innerHTML = "";
      b.appendChild(el("div", { class: "muted", text: (KIND[o.kind] || o.kind) + " · " + (o.database || "") }));
      b.appendChild(el("h2", { id: "d-title", class: "nm", text: (o.parent ? o.parent + " › " : "") + o.name }));
      var d = el("p", {});
      d.innerHTML = (o.description ? esc(o.description) : o.holds ? "" : '<span class="muted">No description yet.</span>') + " " + S.sourceBadge(o.description_source, o.verified) +
                    (o.gone ? ' <span class="badge gone">gone since ' + esc(S.when(o.gone_at)) + "</span>" : "") +
                    (o.deactivated ? ' <span class="badge gone">deactivated: the chat and the search do not use it</span>' : "");
      b.appendChild(d);
      b.appendChild(kv(o, [["holds", "What it holds"], ["metric_type", "Metric type"], ["data_type", "Type"], ["unit", "Unit"], ["category", "Category"],
                           ["synonyms", "Also called"], ["backend_help", "HELP text of the source"], ["first_seen", "First seen"],
                           ["last_seen", "Last seen"]]));
      if (state.admin) b.appendChild(editor(o, after));
      var st = o.stats || {};
      if (Object.keys(st).length) {
        if (st.time_field) {                                   // (0.22.0) which date is the time of this index, and who says it
          var why = String(st.time_field_from || "");
          st = Object.assign({}, st, { time_field: st.time_field + " (" + (why === "catalog" ? "said in the catalog" : why === "dataset" ? "the main date of its dataset" : why || "chosen from its dates") + ")" });
        }
        b.appendChild(el("div", { class: "section" }, [el("h3", { text: "Measured" }), kv(st, STAT_KEYS)]));
      }
      if (o.children && o.children.length) {
        var pl = el("div", { class: "pill-list" });
        o.children.forEach(function (c) {
          pl.appendChild(el("button", { type: "button", class: "pill", text: c.name, title: c.description || c.holds || "", onclick: function () { detail(c.id); } }));
        });
        b.appendChild(el("div", { class: "section" }, [el("h3", { text: o.kind === "metric" ? "Labels" : "Fields" }), pl]));
      }
      if (o.also_on && o.also_on.length) {
        b.appendChild(el("div", { class: "section" }, [el("h3", { text: "The same label is on " + o.also_on.length + " other metric(s)" }),
          el("div", { class: "nm", text: o.also_on.slice(0, 60).join(", ") + (o.also_on.length > 60 ? " …" : "") })]));
      }
      if (o.changes && o.changes.length) {
        var cs = el("div", { class: "section" }, [el("h3", { text: "History" })]);
        o.changes.forEach(function (c) {
          cs.appendChild(el("div", { text: S.when(c.at) + " — " + c.change + (c.detail && Object.keys(c.detail).length ? ": " + JSON.stringify(c.detail) : "") }));
        });
        b.appendChild(cs);
      }
      openDrawer();
    });
  }

  /* (0.10.9.2) a row of the list marked deactivated or not, in place */
  function markRow(id, off) {
    var tr = $("objects").querySelector('tr[data-id="' + id + '"]');
    var td = tr && tr.querySelector("td.desc");
    if (!td) return;
    var b = td.querySelector(".badge.deact");
    if (off && !b) td.appendChild(el("span", { class: "badge gone deact", text: "deactivated" }));
    if (!off && b) b.remove();
  }

  function editor(o, after) {
    var ta = el("textarea", { rows: "3", "aria-label": "Description" });
    ta.value = o.description || "";
    var cat = el("input", { type: "text", "aria-label": "Category", placeholder: "category" });
    cat.value = o.category || "";
    var unit = el("input", { type: "text", "aria-label": "Unit", placeholder: "unit" });
    unit.value = o.unit || "";
    var syn = el("input", { type: "text", "aria-label": "Also called", placeholder: "also called (comma separated)" });
    syn.value = (o.synonyms || []).join(", ");
    var res = el("span", { class: "result" });
    var done = function (r) {
      res.textContent = r.error || "saved";
      res.className = "result " + (r.error ? "bad" : "good");
      if (!r.error) {
        if (D.saved) D.saved();
        detail(o.id, after);
        if (active === "browse") load();
        if (after) after();
      }
    };
    var save = el("button", { type: "button", class: "btn primary small", text: "Save as curated", onclick: function () {
      S.dict("POST", "objects/" + o.id, { description: ta.value, category: cat.value, unit: unit.value, synonyms: syn.value }).then(done);
    } });
    // (0.11.0) "Edit": editors and admins edit it ("Edit (admins)" said less than the truth)
    var kids = [el("h3", { text: "Edit" }), ta, el("div", { class: "actions" }, [cat, unit]), syn, el("div", { class: "actions" }, [save])];
    if (o.description_source === "llm" && !o.verified) {
      kids[kids.length - 1].appendChild(el("button", { type: "button", class: "btn small", text: "Approve the AI text", onclick: function () {
        S.dict("POST", "objects/" + o.id, { approve: true }).then(done);
      } }));
    }
    /* (0.10.9.1) deactivated: the chat and the search never see it nor use it (an index or a metric: with its
       fields or labels) */
    kids[kids.length - 1].appendChild(el("button", { type: "button", class: "btn small",
      text: o.deactivated ? "Activate" : "Deactivate",
      title: o.deactivated ? "The chat and the search use it again" :
        "The chat and the search never see it nor use it (an index or a metric: with its fields or labels)",
      onclick: function (ev) {
        /* (0.10.9.2) shown at once: the drawer and the rows of this page change in place, no list read again */
        var b = ev.currentTarget, off = !o.deactivated;
        b.disabled = true; res.textContent = off ? "deactivating…" : "activating…"; res.className = "result";
        S.dict("POST", "objects/" + o.id, { active: !off }).then(function (r) {
          b.disabled = false;
          if (r.error) { res.textContent = r.error; res.className = "result bad"; return; }
          (r.changed || [o.id]).forEach(function (id) { markRow(id, off); });
          detail(o.id, after);
          if (after) after();
        });
      } }));
    kids[kids.length - 1].appendChild(res);
    return el("div", { class: "edit section" }, kids);
  }

  /* a text in the side panel: a catalog entry, a document, an agent's entry with its evidence */
  function textDrawer(title, meta, text, extra) {
    var b = $("d-body");
    b.innerHTML = "";
    if (meta) b.appendChild(el("div", { class: "muted", text: meta }));
    b.appendChild(el("h2", { id: "d-title", text: title }));
    b.appendChild(el("pre", { class: "entry-text", text: text || "" }));
    (extra || []).forEach(function (x) { if (x) b.appendChild(x); });
    openDrawer();
  }
  function emptyRow(cols, text) { return el("tr", {}, [el("td", { colspan: String(cols), class: "muted", text: text })]); }
  function row(onclick, cells) {
    return el("tr", { class: "clickable", tabindex: "0", onclick: onclick,
      onkeydown: function (ev) { if (ev.key === "Enter") onclick(); } }, cells);
  }

  var browsed = false;
  function browseUnverified(sourceId) {             // the AI descriptions (of a database), to verify
    $("f-source").value = sourceId ? String(sourceId) : "";
    $("f-show").value = "unverified";
    state.page = 0;
    browsed = false;
    show("browse");
  }

  // ------------------------------------------------------------------ Search: every piece found, page by page
  var found = { rows: [], page: 0, size: 20, total: 0 };

  /* a piece's name: a link to where it is read or edited (a chart or a dashboard in Superset, in a new tab; an
     index, a metric, an entry, a note... here, opened in the side panel; the address can be copied or bookmarked) */
  function refLink(r) {
    var name = r.title || r.ref;
    if (!r.link) return el("strong", { text: name });
    if (r.link.where === "superset") {
      return el("a", { href: r.link.href, target: "_blank", rel: "noopener", class: "k-name", text: name,
                       title: "Open in Superset (new tab)" });
    }
    return el("a", { href: r.link.href, class: "k-name", text: name, title: "Open it", onclick: function (ev) {
      if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;   // a new tab, as asked
      ev.preventDefault();
      try { history.replaceState(null, "", r.link.href); } catch (e) { /* no history API: the link still opens it */ }
      openRef(decodeURIComponent(r.link.href.replace(/^#open\//, "")), true);   // the results stay behind it
    } });
  }

  function foundPage() {
    var box = $("k-results");
    box.innerHTML = "";
    found.rows.slice(found.page * found.size, (found.page + 1) * found.size).forEach(function (r) {
      box.appendChild(el("div", { class: "k-hit" }, [
        el("div", {}, [el("span", { class: "badge", text: r.kind }), document.createTextNode(" "), refLink(r),
          r.via ? el("span", { class: "muted k-via", text: " · found by " + r.via }) : null]),
        el("div", { class: "k-text", text: r.text || "" })]));
    });
    S.pager($("k-pager"), found, function () { foundPage(); $("k-count").scrollIntoView({ block: "nearest" }); });
  }

  $("k-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var q = $("k-q").value.trim(), box = $("k-results");
    if (!q) return;
    box.innerHTML = "";
    $("k-pager").hidden = true;
    $("k-count").textContent = "Searching…";
    S.dict("GET", "search?q=" + encodeURIComponent(q) + ($("k-kind").value ? "&kind=" + $("k-kind").value : "")).then(function (d) {
      found.rows = d.results || [];
      found.total = found.rows.length;
      found.page = 0;
      $("k-count").textContent = (d.error ? d.error : !found.total ? "Nothing found." :
        S.num(found.total) + (found.total === 1 ? " result" : " results") + (d.capped ? " (the " + S.num(found.total) + " best)" : "")) +
        S.readAs(d.read);
      foundPage();
    });
  });

  /* #open/<ref> (the search's links): the item in the side panel; an address opened as such shows the item's tab
     behind it, a click in the search's results keeps them (stay) */
  function openRef(ref, stay) {
    var m = /^([a-z]+):(\d+)$/.exec(ref || "");
    if (!m) return;
    var kind = m[1], id = +m[2];
    var tab = { object: "browse", entry: "catalog", doc: "docs", note: "notes" }[kind];
    if (!stay && tab) show(tab, true);
    if (kind === "object") { detail(id); return; }
    if (kind === "entry" && state.admin && D.openEntry) { D.openEntry(id); return; }
    S.dict("GET", "item?ref=" + encodeURIComponent(ref)).then(function (x) {
      if (x.error) { textDrawer("Not found", ref, x.error); return; }
      textDrawer(x.title || ref, x.kind, x.text);
    });
  }

  // ------------------------------------------------------------------ wiring
  loaders.browse = function () { if (!browsed) { browsed = true; load(); } };
  loaders.search = function () { $("k-q").focus(); };

  var timer = null;
  $("filters").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { state.page = 0; load(); }, 250); });
  $("filters").addEventListener("submit", function (ev) { ev.preventDefault(); });
  $("prev").addEventListener("click", function () { if (state.page > 0) { state.page--; load(); } });
  $("next").addEventListener("click", function () { state.page++; load(); });
  $("d-close").addEventListener("click", function () { $("drawer").hidden = true; });
  document.querySelectorAll(".drawer").forEach(function (dr) {
    dr.addEventListener("click", function (ev) { if (ev.target === dr) dr.hidden = true; });
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape") document.querySelectorAll(".drawer").forEach(function (dr) { dr.hidden = true; });
  });

  /* what knowledge.js uses: its tabs in the same controller, the object drawer, the rows; it sets saved (a save
     was made: follow the search) and openEntry (the catalog editor) */
  var D = S.dictionary = {
    register: function (name, fn) { loaders[name] = fn; },
    show: show, detail: detail, textDrawer: textDrawer, emptyRow: emptyRow, row: row, browseUnverified: browseUnverified,
    isActive: function (name) { return active === name; },
    saved: null, openEntry: null
  };

  function start() {
    summary();
    var h = (location.hash || "").replace(/^#/, "");
    if (/^open\//.test(h)) { openRef(decodeURIComponent(h.slice(5))); return; }
    if (h && mainOf(h)) { show(h, true); return; }
    show("docs", true);                            // (0.13.0) the team's pages first
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else setTimeout(start, 0);                       // after knowledge.js registered its tabs
  window.addEventListener("hashchange", function () {
    var h = (location.hash || "").replace(/^#/, "");
    if (/^open\//.test(h)) { openRef(decodeURIComponent(h.slice(5))); return; }
    if (h && h !== active && mainOf(h)) show(h, true);
  });
})();
