/* supagent Map, the names in one list (0.16.1): those to confirm, or all, whatever their kind. Narrow them, tick them (or take all
   that match), then say what they are, confirm them where they are, or delete them. Read just after atlas-edit.js. */
(function () {
  "use strict";
  var S = window.supagent, el = S.el, A = S.atlas, box = document.getElementById("atlas-names");
  if (!A || !A.edit || !box) return;
  var F = { which: "confirm", q: "", kind: "", "in": "" }, chosen = {}, every = false, data = null, rows = [], seq = 0, timer = null, bar = null, list = null, head = null;
  function n(x) { return S.num(x); }
  function count() { return every ? data.total : Object.keys(chosen).length; }
  function forget() { chosen = {}; every = false; }
  function query(offset) { return "map/names?" + Object.keys(F).map(function (k) { return k + "=" + encodeURIComponent(F[k]); }).join("&") + "&offset=" + (offset || 0); }
  function choice(label, options, value, set) {
    var x = el("select", { "aria-label": label }, options.map(function (o) { return el("option", { value: o[0], text: o[1] }); }));
    x.value = value;
    x.addEventListener("change", function () { set(x.value); forget(); read(); });
    return x;
  }
  function read(more) {
    var mine = ++seq;
    if (!more) box.setAttribute("aria-busy", "true");
    return S.chat("GET", query(more ? rows.length : 0)).then(function (d) {
      if (mine !== seq) return null;
      if (d.making) { return new Promise(function (ok) { setTimeout(ok, 1000); }).then(function () { return mine === seq ? read(more) : null; }); }
      if (d.error) throw new Error(d.error);
      box.removeAttribute("aria-busy");
      rows = more ? rows.concat(d.names) : d.names; data = d;
      if (A.edit.counted) A.edit.counted(d.to_confirm);
      draw();
      return d;
    }).catch(function (e) { if (mine === seq) { box.removeAttribute("aria-busy"); box.replaceChildren(el("p", { class: "atlas-wait", text: String(e.message || e) })); head = null; } });
  }
  function save(change, said) {                               // one change for all that is chosen: a list, or the filters themselves
    var what = every ? { match: { which: F.which, q: F.q, kind: F.kind, "in": F["in"] } } : { refs: Object.keys(chosen) };
    said.textContent = "Saving\u2026";
    bar.querySelectorAll("button, select").forEach(function (b) { b.disabled = true; });
    A.edit.send(Object.assign(what, change)).then(function (r) {
      if (r.error) { paint(); bar.querySelector(".atlas-edit-said").textContent = r.error; return; }
      forget(); read();
    }).catch(function (e) { paint(); bar.querySelector(".atlas-edit-said").textContent = String(e.message || e); });
  }
  function paint() {                                          // the actions, for what is chosen
    var k = count(), said = el("span", { class: "atlas-edit-said", role: "alert" }), to = A.edit.kindSelect("They are\u2026");
    to.setAttribute("aria-label", "What the chosen names are");
    var same = every ? data.kinds.filter(function (x) { return !F.kind || x.kind === F.kind; }) : Object.keys(chosen).reduce(function (all, r) { var key = r.split("/")[0]; return all.some(function (x) { return x.kind === key; }) ? all : all.concat([{ kind: key, label: chosen[r] }]); }, []);
    var acts = [el("button", { type: "button", class: "btn small", text: "They are right", title: "Confirm each one where it is", onclick: function () { save({ op: "confirm" }, said); } }), to,
      el("button", { type: "button", class: "btn small primary", text: "Move", onclick: function () { if (!to.value) { said.textContent = "Choose what they are."; to.focus(); return; } save({ op: "place", kind: to.value }, said); } }),
      S.sureButton("Delete from the map\u2026", function () { save({ op: "delete" }, said); }, { cls: "btn small danger", ask: function () { return "Delete the " + n(k) + " chosen from the map?"; }, yes: "Delete", detail: "Your data are not touched. Undo brings them back." })];
    if (same.length === 1 && F.which === "confirm") acts[0].textContent = "Yes, " + same[0].label.toLowerCase();
    bar.replaceChildren.apply(bar, [el("b", { text: k ? n(k) + " chosen" : "Tick names, then say what they are" })].concat(k ? acts : [], [said]));
  }
  function line(i) {
    var on = every || !!chosen[i.ref], tick = el("input", { type: "checkbox", "aria-label": "Choose " + i.name });
    tick.checked = on;
    tick.addEventListener("change", function () {
      if (every) { every = false; rows.forEach(function (r) { chosen[r.ref] = r.label; }); }
      if (tick.checked) chosen[i.ref] = i.label; else delete chosen[i.ref];
      paint(); top();
    });
    return el("tr", {}, [el("td", {}, [tick]), el("td", {}, [el("a", { href: "#" + encodeURI(i.ref).replace(/#/g, "%23"), text: i.name }), i.in_data ? el("span", { class: "atlas-some", text: " in the data: " + i.in_data }) : ""]),
      el("td", {}, [i.label, i.doubt ? el("span", { class: "atlas-some", text: " to confirm" }) : ""]), el("td", { class: "atlas-some", text: i.places.join(", ") + (i.more ? " and " + i.more + " more" : "") }), el("td", { class: "atlas-some", text: i.why })]);
  }
  var all = null;
  function top() {                                            // the box over the ticks: what is shown, then all that matches
    var shown = rows.length && rows.every(function (r) { return every || chosen[r.ref]; });
    all.checked = !!shown; all.indeterminate = !shown && count() > 0;
    var wide = document.getElementById("atlas-names-all");
    wide.replaceChildren();
    if (shown && !every && data.total > rows.length) wide.append("The " + n(rows.length) + " shown are chosen. ", el("button", { type: "button", class: "btn small", text: "Choose all " + n(data.total), onclick: function () { every = true; paint(); top(); } }));
    else if (every) wide.append("All " + n(data.total) + " that match are chosen. ", el("button", { type: "button", class: "btn small", text: "None", onclick: function () { forget(); draw(); } }));
  }
  function draw() {
    var kinds = [["", "All kinds"]].concat(data.kinds.map(function (k) { return [k.kind, k.label + " (" + n(k.n) + ")"]; }));
    var places = [["", "Read anywhere"]].concat(data.places.map(function (p) { return [p["in"], p.label + " (" + n(p.n) + ")"]; }));
    if (F.kind && !data.kinds.some(function (k) { return k.kind === F.kind; })) kinds.push([F.kind, F.kind + " (0)"]);
    if (F["in"] && !data.places.some(function (p) { return p["in"] === F["in"]; })) places.push([F["in"], F["in"] + " (0)"]);
    var filters = [choice("Which names", [["confirm", "To confirm (" + n(data.to_confirm) + ")"], ["hand", "Said by hand"], ["all", "All the names"]], F.which, function (v) { F.which = v; }),
      choice("Kind", kinds, F.kind, function (v) { F.kind = v; F["in"] = ""; }), choice("Read in", places, F["in"], function (v) { F["in"] = v; })];
    if (!head) {
      var q = el("input", { type: "search", placeholder: "Filter the names", "aria-label": "Filter the names" });
      q.value = F.q;
      q.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { F.q = q.value.trim(); forget(); read(); }, 250); });
      all = el("input", { type: "checkbox", "aria-label": "Choose all those shown" });
      all.addEventListener("change", function () { every = false; rows.forEach(function (r) { if (all.checked) chosen[r.ref] = r.label; else delete chosen[r.ref]; }); draw(); });
      head = { filters: el("span", { class: "atlas-names-filters" }), asks: el("div", {}), body: el("tbody", {}), more: el("div", {}) };
      bar = el("div", { class: "atlas-names-bar" });
      list = el("table", { class: "grid compact" }, [el("thead", {}, [el("tr", {}, [el("th", {}, [all])].concat(["Name", "Now one of the", "Read in", "Why"].map(function (h) { return el("th", { text: h }); })))]), head.body]);
      box.replaceChildren(el("p", { class: "lead", text: "The names of the map, all kinds together; those to confirm are the ones the data do not prove. Tick names, then confirm them, say what they are, or delete them: the next learning keeps what you say." }),
        head.asks, el("div", { class: "filters" }, [q, head.filters]), bar, el("p", { id: "atlas-names-all", class: "atlas-some" }), el("div", { class: "table-wrap" }, [list]), head.more);
    }
    head.filters.replaceChildren.apply(head.filters, filters);
    head.asks.replaceChildren.apply(head.asks, data.asks.length ? [el("h3", { text: data.asks.length > 1 ? "Questions from your corrections" : "A question from your corrections" })].concat(data.asks.slice(0, 10).map(function (x) { return A.edit.question(x); })) : []);
    head.body.replaceChildren.apply(head.body, rows.length ? rows.map(line) : [el("tr", {}, [el("td", { colspan: "5", class: "atlas-some", text: F.q || F.kind || F["in"] ? "Nothing matches these filters." : F.which === "confirm" ? "Nothing to confirm: every name is proved, or said by hand." : F.which === "hand" ? "Nothing was said by hand yet." : "No name yet: the next learning reads them." })])]);
    head.more.replaceChildren.apply(head.more, data.total > rows.length ? [el("button", { type: "button", class: "btn small", text: "Show more (" + n(data.total - rows.length) + " left)", onclick: function (e) { e.currentTarget.disabled = true; read(true); } })] : []);
    paint(); top();
  }
  A.names = { open: function () { return A.edit.offers().then(function () { return read(); }).catch(function (e) { box.replaceChildren(el("p", { class: "atlas-wait", text: String(e.message || e) })); }); } };
})();
