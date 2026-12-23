/* supagent Map, changed by hand (0.16.0): one panel at the side, the same for a thing, a kind, a link, what is added and the
   list of what was changed. Every save is one change with its author; "Undo" is always one click away. Only for who may
   write the knowledge (AI Editor, AI Admin); the server checks it again. */
(function () {
  "use strict";
  var S = window.supagent, A = S && S.atlas, el = S && S.el;
  if (!A || !S.canEdit) return;
  var KINDS = null, VERBS = [], box = null, title = null, body = null, back = null, now = null;
  var COLUMNS = ["Who: teams, customers", "What: applications, services", "With what: jobs, queues, components", "In what: clusters, databases", "Where: servers"];

  // ------------------------------------------------------------------ the panel
  function panel() {
    if (box) return;
    title = el("h2", { id: "atlas-edit-h", tabindex: "-1" });
    body = el("div", { class: "atlas-edit-body" });
    box = el("aside", { class: "atlas-edit", role: "dialog", "aria-labelledby": "atlas-edit-h", hidden: "" }, [
      el("div", { class: "atlas-edit-h" }, [title, el("button", { type: "button", class: "btn small", text: "Close", onclick: close })]), body]);
    box.addEventListener("keydown", function (e) { if (e.key === "Escape" && !e.defaultPrevented) close(); });
    document.body.appendChild(box);
  }
  function open(text, parts, what) {
    panel();
    if (box.hidden) back = document.activeElement;
    title.textContent = text; now = what; opened = null;
    body.replaceChildren.apply(body, parts.filter(Boolean));
    box.hidden = false; body.scrollTop = 0;
    document.body.classList.add("atlas-editing"); A.redraw();
    title.focus({ preventScroll: true });
  }
  function close() {
    if (!box || box.hidden) return;
    box.hidden = true; now = null;
    document.body.classList.remove("atlas-editing"); A.redraw();
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }
  function part(head, kids, help) {
    return el("section", { class: "atlas-edit-part" }, [el("h3", { text: head }), help ? el("p", { class: "atlas-some", text: help }) : null].concat(kids).filter(Boolean));
  }
  var fieldN = 0;
  function field(label, input, help) {
    if (!input.id) input.id = "atlas-f" + (++fieldN);
    return el("div", { class: "field" }, [el("label", { for: input.id, text: label }), input, help ? el("span", { class: "help", text: help }) : null].filter(Boolean));
  }
  function text(value, hint, long) {
    var x = el(long ? "textarea" : "input", long ? { rows: "3", placeholder: hint || "" } : { type: "text", placeholder: hint || "" });
    x.value = value || "";
    return x;
  }
  function select(options, chosen) {
    var x = el("select");
    options.forEach(function (o) { x.appendChild(el("option", { value: o[0], text: o[1] })); });
    x.value = chosen === undefined ? options[0][0] : String(chosen);
    return x;
  }
  function check(label, on) {
    var x = el("input", { type: "checkbox", id: "atlas-f" + (++fieldN) });
    x.checked = !!on;
    return { input: x, el: el("div", { class: "field check" }, [x, el("label", { for: x.id, text: label })]) };
  }
  function saveButton(label, run, done) {
    var said = el("span", { class: "atlas-edit-said", role: "alert" });
    var b = el("button", { type: "button", class: "btn primary", text: label, onclick: function () {
      var change;
      said.textContent = "";
      try { change = run(); } catch (e) { said.textContent = e.message; return; }
      if (!change) return;
      b.disabled = true;
      send(run).then(function (r) { b.disabled = false; if (r.error) said.textContent = r.error; else if (done) done(); });
    } });
    return el("div", { class: "atlas-edit-save" }, [b, said]);
  }

  // ------------------------------------------------------------------ saving
  var toast = null, gone = null, opened = null, refresh = null;
  function told(r) {
    if (!toast) document.body.appendChild(toast = el("div", { class: "atlas-toast", role: "status" }));
    clearTimeout(gone);
    toast.replaceChildren(el("span", { text: "Saved. " + r.said }), el("button", { type: "button", class: "btn small", text: "Undo", onclick: function () { restore(r.version - 1, r.version); } }),
      el("button", { type: "button", class: "btn small", text: "OK", onclick: function () { toast.hidden = true; } }));
    toast.hidden = false;
    gone = setTimeout(function () { toast.hidden = true; }, 15000);
  }
  function after(r) {
    if (r.error) return r;
    told(r);
    KINDS = null;
    var what = now, mine = opened;
    busy = A.reload().then(function (d) {                              // the panel follows what it is opened on; what is being written in it stays
      if (!what || now !== what || opened !== mine) return;
      if (what === "changes") changes();
      else if (what !== "value" && what !== "kind") return;
      else if (d && d.ref && d.type === what && mine) { Object.keys(d).forEach(function (k) { mine[k] = d[k]; }); title.textContent = "Edit " + (what === "kind" ? "the " + d.title.toLowerCase() : d.title); if (refresh) refresh(); }
      else close();
    });
    return r;
  }
  var busy = Promise.resolve();                                 // (a second save waits for the map as the first one left it)
  function send(change) {
    return busy.catch(function () {}).then(function () { return S.chat("POST", "map/edit", typeof change === "function" ? change() : change); }).then(after);
  }
  function restore(version, live) {                            // (live: the version seen; what somebody saved since stays)
    return S.chat("POST", "map/restore", { version: version, live: live }).then(function (r) { if (r.error) window.alert(r.error); return after(r); });
  }
  function offers() {                                           // the kinds and the verbs the forms offer
    if (KINDS) return Promise.resolve();
    return S.chat("GET", "map/edits").then(function (d) { if (d.error) throw new Error(d.error); KINDS = d.kinds; VERBS = d.verbs; now_ = d; });
  }
  var now_ = null;
  function kinds(first) { return (first || []).concat(KINDS.map(function (k) { return [k.kind, k.label]; })); }
  function finder(hint, only, label) {                          // a thing of the map, looked for as in the page's search
    return S.picker({ single: true, placeholder: hint, label: label || hint, load: function (words) {
      return words.length < 2 ? [] : S.chat("GET", "map/find?q=" + encodeURIComponent(words)).then(function (d) {
        return (d.found || []).filter(function (r) { return !only || only.test(r.ref); }).map(function (r) { return { id: r.ref, label: r.name, hint: r.kind }; });
      });
    } });
  }

  // ------------------------------------------------------------------ the parts of the forms
  function placeForm(refs, kind, count, alike) {
    var to = select(kinds([["", "Choose\u2026"], ["-", "Nothing for the map: hide " + (count > 1 ? "them" : "it")]]), kind || ""), why = text("", "Optional: how do you know?"), some = (alike || []).map(function (r) { return r.slice(r.indexOf("/") + 1); });
    var too = some.length ? check("Also the " + (some.length > 1 ? some.length + " others" : "other one") + " written the same way: " + some.slice(0, 4).join(", ") + (some.length > 4 ? "\u2026" : ""), false) : null;
    return [field(count > 1 ? "These " + count + " names are" : "It belongs to", to), field("Why", why), too ? too.el : null, saveButton(kind && count === 1 ? "Save (or confirm)" : "Save", function () {
      if (!to.value) throw new Error("Choose what " + (count > 1 ? "they are." : "it is."));
      return { op: "place", refs: refs().concat(too && too.input.checked ? alike : []), kind: to.value === "-" ? "" : to.value, hide: to.value === "-", why: why.value };
    })];
  }
  function linkForm(d) {                                        // from the thing or the kind that is open, or between any two
    var a = d ? null : finder("The first one: a name of the map", null, "The first one"), b = finder(d && d.type === "kind" ? "A kind: queues, servers\u2026" : "A server, a queue, a metric, a dashboard\u2026", d && d.type === "kind" ? /^[^\/:]+$/ : null, "The other one");
    var says = text("", "uses, reads from, depends on\u2026"), why = text("", "Why, since when, how it works", true), none = check("There is no link between them: take it away", false);
    var list = el("datalist", { id: "atlas-verbs" }, VERBS.map(function (v) { return el("option", { value: v }); }));
    says.setAttribute("list", "atlas-verbs");
    none.input.addEventListener("change", function () { says.disabled = none.input.checked; });
    return [list, a ? field("From", a.el) : null, field(d ? d.title : "Does what", says, "In your own words. Known words are also said the other way round (uses, is used by)."), field(d ? "What" : "To", b.el), field("Explanation", why), none.el,
      saveButton("Add the link", function () {
        if ((a && !a.ids().length) || !b.ids().length) throw new Error("Choose what is linked.");
        return { op: "link", a: a ? a.ids()[0] : d.ref, b: b.ids()[0], says: says.value, why: why.value, hide: none.input.checked };
      }, function () { says.value = why.value = ""; says.disabled = none.input.checked = false; b.set([]); })].filter(Boolean);
  }
  function rows(list, make, add) {                              // lines that can be added and removed
    var all = el("div", { class: "atlas-edit-rows" }), kept = [];
    function one(x) {
      var r = make(x), line = el("div", { class: "atlas-edit-row" }, r.els.concat([el("button", { type: "button", class: "btn small", "aria-label": "Remove this line", text: "\u00D7", onclick: function () {
        kept.splice(kept.indexOf(r), 1); line.remove(); } })]));
      kept.push(r); all.appendChild(line);
      return r;
    }
    list.forEach(one);
    return { el: el("div", {}, [all, el("button", { type: "button", class: "btn small", text: add, onclick: function () { var r = one(null); r.focus(); } })]), values: function () { return kept.map(function (r) { return r.value(); }).filter(Boolean); } };
  }
  function fieldRows(d) {
    return rows((d.fields || []).map(function (f) { return [f.name, f.value]; }), function (x) {
      var n = text(x && x[0], "Owner"), v = text(x && x[1], "its value, or a link");
      n.setAttribute("aria-label", "Field"); v.setAttribute("aria-label", "Value"); n.className = "atlas-edit-name";
      return { els: [n, v], focus: function () { n.focus(); }, value: function () { return n.value.trim() && v.value.trim() ? [n.value, v.value] : null; } };
    }, "+ Field");
  }
  function metricRows(d) {
    return rows(d.hand.metrics, function (m) {
      var p = m ? null : finder("A metric or an index", /^(metric|index):/), only = text(m && m.only, "only: STATUS=FAILED");
      only.setAttribute("aria-label", "Condition"); only.className = "atlas-edit-only";
      return { els: [m ? el("span", { class: "atlas-edit-fixed", text: m.of.replace(":", " ") }) : p.el, only], focus: function () { p.el.querySelector("input").focus(); }, value: function () {
        var of = m ? m.of : p.ids()[0];
        return of ? Object.assign({}, m && m.calculate ? { calculate: m.calculate } : {}, { of: of, only: only.value }) : null;
      } };
    }, "+ Metric to check");
  }
  function handLinks(d) {                                       // written again after each save
    var place = el("div");
    refresh = function () { place.replaceChildren.apply(place, [handList(d)].filter(Boolean)); };
    refresh();
    return place;
  }
  function handList(d) {
    var mine = [];
    (d.groups || []).forEach(function (g) { if (g.by_hand) g.items.forEach(function (i) { mine.push([g, i]); }); });
    return mine.length ? el("ul", { class: "atlas-edit-list" }, mine.map(function (x) {
      return el("li", {}, [el("span", { text: x[0].verb + " " + x[1].name }), S.sureButton("Remove", function () { send({ op: "link", a: d.ref, b: x[1].ref, hide: true }).then(function (r) { if (r.error) window.alert(r.error); }); },
        { ask: "Remove this link?", yes: "Remove", detail: "The two are no longer linked on the map, whatever the data show." })]);
    })) : null;
  }

  // ------------------------------------------------------------------ one thing, one kind
  function thing(d) {
    var about = text(d.about, "What it is, in one or two sentences", true), also = text((d.also || []).join(", "), "WEB-FRONT, old-srv-7"), f = fieldRows(d), m = metricRows(d);
    open("Edit " + d.title, [
      part("What it is", placeForm(function () { return [d.ref]; }, d.kind_ref, 1, d.alike).filter(Boolean), "Wrong kind, or to confirm? Say it here: the next learning keeps it."),
      part("What is known of it", [field("Description", about), field("Other names", also, "Separated by commas. The search and the chat know it by these too."),
        el("div", { class: "field" }, [el("label", { text: "Fields" }), f.el]),
        el("div", { class: "field" }, [el("label", { text: "Metrics to check" }), m.el, el("span", { class: "help", text: "Read for " + d.title + " alone when it is opened, and when the chat is asked about it. None set: nothing is read." })]),
        saveButton("Save", function () { return { op: "describe", ref: d.ref, seen: d.hand.seen || null, about: about.value, also: also.value.split(","), fields: f.values(), metrics: m.values() }; })]),
      part("Linked to", [handLinks(d)].concat(linkForm(d)))], "value");
  }
  function kind(d) {
    var name = text(d.title), column = select(COLUMNS.map(function (c, i) { return [i, c]; }), d.column), pin = check("Always on the first page", d.hand.pin), hide = check("Not on the map", false);
    var names = text("", "One on each line", true), like = text("", "*_proxy_*"), likeTo = select(kinds([["", "Choose\u2026"], ["-", "Nothing for the map: hide them"]]), ""), about = text(d.about, "What this kind is here", true), m = metricRows(d);
    open("Edit the " + d.title.toLowerCase(), [
      part("The kind", [field("Name", name), field("Place on the map", column), pin.el, hide.el, saveButton("Save", function () {
        return { op: "kind", ref: d.ref, seen: d.hand.seen || null, title: name.value === d.title && !d.hand.title ? null : name.value, column: +column.value === d.column ? null : column.value, pin: pin.input.checked, hide: hide.input.checked }; })]),
      part("Names the data do not show", [field("Add", names), saveButton("Add them", function () { return { op: "add", kind: d.ref, names: names.value }; }, function () { names.value = ""; })]),
      part("Names that are something else", [field("Those written like", like), field("They are", likeTo), saveButton("Save", function () {
        if (!likeTo.value) throw new Error("Choose what they are.");
        return { op: "like", kind: d.ref, like: like.value, to: likeTo.value === "-" ? "" : likeTo.value, hide: likeTo.value === "-" }; })],
        "For many names at once, those to come too. * stands for anything. To choose them one by one: Select, in the list under the map."),
      part("Each of them", [field("Description", about), el("div", { class: "field" }, [el("label", { text: "Metrics to check" }), m.el, el("span", { class: "help", text: "Read for the one that is opened, whichever it is." })]),
        saveButton("Save", function () { return { op: "describe", ref: d.ref, seen: d.hand.seen || null, about: about.value, metrics: m.values() }; })]),
      part("Linked to", linkForm(d)),
      d.holders.length ? part("Read in", d.holders.map(function (h) {
        var to = select(kinds([["-", "Nothing for the map"]]), d.ref);
        to.setAttribute("aria-label", "What " + h.name + " holds");
        to.addEventListener("change", function () { send({ op: "holder", how: h.how, name: h.name, parent: h.parent, kind: to.value === "-" ? "" : to.value, hide: to.value === "-" }).then(function (r) { if (r.error) { window.alert(r.error); to.value = d.ref; } }); });
        return el("div", { class: "atlas-edit-row holder" }, [el("span", {}, [el("b", { text: h.name }), " " + (h.how === "field" ? "in " + h.parent : "(label)"), el("span", { class: "atlas-some", text: " " + h.examples.join(", ") })]), to]);
      }), "The labels and the fields these names come from. One that holds something else is said here, once for all its names.") : null], "kind");
  }
  function edit(d) {
    refresh = null;
    return offers().then(function () { if (d.type === "value") thing(d); else if (d.type === "kind") kind(d); opened = d; }).catch(function (e) { window.alert(e.message); });
  }

  // ------------------------------------------------------------------ what is added, what was changed
  function add() {
    offers().then(function () {
      var to = select(kinds(), KINDS.some(function (k) { return k.kind === "servers"; }) ? "servers" : undefined), names = text("", "One on each line", true), why = text("", "Optional");
      var called = text("", "Sites, Contracts, Desks\u2026"), column = select(COLUMNS.map(function (c, i) { return [i, c]; }), 2), from = text("", "SITE, region\u2026"), first = text("", "Paris\nLyon", true);
      open("Add to the map", [
        part("A server, an application, a component\u2026", [field("It is one of the", to), field("Names", names), field("Why", why), saveButton("Add", function () { return { op: "add", kind: to.value, names: names.value, why: why.value }; }, function () { names.value = why.value = ""; })]),
        part("A link", linkForm(null)),
        part("A new kind of things", [field("Name", called), field("Place on the map", column), field("Its names are in the label or the field", from, "Leave it empty to write them yourself."), field("Names", first),
          saveButton("Add the kind", function () { return { op: "new_kind", title: called.value, column: column.value, source: from.value, names: first.value }; }, function () { called.value = from.value = first.value = ""; })])], "add");
    }).catch(function (e) { window.alert(e.message); });
  }
  function changes() {
    KINDS = null;
    offers().then(function () {
      var d = now_, filter = el("input", { type: "search", placeholder: "Filter the changes", "aria-label": "Filter the changes" }), list = el("ul", { class: "atlas-edit-list" });
      function show() {
        var q = filter.value.trim().toLowerCase(), some = d.changes.filter(function (c) { return !q || (c.text + " " + c.why + " " + c.by).toLowerCase().indexOf(q) >= 0; });
        list.replaceChildren.apply(list, some.slice(0, 200).map(function (c) {
          return el("li", {}, [el("span", {}, [c.ref ? el("a", { href: "#" + encodeURI(c.ref), text: c.text }) : c.text, c.why ? ": " + c.why : "", el("span", { class: "atlas-some", text: " " + [c.by, S.when(c.at)].filter(Boolean).join(", ") + (c.lost ? " \u00B7 not in the data now" : "") })]),
            S.sureButton("Take back", function () { send({ op: "forget", part: c.part, key: c.key }).then(function (r) { if (r.error) window.alert(r.error); }); }, { ask: "Take this change back?", yes: "Take back", detail: "The map says again what the data say." })]);
        }));
        if (some.length > 200) list.appendChild(el("li", { class: "atlas-some", text: "and " + (some.length - 200) + " more: filter them" }));
      }
      filter.addEventListener("input", show); show();
      open("Changed by hand", [
        part(d.changes.length ? d.changes.length + (d.changes.length > 1 ? " changes hold" : " change holds") : "Nothing was changed by hand", [d.changes.length > 8 ? filter : null, list], d.changes.length ? "" : "The map is what the data, the dashboards and the documents say."),
        d.versions.length ? part("History", [el("ul", { class: "atlas-edit-list" }, d.versions.map(function (v, i) {
          return el("li", {}, [el("span", {}, [v.said, el("span", { class: "atlas-some", text: " " + [v.by, S.when(v.at)].filter(Boolean).join(", ") })]), i ? S.sureButton("Back to here", function () { restore(v.version, d.versions[0].version); }, { ask: "Go back to this moment?", yes: "Go back", detail: "The changes made since are taken back. They stay in this history." }) : el("span", { class: "atlas-some", text: "now" })]);
        }))]) : null], "changes");
    }).catch(function (e) { window.alert(e.message); });
  }

  // ------------------------------------------------------------------ many names at once, in the list of a kind
  function selecting(d, bar, shown, redraw) {
    var chosen = {}, on = false;
    function n() { return Object.keys(chosen).length; }
    function paint() {
      if (!on) { bar.replaceChildren(el("button", { type: "button", class: "btn small", text: "Select", onclick: function () { on = true; offers().then(function () { paint(); redraw(); }); } })); return; }
      var to = select(kinds([["", "They are\u2026"], ["-", "Nothing for the map: hide"]]), ""), said = el("span", { class: "atlas-edit-said", role: "alert" });
      to.setAttribute("aria-label", "What the selected names are");
      bar.replaceChildren(el("b", { text: n() + " selected" }), el("button", { type: "button", class: "btn small", text: "All those shown", onclick: function () { shown().forEach(function (r) { chosen[r] = true; }); paint(); redraw(); } }), to,
        el("button", { type: "button", class: "btn small primary", text: "Save", onclick: function () {
          if (!n() || !to.value) { said.textContent = !n() ? "Choose names first." : "Choose what they are."; return; }
          send({ op: "place", refs: Object.keys(chosen), kind: to.value === "-" ? "" : to.value, hide: to.value === "-" }).then(function (r) { if (r.error) said.textContent = r.error; });
        } }), el("button", { type: "button", class: "btn small", text: "Cancel", onclick: function () { on = false; chosen = {}; paint(); redraw(); } }), said);
    }
    paint();
    return { on: function () { return on; }, has: function (ref) { return !!chosen[ref]; }, turn: function (ref) { if (chosen[ref]) delete chosen[ref]; else chosen[ref] = true; paint(); } };
  }

  A.edit = { open: edit, add: add, changes: changes, close: close, selecting: selecting, confirm: function (d) { return send({ op: "place", refs: [d.ref], kind: d.kind_ref }); } };
})();
