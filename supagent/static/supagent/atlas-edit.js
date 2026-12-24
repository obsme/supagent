/* supagent Map, changed by hand (0.16.0): one panel at the side, the same for a thing, a kind, a link, what is added and the
   list of what was changed. Every save is one change with its author; "Undo" is always one click away. (0.16.1) A thing's form has
   one Save for all that is written in it and one Delete; the page then shows the result, and what the learning makes of it. Only for who may
   write the knowledge (AI Editor, AI Admin); the server checks it again. */
(function () {
  "use strict";
  var S = window.supagent, A = S && S.atlas, el = S && S.el;
  if (!A || !S.canEdit) return;
  var KINDS = null, VERBS = [], box = null, title = null, body = null, foot = null, back = null, now = null;
  var COLUMNS = ["Who: teams, customers", "What: applications, services", "With what: jobs, queues, components", "In what: clusters, databases", "Where: servers"];

  // ------------------------------------------------------------------ the panel
  function panel() {
    if (box) return;
    title = el("h2", { id: "atlas-edit-h", tabindex: "-1" });
    body = el("div", { class: "atlas-edit-body" }); foot = el("div", { class: "atlas-edit-foot", hidden: "" });
    box = el("aside", { class: "atlas-edit", role: "dialog", "aria-labelledby": "atlas-edit-h", hidden: "" }, [
      el("div", { class: "atlas-edit-h" }, [title, el("button", { type: "button", class: "btn small", text: "Close", onclick: close })]), body, foot]);
    box.addEventListener("keydown", function (e) { if (e.key === "Escape" && !e.defaultPrevented) close(); });
    document.body.appendChild(box);
  }
  function open(text, parts, what, end) {
    panel();
    if (box.hidden) back = document.activeElement;
    title.textContent = text; now = what; opened = null;
    body.replaceChildren.apply(body, parts.filter(Boolean));
    foot.hidden = !end; foot.replaceChildren.apply(foot, end || []);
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
  function saveButton(label, run, done, where) {               // (busy until the page shows the result: 0.16.1)
    var said = el("span", { class: "atlas-edit-said", role: "alert" });
    var b = el("button", { type: "button", class: "btn primary", text: label, onclick: function () {
      said.textContent = "";
      try { if (!run()) return; } catch (e) { said.textContent = e.message; return; }
      b.disabled = true; b.textContent = "Saving\u2026";
      function end(x) { b.disabled = false; b.textContent = label; if (x) said.textContent = x; }
      send(run, where).then(function (r) {
        if (r.error) { end(r.error); return; }
        return busy.catch(function () {}).then(function () { end(""); if (done) done(r); });
      }).catch(function (e) { end(String(e.message || e)); });
    } });
    return el("div", { class: "atlas-edit-save" }, [b, said]);
  }
  function deleteButton(label, name, change) {
    return S.sureButton(label, function () { send(change, "there").then(function (r) { if (r.error) window.alert(r.error); else close(); }); },
      { cls: "btn danger", ask: "Delete " + name + " from the map?", yes: "Delete", detail: "Your data are not touched. The next learning does not bring it back; Undo does, and so does \u201cChanged by hand\u201d." });
  }

  // ------------------------------------------------------------------ saving
  var toast = null, gone = null, opened = null, refresh = null;
  function told(r) {                                           // what was saved, what the learning makes of it, what it asks
    if (!toast) document.body.appendChild(toast = el("div", { class: "atlas-toast", role: "status" }));
    clearTimeout(gone);
    var acts = [r.same ? null : el("button", { type: "button", class: "btn small", text: "Undo", onclick: function () { restore(r.version - 1, r.version); } }),
      el("button", { type: "button", class: "btn small", text: "OK", onclick: function () { toast.hidden = true; } })].filter(Boolean);
    toast.replaceChildren.apply(toast, [el("div", { class: "atlas-toast-line" }, [el("span", { text: (r.same ? "" : "Saved. ") + r.said }), el("span", { class: "atlas-toast-acts" }, acts)]),
      r.followed ? el("p", { text: "Learned: " + r.followed }) : null, r.ask ? question(r.ask, function () { toast.hidden = true; }) : null].filter(Boolean));
    toast.hidden = false;
    gone = setTimeout(function () { toast.hidden = true; }, r.ask ? 60000 : 15000);
  }
  function question(q, done) {                                 // what the learning asks after a correction: one click
    function answer(yes) { return function () { send({ op: "answer", kind: q.from, mark: q.mark, yes: yes }).then(function (r) { if (r.error) window.alert(r.error); }); if (done) done(); }; }
    return el("div", { class: "atlas-question" }, [el("span", {}, [el("b", { text: q.said + "?" }), el("span", { class: "atlas-some", text: " " + q.why.charAt(0).toUpperCase() + q.why.slice(1) })]),
      el("span", { class: "atlas-toast-acts" }, [el("button", { type: "button", class: "btn small primary", text: "Yes", onclick: answer(true) }), el("button", { type: "button", class: "btn small", text: "No", onclick: answer(false) })])]);
  }
  function after(r, where) {                                   // `where` "there": the page goes to what was changed; else it stays
    if (r.error) return r;
    told(r);
    KINDS = null;
    var what = now, mine = opened;
    busy = (where && r.ref !== undefined && r.ref !== A.here() ? A.move(r.ref, where === "new") : A.reload()).then(function (d) {      // the panel follows what it is opened on; what is being written in it stays
      if (!what || now !== what || opened !== mine) return;
      if (what === "changes") changes();
      else if (what !== "value" && what !== "kind") return;
      else if (d && d.ref && d.type === what && mine) arrived(d);
      else close();
    });
    return r;
  }
  function arrived(d) {                                        // the thing that is open was read again
    if (!opened || !box || box.hidden || opened.type !== d.type) return;
    if (opened !== d) { Object.keys(opened).forEach(function (k) { if (!(k in d)) delete opened[k]; }); Object.keys(d).forEach(function (k) { opened[k] = d[k]; }); }
    title.textContent = "Edit " + (d.type === "kind" ? "the " + d.title.toLowerCase() : d.title);
    if (refresh) refresh();
  }
  var busy = Promise.resolve();                                 // (a second save waits for the map as the first one left it)
  function send(change, where) {
    return busy.catch(function () {}).then(function () { return S.chat("POST", "map/edit", typeof change === "function" ? change() : change); }).then(function (r) { return after(r, where); });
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
  function finder(hint, only, label, fresh) {                   // a thing of the map, looked for as in the page's search; `fresh`: one that is not there yet can be added
    return S.picker({ single: true, placeholder: hint, label: label || hint, load: function (words) {
      return words.length < 2 ? [] : S.chat("GET", "map/find?q=" + encodeURIComponent(words)).then(function (d) {
        var some = (d.found || []).filter(function (r) { return !only || only.test(r.ref); }).map(function (r) { return { id: r.ref, label: r.name, hint: r.kind }; });
        var same = some.some(function (r) { return r.label.toLowerCase() === words.trim().toLowerCase(); });
        return !fresh || same ? some : some.concat(KINDS.map(function (k) { return { id: "new:" + k.kind + "/" + words.trim(), label: "+ Add \u201c" + words.trim() + "\u201d", hint: "new, one of the " + k.label.toLowerCase() }; }));
      });
    } });
  }
  function other(id) {                                          // what was chosen in a finder, for the server
    if (id.indexOf("new:") !== 0) return { b: id };
    var i = id.indexOf("/");
    return { "new": { kind: id.slice(4, i), name: id.slice(i + 1) } };
  }
  function verbs() { return el("datalist", { id: "atlas-verbs" }, VERBS.map(function (v) { return el("option", { value: v }); })); }
  function linkRows(first) {                                    // "belongs to | an application | why", as many as wanted
    var all = rows([], function () {
      var says = text("belongs to", "uses, runs on\u2026"), b = finder("An application, a server, a team\u2026", null, "Linked to", true), why = text("", "Why (optional)");
      says.setAttribute("list", "atlas-verbs"); says.setAttribute("aria-label", "What it does with it"); why.setAttribute("aria-label", "Why");
      return { els: [el("div", { class: "atlas-edit-link" }, [says, b.el, why])], focus: function () { b.el.querySelector("input").focus(); },
        value: function () { return b.ids().length ? Object.assign({ says: says.value, why: why.value }, other(b.ids()[0])) : null; } };
    }, "+ Another link");
    if (first) all.add();
    return all;
  }

  // ------------------------------------------------------------------ the parts of the forms
  function linkForm(d) {                                        // from the kind that is open, or between any two
    var a = d ? null : finder("The first one: a name of the map", null, "The first one"), b = finder(d ? "A kind: queues, servers\u2026" : "A server, a queue, a metric, a dashboard\u2026", d ? /^[^\/:]+$/ : null, "The other one", !d);
    var says = text("", "uses, reads from, depends on\u2026"), why = text("", "Why, since when, how it works", true);
    says.setAttribute("list", "atlas-verbs");
    return [d ? verbs() : null, a ? field("From", a.el) : null, field(d ? d.title : "Does what", says, "In your own words. Known words are also said the other way round (uses, is used by)."), field(d ? "What" : "To", b.el), field("Explanation", why),
      saveButton("Add the link", function () {
        if ((a && !a.ids().length) || !b.ids().length) throw new Error("Choose what is linked.");
        return Object.assign({ op: "link", a: a ? a.ids()[0] : d.ref, b: "", says: says.value, why: why.value }, other(b.ids()[0]));
      }, function () { says.value = why.value = ""; b.set([]); })].filter(Boolean);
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
    return { el: el("div", {}, [all, el("button", { type: "button", class: "btn small", text: add, onclick: function () { var r = one(null); r.focus(); } })]), add: function () { one(null); }, values: function () { return kept.map(function (r) { return r.value(); }).filter(Boolean); } };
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
  function known(d) {                                           // every link that is there, read or written: each can be removed; written again after each save
    var place = el("div");
    function cut(name, other, all) {
      return S.sureButton(all ? "Remove all" : "Remove", function () { send({ op: "link", a: d.ref, b: other, hide: true }).then(function (r) { if (r.error) window.alert(r.error); }); },
        { ask: all ? "No link with any of the " + name + "?" : "Remove the link with " + name + "?", yes: "Remove", detail: "They are no longer linked on the map, whatever the data show. Undo puts it back." });
    }
    function line(says, name, act, cls) { return el("li", { class: cls || "" }, [el("span", {}, [says ? el("span", { class: "atlas-some", text: says + " " }) : "", name]), act]); }
    refresh = function () {
      var out = [];
      (d.groups || []).forEach(function (g) {
        if (!g.items.length) return;
        if (g.kind && !g.by_hand) out.push(line(g.verb, g.label + " (" + S.num(g.total) + ")", cut(g.label.toLowerCase(), g.kind, true), "head"));
        g.items.forEach(function (i) { out.push(line(g.by_hand ? "\u270E " + g.verb : "", i.name, cut(i.name, i.ref), g.by_hand ? "" : "sub")); });
      });
      (d.type === "kind" ? d.links || [] : []).forEach(function (x) { out.push(line(x.verb, x.label, cut(x.label.toLowerCase(), x.kind))); });
      place.replaceChildren.apply(place, [out.length ? el("ul", { class: "atlas-edit-list links" }, out) : null, d.pending ? el("p", { class: "atlas-some", text: "Reading its links in the data\u2026" }) : null].filter(Boolean));
    };
    refresh();
    return place;
  }

  // ------------------------------------------------------------------ one thing, one kind
  function thing(d) {
    var name = text(d.title), about = text(d.about, "What it is, in one or two sentences", true), also = text((d.also || []).join(", "), "WEB-FRONT, old-srv-7"), f = fieldRows(d), m = metricRows(d), l = linkRows(true);
    var list = kinds(), to = select(list.some(function (k) { return k[0] === d.kind_ref; }) ? list : [[d.kind_ref, d.kind]].concat(list), d.kind_ref), why = text("", "How do you know? (optional)"), some = (d.alike || []).map(function (r) { return r.slice(r.indexOf("/") + 1); });
    var too = check("Also the " + (some.length > 1 ? some.length + " others" : "other one") + " written the same way: " + some.slice(0, 4).join(", ") + (some.length > 4 ? "\u2026" : ""), false);
    var right = d.proof && d.proof.level !== "hand" ? check("This is right: keep it, whatever the next learning finds", false) : null, whyBox = field("Why", why);
    var was = { about: about.value, also: also.value, fields: JSON.stringify(f.values()), metrics: JSON.stringify(m.values()) };
    function moved() {
      var other = to.value !== d.kind_ref;
      if (right) right.el.hidden = other;
      too.el.hidden = !some.length || !(other || (right && right.input.checked)); whyBox.hidden = !(other || (right && right.input.checked));
    }
    to.addEventListener("change", moved); if (right) right.input.addEventListener("change", moved);
    moved();
    function change() {
      var b = { op: "thing", ref: d.ref, seen: d.hand.seen || null }, links = l.values(), none = true;
      function put(key, value) { b[key] = value; none = false; }
      if (name.value.trim() !== d.title && (name.value.trim() || d.in_data)) put("title", name.value.trim() || d.in_data);
      if (to.value !== d.kind_ref || (right && right.input.checked)) { put("kind", to.value); b.why = why.value; if (!too.el.hidden && too.input.checked) b.alike = d.alike; }
      if (about.value !== was.about) put("about", about.value);
      if (also.value !== was.also) put("also", also.value.split(","));
      if (JSON.stringify(f.values()) !== was.fields) put("fields", f.values());
      if (JSON.stringify(m.values()) !== was.metrics) put("metrics", m.values());
      if (links.length) put("links", links);
      if (none) throw new Error("Nothing was changed yet.");
      return b;
    }
    open("Edit " + d.title, [verbs(),
      part("Name", [field("Its name here", name, d.in_data ? "In the data: " + d.in_data + ". Empty: that name again." : "Change it as you call it. The data keep theirs: its links and metrics are still read, and both names find it.")]),
      part("What it is", [field("It is one of the", to, "Wrong? Choose the right kind: the next learning keeps it, and learns from it."), right ? right.el : null, too.el, whyBox]),
      part("Linked to", [l.el, el("h4", { text: "Its links now" }), known(d)], "Say what it belongs to, uses or runs on. Not on the map yet? Type its name: it is added with the link."),
      part("What is known of it", [field("Description", about), field("Other names", also, "Separated by commas. The search and the chat know it by these too."),
        el("div", { class: "field" }, [el("label", { text: "Fields" }), f.el]),
        el("div", { class: "field" }, [el("label", { text: "Metrics to check" }), m.el, el("span", { class: "help", text: "Read for " + d.title + " alone when it is opened, and when the chat is asked about it. None set: nothing is read." })])])], "value",
      [saveButton("Save", change, close, "there"), deleteButton("Delete from the map\u2026", d.title, { op: "delete", refs: [d.ref] })]);
  }
  function kind(d) {
    var name = text(d.title), column = select(COLUMNS.map(function (c, i) { return [i, c]; }), d.column), pin = check("Always on the first page", d.hand.pin);
    var names = text("", "One on each line", true), like = text("", "*_proxy_*"), likeTo = select(kinds([["", "Choose\u2026"], ["-", "Nothing for the map: delete them"]]), ""), about = text(d.about, "What this kind is here", true), m = metricRows(d);
    open("Edit the " + d.title.toLowerCase(), [
      part("The kind", [field("Name", name), field("Place on the map", column), pin.el, saveButton("Save", function () {
        return { op: "kind", ref: d.ref, seen: d.hand.seen || null, title: name.value === d.title && !d.hand.title ? null : name.value, column: +column.value === d.column ? null : column.value, pin: pin.input.checked }; })]),
      part("Add names", [field("Names the data do not show, or have elsewhere", names), saveButton("Add them", function () { return { op: "add", kind: d.ref, names: names.value }; }, function () { names.value = ""; })]),
      part("Names that are something else", [field("Those written like", like), field("They are", likeTo), saveButton("Save", function () {
        if (!likeTo.value) throw new Error("Choose what they are.");
        return { op: "like", kind: d.ref, like: like.value, to: likeTo.value === "-" ? "" : likeTo.value, hide: likeTo.value === "-" }; }, function () { like.value = ""; likeTo.value = ""; })],
        "For many names at once, those to come too. * stands for anything. To choose them one by one: Select, in the list under the map."),
      part("Each of them", [field("Description", about), el("div", { class: "field" }, [el("label", { text: "Metrics to check" }), m.el, el("span", { class: "help", text: "Read for the one that is opened, whichever it is." })]),
        saveButton("Save", function () { return { op: "describe", ref: d.ref, seen: d.hand.seen || null, about: about.value, metrics: m.values() }; })]),
      part("Linked to", linkForm(d).concat([el("h4", { text: "Its links now" }), known(d)])),
      d.holders.length ? part("Read in", d.holders.map(function (h) {
        var to = select(kinds([["-", "Nothing for the map"]]), d.ref);
        to.setAttribute("aria-label", "What " + h.name + " holds");
        to.addEventListener("change", function () { send({ op: "holder", how: h.how, name: h.name, parent: h.parent, kind: to.value === "-" ? "" : to.value, hide: to.value === "-" }).then(function (r) { if (r.error) { window.alert(r.error); to.value = d.ref; } }); });
        return el("div", { class: "atlas-edit-row holder" }, [el("span", {}, [el("b", { text: h.name }), " " + (h.how === "field" ? "in " + h.parent : "(label)"), el("span", { class: "atlas-some", text: " " + h.examples.join(", ") })]), to]);
      }), "The labels and the fields these names come from. One that holds something else is said here, once for all its names.") : null], "kind",
      [deleteButton("Delete this kind\u2026", "the " + d.title.toLowerCase(), { op: "delete", refs: [d.ref] })]);
  }
  function edit(d) {
    refresh = null;
    return offers().then(function () { if (d.type === "value") thing(d); else if (d.type === "kind") kind(d); opened = d; }).catch(function (e) { window.alert(e.message); });
  }

  // ------------------------------------------------------------------ what is added, what was changed
  function add(first, name) {                                   // `first`: the kind of the page it is asked from; `name`: what the search did not find
    offers().then(function () {
      var chosen = typeof first === "string" && first ? first : KINDS.some(function (k) { return k.kind === "servers"; }) ? "servers" : KINDS[0].kind;
      var to = select(kinds().concat([["+", "+ A new kind\u2026"]]), chosen), names = text(typeof name === "string" ? name : "", "One on each line", true), why = text("", "Optional"), l = linkRows(true);
      if (!to.value) to.value = "+";
      var called = text("", "Sites, Contracts, Desks\u2026"), column = select(COLUMNS.map(function (c, i) { return [i, c]; }), 2), from = text("", "SITE, region\u2026");
      var own = el("div", { class: "atlas-edit-new" }, [field("Name of the new kind", called), field("Place on the map", column), field("Its names are in the label or the field", from, "Optional: leave it empty to write the names yourself.")]);
      var links = el("div", {}, [el("div", { class: "field" }, [el("label", { text: "Linked to (optional)" }), l.el])]), whyBox = field("Why", why);
      function moved() { own.hidden = to.value !== "+"; links.hidden = whyBox.hidden = to.value === "+"; }
      to.addEventListener("change", moved); moved();
      open("Add to the map", [verbs(),
        part("What is missing", [field("Names", names), field("What they are", to), own, links, whyBox], "A server, an application, a component\u2026 that the data do not show, or that is in the wrong place."),
        el("details", { class: "atlas-edit-part" }, [el("summary", { text: "Only a link between two names of the map" })].concat(linkForm(null)))], "add",
        [saveButton("Add", function () {
          return to.value === "+" ? { op: "new_kind", title: called.value, column: column.value, source: from.value, names: names.value } : { op: "add", kind: to.value, names: names.value, why: why.value, links: l.values() };
        }, close, "new")]);
      names.focus({ preventScroll: true });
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
        d.asks.length ? part(d.asks.length > 1 ? "Questions" : "A question", d.asks.map(function (q) { return question(q); }), "What your corrections would change too. Nothing moves before you say yes.") : null,
        part(d.changes.length ? d.changes.length + (d.changes.length > 1 ? " changes hold" : " change holds") : "Nothing was changed by hand", [d.changes.length > 8 ? filter : null, list], d.changes.length ? "" : "The map is what the data, the dashboards and the documents say."),
        d.followed.length ? part("Learned from them", [el("ul", { class: "atlas-edit-list" }, d.followed.map(function (x) {
          return el("li", {}, [el("span", {}, [x.names.slice(0, 6).join(", ") + (x.names.length > 6 ? " and " + (x.names.length - 6) + " more" : "") + ": " + x.label.toLowerCase(), el("span", { class: "atlas-some", text: " " + x.why })]), el("a", { class: "btn small", href: "#" + x.to, text: "See" })]); }))],
          "Names that followed your corrections. One is wrong? Open it and say what it is: that counts more.") : null,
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
      var to = select(kinds([["", "They are\u2026"]]), ""), said = el("span", { class: "atlas-edit-said", role: "alert" });
      to.setAttribute("aria-label", "What the selected names are");
      bar.replaceChildren(el("b", { text: n() + " selected" }), el("button", { type: "button", class: "btn small", text: "All those shown", onclick: function () { shown().forEach(function (r) { chosen[r] = true; }); paint(); redraw(); } }), to,
        el("button", { type: "button", class: "btn small primary", text: "Save", onclick: function () {
          if (!n() || !to.value) { said.textContent = !n() ? "Choose names first." : "Choose what they are."; return; }
          send({ op: "place", refs: Object.keys(chosen), kind: to.value }).then(function (r) { if (r.error) said.textContent = r.error; });
        } }), S.sureButton("Delete\u2026", function () {
          if (!n()) { said.textContent = "Choose names first."; return; }
          send({ op: "delete", refs: Object.keys(chosen) }).then(function (r) { if (r.error) said.textContent = r.error; });
        }, { cls: "btn small danger", ask: function () { return "Delete the " + n() + " selected from the map?"; }, yes: "Delete", detail: "Your data are not touched. Undo brings them back." }), el("button", { type: "button", class: "btn small", text: "Cancel", onclick: function () { on = false; chosen = {}; paint(); redraw(); } }), said);
    }
    paint();
    return { on: function () { return on; }, has: function (ref) { return !!chosen[ref]; }, turn: function (ref) { if (chosen[ref]) delete chosen[ref]; else chosen[ref] = true; paint(); } };
  }

  A.edit = { open: edit, add: add, changes: changes, close: close, selecting: selecting, arrived: arrived, send: send, offers: offers, question: question, counted: null,
    kindSelect: function (first) { return select(kinds([["", first]]), ""); }, confirm: function (d) { return send({ op: "place", refs: [d.ref], kind: d.kind_ref }); } };
})();
