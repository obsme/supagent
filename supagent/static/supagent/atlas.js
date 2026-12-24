/* supagent Map (0.14.0): the kinds of things that are watched, then one thing and what it is linked to. The boxes are
   HTML in columns (who, what, with what, where), the links an SVG behind them drawn from the boxes' real places. A colour says
   a state, always with a word; a kind is told by its name and its column. The address keeps the place (#pools/POOL_03):
   it can be shared, and the browser's Back works. */
(function () {
  "use strict";
  var S = window.supagent, el = S.el, $ = function (id) { return document.getElementById(id); };
  var stage = $("atlas-stage"), below = $("atlas-below"), path = $("atlas-path"), nowBox = $("atlas-now"), input = $("atlas-q"), found = $("atlas-found");
  if (!stage) return;
  var NS = "http://www.w3.org/2000/svg", seq = 0, home = null, links = [], boxes = {};

  function n(x) { return S.num(x); }
  function go(ref) { window.location.hash = ref ? encodeURI(ref).replace(/#/g, "%23") : ""; }
  function here() { try { return decodeURI(window.location.hash.slice(1)).replace(/%23/g, "#"); } catch (e) { return ""; } }
  function badge(state) {
    if (state === "alert" || state === "unusual") return el("span", { class: "atlas-state " + state, text: state === "alert" ? "\u25B2 alert" : "\u25B2 unusual" });
    return state === "normal" ? el("span", { class: "atlas-state normal", text: "\u2713 nothing unusual" }) : null;
  }
  function button(cls, ref, kids, label) {
    var b = el("button", { type: "button", class: cls }, kids);
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", function () { go(ref); });
    return b;
  }

  var MARK = { sure: "\u2713 ", likely: "", weak: "? ", hand: "\u270E " };
  function sure(p) {                                          // how sure it is and why, in words: never a colour alone
    return p ? el("p", { class: "atlas-sure " + p.level }, [el("b", { text: MARK[p.level] + p.word.charAt(0).toUpperCase() + p.word.slice(1) }), ", " + p.why]) : null;
  }

  // ------------------------------------------------------------------ the links, behind the boxes
  function svg(tag, attrs) { var x = document.createElementNS(NS, tag); Object.keys(attrs || {}).forEach(function (k) { x.setAttribute(k, attrs[k]); }); return x; }
  function columns(o) {                                       // [{left, right, boxes: [[top, bottom]]}], from the left
    var cols = [];
    Object.keys(boxes).forEach(function (k) {
      var r = boxes[k].getBoundingClientRect(), c = cols.filter(function (y) { return Math.abs(y.left - (r.left - o.left)) < 8; })[0];
      if (!c) cols.push(c = { left: r.left - o.left, right: r.right - o.left, boxes: [] });
      c.right = Math.max(c.right, r.right - o.left);
      c.boxes.push([r.top - o.top, r.bottom - o.top]);
    });
    cols.forEach(function (c) { c.boxes.sort(function (a, b) { return a[0] - b[0]; }); });
    return cols.sort(function (a, b) { return a.left - b.left; });
  }
  function through(cols, x1, y1, x2, y2) {                    // a column on the way is crossed between its boxes: behind one, the line would seem to stop there
    var at = [[x1, y1, x1, y1]];
    cols.filter(function (c) { return c.left > x1 + 8 && c.right < x2 - 8; }).forEach(function (c) {
      var want = y1 + (y2 - y1) * ((c.left + c.right) / 2 - x1) / (x2 - x1), last = c.boxes[c.boxes.length - 1];
      var free = [c.boxes[0][0] - 10, last[1] + 10];
      c.boxes.forEach(function (b, i) { if (i && b[0] - c.boxes[i - 1][1] >= 8) free.push((b[0] + c.boxes[i - 1][1]) / 2); });
      if (want < c.boxes[0][0] - 10 || want > last[1] + 10) free = [want];
      free.sort(function (a, b) { return Math.abs(a - want) - Math.abs(b - want); });
      at.push([c.left - 6, free[0], c.right + 6, free[0]]);
    });
    at.push([x2, y2, x2, y2]);
    var d = "M" + x1 + "," + y1;
    for (var i = 1; i < at.length; i++) {
      var p = at[i - 1], q = at[i], bend = (q[0] - p[2]) / 2;
      d += " C" + (p[2] + bend) + "," + p[3] + " " + (q[0] - bend) + "," + q[1] + " " + q[0] + "," + q[1] + (q[2] > q[0] ? " L" + q[2] + "," + q[3] : "");
    }
    var e = at[at.length - 2], f = at[at.length - 1];         // its verb near its end: two links may leave together
    return { d: d, x: (e[2] + f[0]) / 2, y: (e[3] + f[1]) / 2 };
  }
  function draw() {
    var old = stage.querySelector("svg.atlas-links");
    if (old) old.remove();
    if (!links.length || window.matchMedia("(max-width: 860px)").matches) return;
    var o = stage.getBoundingClientRect(), g = svg("svg", { class: "atlas-links", width: stage.scrollWidth, height: stage.scrollHeight, "aria-hidden": "true" }), cols = columns(o), words = [];
    links.forEach(function (x) {
      var a = boxes[x.a], b = boxes[x.b];
      if (!a || !b) return;
      var ra = a.getBoundingClientRect(), rb = b.getBoundingClientRect(), same = Math.abs(ra.left - rb.left) < 8;
      if (!same && ra.left > rb.left) { var r = ra; ra = rb; rb = r; }
      var x1 = ra.right - o.left, y1 = ra.top - o.top + Math.min(ra.height / 2, 40), x2 = (same ? rb.right : rb.left) - o.left, y2 = rb.top - o.top + Math.min(rb.height / 2, 40);
      var way = same ? { d: "M" + x1 + "," + y1 + " C" + (x1 + 46) + "," + y1 + " " + (x2 + 46) + "," + y2 + " " + x2 + "," + y2, x: x1 + 37, y: (y1 + y2) / 2 } : through(cols, x1, y1, x2, y2);
      var p = svg("path", { d: way.d, class: "atlas-link" + (x.told ? " told" : "") + (x.proof && x.proof.level === "weak" ? " weak" : "") });
      p.dataset.a = x.a; p.dataset.b = x.b;
      g.appendChild(p);
      if (x.verb) {
        var y = way.y - 5, near = function (w) { return Math.abs(w[0] - way.x) < 60 && Math.abs(w[1] - y) < 14; };
        while (words.some(near)) y += 14;                      // two verbs never one on the other
        words.push([way.x, y]);
        var t = svg("text", { x: way.x, y: y, "text-anchor": same ? "start" : "middle", class: "atlas-verb" + (x.verb === "go with" || x.told ? "" : " always") });
        t.textContent = x.verb; t.dataset.a = x.a; t.dataset.b = x.b;
        words[words.length - 1].push(t);
      }
    });
    words.forEach(function (w) { g.appendChild(w[2]); });       // over the lines
    stage.insertBefore(g, stage.firstChild);
  }
  function light(key) {                                       // a box pointed at: its links and their ends, the rest faded
    var on = {};
    if (key) { on[key] = true; links.forEach(function (x) { if (x.a === key) on[x.b] = true; if (x.b === key) on[x.a] = true; }); }
    stage.classList.toggle("pointed", !!key);
    Object.keys(boxes).forEach(function (k) { boxes[k].classList.toggle("lit", !!on[k]); });
    stage.querySelectorAll("[data-a]").forEach(function (p) { p.classList.toggle("lit", !!key && (p.dataset.a === key || p.dataset.b === key)); });
  }
  function pointed(box, key) {
    box.addEventListener("mouseenter", function () { light(key); });
    box.addEventListener("mouseleave", function () { light(null); });
    box.addEventListener("focusin", function () { light(key); });
    box.addEventListener("focusout", function () { light(null); });
  }

  // ------------------------------------------------------------------ the kinds
  function apart(col, all) {                                  // a crowded column in two: what is linked faces each other
    if (col.length < 5) return [col];
    var A = [], B = [], most = Math.ceil(col.length / 2);
    function ties(k, side) { return all.filter(function (x) { return side.some(function (o) { return (x.a === k.kind && x.b === o.kind) || (x.b === k.kind && x.a === o.kind); }); }).length; }
    col.slice().sort(function (a, b) { return ties(b, col) - ties(a, col); }).forEach(function (k) {
      (B.length >= most || (A.length < most && ties(k, A) <= ties(k, B)) ? A : B).push(k);
    });
    function out(side) { return side.reduce(function (n, k) { return n + all.filter(function (x) { return x.a === k.kind && order4[x.b] > order4[k.kind]; }).length; }, 0) / side.length; }
    return out(A) > out(B) ? [B, A] : [A, B];                 // (the side that leads on to the next column: on the right)
  }
  var order4 = {};
  function inOrder(cols, all) {                               // near what they are linked to: fewer crossings
    for (var turn = 0; turn < 4; turn++) {
      cols.forEach(function (col) {
        var at = {};
        cols.forEach(function (c) { c.forEach(function (k, i) { at[k.kind] = (i + 0.5) / c.length; }); });
        var mid = {};
        col.forEach(function (k) {
          var ys = all.filter(function (x) { return x.a === k.kind || x.b === k.kind; }).map(function (x) { return at[x.a === k.kind ? x.b : x.a]; });
          mid[k.kind] = ys.length ? ys.reduce(function (a, b) { return a + b; }, 0) / ys.length : at[k.kind];
        });
        col.sort(function (a, b) { return mid[a.kind] - mid[b.kind]; });
      });
    }
  }
  function kindBox(k) {
    var b = button("atlas-box kind" + (k.unusual ? (k.alert ? " alert" : " unusual") : ""), k.kind, [
      el("span", { class: "atlas-line" }, [el("span", { class: "atlas-name", text: k.label }), el("span", { class: "atlas-total", text: n(k.total) })]),
      k.unusual ? el("span", { class: "atlas-state " + (k.alert ? "alert" : "unusual"), text: "\u25B2 " + n(k.unusual) + " unusual" }) :
        el("span", { class: "atlas-some", text: k.examples.join(", ") + (k.total > k.examples.length ? "\u2026" : "") }),
      k.doubt ? el("span", { class: "atlas-some", text: "+ " + n(k.doubt) + " to confirm" }) : null].filter(Boolean));
    pointed(b, k.kind);
    return b;
  }
  var tools = $("atlas-tools");
  function drawTools(d) {                                     // on every page of the map, for who may change it (0.16.1)
    var may = S.atlas && S.atlas.edit && d && d.can_edit;
    tools.hidden = !may;
    if (!may) return;
    S.atlas.edit.counted = counted;
    if (d.kinds) counted(d.kinds.reduce(function (sum, k) { return sum + (k.doubt || 0); }, 0)); else $("atlas-tab-names").hidden = false;
    var of = d.type === "kind" ? d.ref : d.type === "value" ? d.kind_ref : "";
    tools.replaceChildren.apply(tools, [el("button", { type: "button", class: "btn small primary", text: "+ Add", onclick: function () { S.atlas.edit.add(of); } }),
      el("button", { type: "button", class: "btn small", text: "Changed by hand\u2026", onclick: function () { S.atlas.edit.changes(); } }),
      d.questions ? el("button", { type: "button", class: "btn small", text: n(d.questions) + (d.questions > 1 ? " questions" : " question") + " from your corrections", onclick: function () { S.atlas.edit.changes(); } }) : null].filter(Boolean));
  }
  function drawHome(d) {
    drawTools(d);
    path.replaceChildren(); boxes = {}; links = d.links.slice();
    nowBox.replaceChildren(); nowBox.hidden = !d.panels;
    if (d.unusual.length) {
      nowBox.appendChild(el("span", { class: "atlas-now-h", text: "Unusual, " + d.period }));
      d.unusual.slice(0, 8).forEach(function (x) {
        var b = button("atlas-chip " + x.state, x.ref, [el("b", { text: x.name }), el("span", { text: x.title })], x.name + ", " + x.state + ": " + x.title + ", " + x.text);
        b.title = x.title + ": " + x.text;
        nowBox.appendChild(b);
      });
    } else if (d.panels && d.read === d.panels && !d.lost) nowBox.appendChild(el("span", { class: "atlas-now-h", text: "Nothing unusual on the production dashboards, " + d.period }));
    if (d.read < d.panels) nowBox.appendChild(el("span", { class: "atlas-some", text: "Reading the production dashboards: " + d.read + " of " + d.panels + " panels" }));
    else if (d.lost) nowBox.appendChild(el("span", { class: "atlas-some", text: d.lost + " of " + d.panels + " production panels could not be read" + (d.unusual.length ? "" : "; nothing unusual on the others") }));
    stage.className = "atlas-stage home";
    if (!d.kinds.length) {
      stage.replaceChildren(el("p", { class: "atlas-wait", text: "Nothing to draw yet: refresh the dashboards, then learn the databases (Settings)." }));
      below.replaceChildren();
      return;
    }
    var cols = {}, order;
    d.kinds.forEach(function (k) { (cols[k.column] = cols[k.column] || []).push(k); });
    order4 = {};
    d.kinds.forEach(function (k) { order4[k.kind] = k.column; });
    order = [];
    Object.keys(cols).sort().forEach(function (c) { order = order.concat(apart(cols[c], d.links)); });
    inOrder(order, d.links);
    // a link that two shorter ones already tell (applications use pools, pools run on servers) is drawn when one of its ends is pointed at
    var place = {}, tied = {};
    order.forEach(function (col, i) { col.forEach(function (k) { place[k.kind] = i; }); });
    links.forEach(function (x) { tied[x.a + "|" + x.b] = tied[x.b + "|" + x.a] = true; });
    links = links.map(function (x) {
      var lo = Math.min(place[x.a], place[x.b]), hi = Math.max(place[x.a], place[x.b]);
      return Object.assign({}, x, { told: d.kinds.some(function (k) { return place[k.kind] > lo && place[k.kind] < hi && tied[x.a + "|" + k.kind] && tied[k.kind + "|" + x.b]; }) });
    });
    stage.replaceChildren();
    order.forEach(function (col) {
      var c = el("div", { class: "atlas-col" });
      col.forEach(function (k) { boxes[k.kind] = kindBox(k); c.appendChild(boxes[k.kind]); });
      stage.appendChild(c);
    });
    below.replaceChildren();
    if (S.atlas.edit && d.can_edit) below.appendChild(el("p", { class: "atlas-some", text: "Something wrong or missing? Open a box, then Edit; or + Add, above." }));
    if (d.others.length) below.appendChild(el("p", { class: "atlas-others" }, [el("span", { text: "Also: " })].concat(d.others.map(function (k) {
      return button("atlas-link-btn", k.kind, [k.label + " (" + n(k.total) + ")"]); }))));
    if (d.links.some(function (x) { return x.proof.level === "weak"; })) below.appendChild(el("p", { class: "atlas-some", text: "A dashed line is to confirm: one of its two ends is known by its name only. Open a box to read why." }));
    below.appendChild(told(d.text));
    draw();
  }

  // ------------------------------------------------------------------ one thing
  function told(text) {
    return el("details", { class: "atlas-told" }, [el("summary", { text: "As text, what other programs are given (about " + n(Math.round(text.length / 3.2)) + " tokens)" }), el("pre", { text: text })]);
  }
  var groupN = 0;
  function groupBox(g) {
    var box = el("div", { class: "atlas-box group" }), key = "g:" + (++groupN);      // (two boxes of one kind: read from the data, said by hand)
    box.appendChild(el("div", { class: "atlas-group-h" }, [el("span", { class: "atlas-does", text: g.verb }), g.kind ? button("atlas-link-btn strong", g.kind, [g.label]) : el("b", { text: g.label })]));
    if (!g.items.length) box.appendChild(el("p", { class: "atlas-some", text: g.error ? "Not read: " + g.error : "None in the last 30 days" }));
    else if (g.all) {
      box.appendChild(el("p", { class: "atlas-all" }, [el("b", { text: "All of them" }), " (" + n(g.total) + " of " + n(g.of) + "): shared"]));
      var bad = g.items.filter(function (i) { return i.state; });
      bad.forEach(function (i) { box.appendChild(row(i, null)); });
    } else {
      var top = g.unit && !g.even ? g.items[0].share || 1 : 0;
      g.items.forEach(function (i) { box.appendChild(row(i, i.state ? null : top)); });
      if (g.total > g.items.length) box.appendChild(el("p", { class: "atlas-some", text: "and " + n(g.total - g.items.length) + (g.more ? "+" : "") + " more" + (g.even ? ", evenly" : "") }));
    }
    if (g.where) box.appendChild(el("p", { class: "atlas-from", text: (g.unit && !g.all && !g.even && g.items.length ? "% of its " + g.unit + ", " : "") + g.where }));
    if (g.proof) box.appendChild(sure(g.proof));
    if (g.why) box.appendChild(el("p", { class: "atlas-from", text: "\u270E " + g.why }));
    boxes[key] = box;
    links.push(g.left ? { a: key, b: "me", verb: "", proof: g.proof } : { a: "me", b: key, verb: "", proof: g.proof });
    pointed(box, key);
    return box;
  }
  function row(i, top) {
    var kids = [el("span", { class: "atlas-row-name", text: i.name, title: i.name })];
    if (i.state) kids.push(badge(i.state));
    if (top) {
      var bar = el("span", { class: "atlas-bar", "aria-hidden": "true" }, [el("i")]);
      bar.firstChild.style.width = Math.max(3, 100 * i.share / top) + "%";
      kids.push(bar, el("span", { class: "atlas-share", text: (i.share >= 10 ? Math.round(i.share) : i.share) + "%" }));
    }
    return button("atlas-row", i.ref, kids);
  }
  function checks(d) {                                        // (one reading, though the card is drawn again when its links come)
    return d.drawn = d.drawn || readChecks(d);
  }
  function readChecks(d) {                                    // the metrics somebody set for it: read after the card, never before
    var box = el("div", { class: "atlas-checks", "aria-live": "polite" }, [el("p", { class: "atlas-some", text: "Reading its metrics\u2026" })]), mine = seq;
    S.chat("GET", "map/checks?ref=" + encodeURIComponent(d.ref)).then(function (r) {
      if (mine !== seq) return;
      box.replaceChildren.apply(box, (r.checks || []).map(function (x) {
        return el("p", { class: "atlas-fact" }, [el("b", { text: x.title }), ": " + x.text + " ", badge(x.state)].filter(Boolean)); }));
      if (r.error) box.replaceChildren(el("p", { class: "atlas-some", text: "Its metrics were not read: " + r.error }));
      draw();
    });
    return box;
  }
  function card(d) {
    var c = el("div", { class: "atlas-box me" + (d.state === "alert" || d.state === "unusual" ? " " + d.state : "") });
    if (d.kind) c.appendChild(d.kind_ref ? button("atlas-link-btn", d.kind_ref, [d.kind]) : el("span", { class: "atlas-some", text: d.kind }));
    c.appendChild(el("div", { class: "atlas-card-h" }, [el("h2", { text: d.title }), d.can_edit && S.atlas.edit && (d.type === "value" || d.type === "kind") ?
      el("button", { type: "button", class: "btn small", text: "\u270E Edit", onclick: function () { S.atlas.edit.open(d); } }) : null].filter(Boolean)));
    if (d.total !== undefined) c.appendChild(el("span", { class: "atlas-total", text: n(d.total) }));
    if (d.doubt) c.appendChild(el("span", { class: "atlas-some" }, ["+ ", el("button", { type: "button", class: "atlas-link-btn", text: n(d.doubt) + " to confirm", onclick: function () {
      var b = below.querySelector(".atlas-doubt"); if (b) { if (b.getAttribute("aria-pressed") !== "true") b.click(); b.scrollIntoView({ block: "center" }); } } }), ": known by the name of their field only"]));
    if (d.in_data) c.appendChild(el("p", { class: "atlas-some", text: "In the data: " + d.in_data }));
    if (d.about) c.appendChild(el("p", { text: d.about + (d.unit ? " (" + d.unit + ")" : "") }));
    if (d.also && d.also.length) c.appendChild(el("p", { class: "atlas-some", text: "Also called " + d.also.join(", ") }));
    if (d.proof) c.appendChild(sure(d.proof));
    if (d.can_edit && S.atlas.edit && d.type === "value" && d.proof && d.proof.level === "weak") c.appendChild(el("p", { class: "atlas-ask" }, [
      el("button", { type: "button", class: "btn small", text: "Yes, one of the " + d.kind.toLowerCase(), onclick: function () { S.atlas.edit.confirm(d); } }),
      el("button", { type: "button", class: "btn small", text: "No\u2026", onclick: function () { S.atlas.edit.open(d); } })]));
    if (d.fields && d.fields.length) c.appendChild(el("dl", { class: "atlas-fields" }, d.fields.reduce(function (all, f) {
      return all.concat([el("dt", { text: f.name }), el("dd", {}, [f.ref ? button("atlas-link-btn", f.ref, [f.value]) : f.link ? el("a", { href: f.link, target: "_blank", rel: "noopener noreferrer", text: f.value }) : f.value])]); }, [])));
    if (d.checks) c.appendChild(checks(d));
    var b = badge(d.state);
    if (b) c.appendChild(b);
    (d.now || []).forEach(function (x) {
      c.appendChild(el("p", { class: "atlas-fact" }, [x.link ? el("a", { href: x.link, target: "_blank", rel: "noopener", text: x.title }) : el("b", { text: x.title }), ": " + x.text]));
    });
    if (d.inventory) c.appendChild(el("p", { class: "atlas-fact" }, ["In the inventory ", d.inventory.link ? el("a", { href: d.inventory.link, target: "_blank", rel: "noopener", text: d.inventory.title }) : d.inventory.title,
      d.inventory.groups.length ? ": " + d.inventory.groups.slice(0, 6).join(", ") : ""]));
    (d.documents || []).forEach(function (x) {
      c.appendChild(el("blockquote", { class: "atlas-page" }, [x.text, el("cite", {}, [x.link ? el("a", { href: x.link, target: "_blank", rel: "noopener", text: x.title }) : x.title])]));
    });
    if (d.unseen) c.appendChild(el("span", { class: "atlas-some", text: "Not in your data: nothing is measured for it" }));
    else if (d.type === "value" && !d.state) c.appendChild(el("span", { class: "atlas-some", text: "Its state is not known yet: the production dashboards are being read" }));
    if (d.type === "value" || d.type === "metric") {
      var q = (d.type === "metric" ? "How is " : "Any problem on ") + d.title + "?";
      c.appendChild(el("a", { class: "btn primary", href: document.body.dataset.chatApi.replace(/api\/$/, "") + "#ask=" + encodeURIComponent(q), text: "Ask: " + q }));
    }
    if (d.link) c.appendChild(el("a", { class: "btn", href: d.link, target: "_blank", rel: "noopener", text: "Open the dashboard" }));
    boxes.me = c;
    return c;
  }
  function kindGroup(x, left) {                               // a linked kind, or a kind that a metric or a dashboard holds
    var key = "k:" + x.kind, b = button("atlas-box kind", x.kind, [x.verb ? el("span", { class: "atlas-does", text: x.verb.charAt(0).toUpperCase() + x.verb.slice(1) }) : null,
      el("span", { class: "atlas-line" }, [el("span", { class: "atlas-name", text: x.label }), el("span", { class: "atlas-total", text: n(x.total) })]), x.by ? el("span", { class: "atlas-some", text: "by " + x.by }) : null, sure(x.proof),
      x.why ? el("p", { class: "atlas-from", text: "\u270E " + x.why }) : null].filter(Boolean));
    boxes[key] = b;
    links.push(left ? { a: key, b: "me", proof: x.proof } : { a: "me", b: key, proof: x.proof });
    pointed(b, key);
    return b;
  }
  function panels(d) {
    if (!d.panels || !d.panels.length) return el("section", { class: "atlas-panels" }, [el("h3", { text: "Shown on" }), el("p", { class: "atlas-some", text: "No dashboard shows it." }),
      (d.near || []).length ? el("p", {}, ["Of the same family, on dashboards: "].concat(d.near.map(function (x, i) {
        return el("span", {}, [i ? ", " : "", el("a", { href: "#" + x.ref, text: x.name }), " (" + x.panel + ")"]); }))) : null].filter(Boolean));
    return el("section", { class: "atlas-panels" }, [el("h3", { text: d.type === "board" ? "Its panels" : "Shown on" }), el("ul", {}, d.panels.map(function (p) {
      return el("li", {}, [p.link ? el("a", { href: p.link, target: "_blank", rel: "noopener", text: p.title }) : p.title, p.board ? el("span", { class: "atlas-some", text: " " + p.board + ", " + p.system }) : ""]);
    })), d.panels_total > d.panels.length ? el("p", { class: "atlas-some", text: "and " + n(d.panels_total - d.panels.length) + " more" }) : ""]);
  }
  function values(d) {                                        // a kind's values: the ones in trouble first, filtered by typing
    var list = el("div", { class: "atlas-values" }), box = el("input", { type: "search", placeholder: "Filter the " + d.title.toLowerCase(), "aria-label": "Filter the " + d.title.toLowerCase() });
    var turn = 0, last = [], only = false, bar = el("div", { class: "atlas-select" }), picked = null;
    function show(items) {
      last = items.slice(0, only ? 200 : 60);
      list.replaceChildren.apply(list, last.map(function (i) {
        var b = button("atlas-chip" + (i.state ? " " + i.state : ""), i.ref, [i.name].concat(i.state ? [badge(i.state)] : i.doubt ? [el("span", { text: "to confirm" })] : []));
        if (!picked || !picked.on()) return b;
        var c = el("button", { type: "button", class: b.className + (picked.has(i.ref) ? " on" : ""), "aria-pressed": picked.has(i.ref) ? "true" : "false" }, [(picked.has(i.ref) ? "\u2611 " : "\u2610 ") + i.name].concat(i.doubt ? [el("span", { text: "to confirm" })] : []));
        c.addEventListener("click", function () { picked.turn(i.ref); show(last); });
        return c;
      }));
    }
    function fill() {
      var q = box.value.trim().toLowerCase(), mine = ++turn;
      show((only ? d.to_confirm : d.items).filter(function (i) { return !q || i.name.toLowerCase().indexOf(q) >= 0; }));
      if (only) { if (d.doubt > d.to_confirm.length) list.appendChild(el("span", { class: "atlas-some", text: "and " + n(d.doubt - d.to_confirm.length) + " more after these" })); return; }
      if (q.length > 1 && d.listed > d.items.length) {          // more names than the page was given: the server looks among all
        S.chat("GET", "map/find?kind=" + encodeURIComponent(d.ref) + "&q=" + encodeURIComponent(q)).then(function (r) { if (mine === turn) show(r.found); });
      }
      var left = d.listed - list.childNodes.length;
      if (!q && left > 0) list.appendChild(el("span", { class: "atlas-some", text: "and " + n(left) + " more: type to find one" }));
      if (!q && d.total > d.listed * 1.05) list.appendChild(el("span", { class: "atlas-some", text: n(d.listed) + " of " + n(d.total) + " names are known: the next learning reads them" }));
    }
    var doubts = d.to_confirm && d.to_confirm.length ? el("button", { type: "button", class: "btn small atlas-doubt", "aria-pressed": "false", text: n(d.doubt) + " to confirm", onclick: function () {
      only = !only; doubts.setAttribute("aria-pressed", String(only)); fill(); } }) : null;
    box.addEventListener("input", fill);
    if (d.can_edit && S.atlas.edit && d.items.length) picked = S.atlas.edit.selecting(d, bar, function () { return last.map(function (i) { return i.ref; }); }, function () { show(last); });
    fill();
    return el("section", { class: "atlas-panels" }, [el("h3", { text: "The " + d.title.toLowerCase() }), el("div", { class: "atlas-values-h" }, [d.items.length > 24 ? box : null, doubts, bar].filter(Boolean)), list].filter(Boolean));
  }
  function drawOne(d) {
    drawTools(d);
    boxes = {}; links = []; nowBox.hidden = true;
    path.replaceChildren.apply(path, [button("atlas-link-btn", "", ["Map"]), el("span", { text: " \u203A " })].concat(
      d.kind_ref ? [button("atlas-link-btn", d.kind_ref, [d.kind]), el("span", { text: " \u203A " })] : [], [el("b", { text: d.title })]));
    stage.className = "atlas-stage one";
    var left = el("div", { class: "atlas-col" }), mid = el("div", { class: "atlas-col mid" }), right = el("div", { class: "atlas-col" });
    mid.appendChild(card(d));
    if (d.groups) {
      var L = d.groups.filter(function (g) { return g.left; }), R = d.groups.filter(function (g) { return !g.left; });
      while (R.length - L.length > 2 && L.length < 2) L.push(R.pop());         // (both sides used: less to scroll)
      while (L.length - R.length > 2 && R.length < 2) R.push(L.pop());
      L.forEach(function (g) { left.appendChild(groupBox(Object.assign({}, g, { left: true }))); });
      R.forEach(function (g) { right.appendChild(groupBox(Object.assign({}, g, { left: false }))); });
      if (d.pending) right.appendChild(el("p", { class: "atlas-wait", role: "status", text: "Reading what it is linked to\u2026" }));
      else if (d.unread) right.appendChild(el("p", { class: "atlas-wait", role: "status", text: "What it is linked to was not read: " + d.unread }));
      else if (!d.groups.length) right.appendChild(el("p", { class: "atlas-wait", text: "Nothing is seen with it in the data." }));
    }
    (d.links || d.kinds || []).forEach(function (x, i) { (i % 2 ? left : right).appendChild(kindGroup(x, !!(i % 2))); });
    stage.replaceChildren(left, mid, right);
    below.replaceChildren.apply(below, [d.type === "kind" ? values(d) : null, panels(d), d.data && d.data.length ? el("section", { class: "atlas-panels" }, [
      el("h3", { text: "Its data" }), el("div", { class: "atlas-values" }, d.data.map(function (x) { return button("atlas-chip", x.ref, [x.name]); }))]) : null,
    d.held && d.held.length ? el("p", { class: "atlas-some", text: "Read in: " + d.held.join(", ") + "." }) : null, told(d.text)].filter(Boolean));
    draw();
  }

  function read(what, mine, wait) {                           // a page of the map. Just after a restart it is being made, in one web process or another: asked again until it is there
    return S.chat("GET", what).then(function (d) {
      if (!d.making || mine !== seq) return d;
      if (wait) wait();
      return new Promise(function (ok) { setTimeout(ok, 1000); }).then(function () { return mine === seq ? read(what, mine, wait) : d; });
    });
  }
  function rest(d, mine, turn) {                              // its links are read in the sources: the card is there meanwhile
    function lost(why) { delete d.pending; d.unread = why || "no answer"; drawOne(d); }
    read("map?now=1&ref=" + encodeURIComponent(d.ref), mine).then(function (r) {
      if (mine !== seq) return;
      if (r.error) { lost(r.message || r.error); return; }
      delete d.pending; delete d.unread;
      Object.keys(r).forEach(function (k) { d[k] = r[k]; });
      drawOne(d);
      if (S.atlas.edit) S.atlas.edit.arrived(d);
      if (turn < 2 && (d.groups || []).some(function (g) { return g.error && !g.items.length; })) setTimeout(function () { if (mine === seq) rest(d, mine, turn + 1); }, 4000);      // (a slow source: what it answered since is kept)
    }).catch(function (e) { if (mine === seq) lost(String(e.message || e)); });
  }

  // ------------------------------------------------------------------ the documentation: written when it is opened
  var docBox = $("atlas-doc"), book = null, bookAt = 0;
  function tab(which) {                                       // "" the map, "doc", "names"
    [["atlas-tab-map", !which], ["atlas-tab-doc", which === "doc"], ["atlas-tab-names", which === "names"]].forEach(function (x) { $(x[0]).setAttribute("aria-selected", x[1] ? "true" : "false"); });
    docBox.hidden = which !== "doc"; $("atlas-names").hidden = which !== "names"; stage.hidden = below.hidden = path.hidden = !!which;
    if (which) nowBox.hidden = true;
  }
  function counted(k) {                                       // the third tab, for who may change the map: how many names wait for a word
    var t = $("atlas-tab-names");
    t.hidden = false; t.textContent = "Names to confirm" + (k ? " (" + n(k) + ")" : "");
  }
  function openNames() {
    ++seq;
    tab("names");
    drawTools({ can_edit: true });
    stage.removeAttribute("aria-busy");
    return S.atlas.names ? S.atlas.names.open() : Promise.resolve(null);
  }
  $("atlas-tab-names").addEventListener("click", function () { go("names-to-confirm"); });
  $("atlas-tab-map").addEventListener("click", function () { go(""); });
  $("atlas-tab-doc").addEventListener("click", function () { go("documentation"); });
  function drawDoc(d) {
    var toc = el("nav", { class: "atlas-toc", "aria-label": "Contents" }), body = el("div", { class: "atlas-book" }), at = [];
    var filter = el("input", { type: "search", placeholder: "Filter the documentation", "aria-label": "Filter the documentation" });
    toc.appendChild(filter);
    var base = document.body.dataset.chatApi + "map/doc.";
    d.sections.forEach(function (s, i) {
      var h = el("h2", { text: (i + 1) + ". " + s.title }), top = el("section", {}, [h, el("div", { class: "answer" })]);
      top.lastChild.innerHTML = s.html;                       // (rendered and cleaned by the server, as every answer)
      body.appendChild(top);
      var link = button("atlas-link-btn", "", [s.title]), sub = el("ul");
      link = el("button", { type: "button", class: "atlas-link-btn strong", text: s.title });
      link.addEventListener("click", function () { h.scrollIntoView({ block: "start" }); });
      toc.appendChild(link);
      if (s.parts.length) toc.appendChild(sub);
      s.parts.forEach(function (p) {
        var t = el("h3", { text: p.title }), one = el("section", { class: "atlas-part" }, [t, el("div", { class: "answer" })]);
        one.lastChild.innerHTML = p.html;
        body.appendChild(one);
        var li = el("li"), b = el("button", { type: "button", class: "atlas-link-btn", text: p.title });
        b.addEventListener("click", function () { t.scrollIntoView({ block: "start" }); });
        li.appendChild(b); sub.appendChild(li);
        at.push([one, li, null, p.title]);
      });
    });
    filter.addEventListener("input", function () {
      var q = filter.value.trim().toLowerCase();
      at.forEach(function (x) { if (x[2] === null) x[2] = (x[3] + " " + x[0].textContent).toLowerCase(); var no = !!q && x[2].indexOf(q) < 0; x[0].hidden = no; x[1].hidden = no; });
    });
    var a = d.about;
    docBox.replaceChildren(el("p", { class: "atlas-doc-top" }, [
      el("span", { class: "atlas-some", text: "Written now from " + n(a.dashboards) + " dashboards, " + n(a.kinds) + " kinds, " + n(a.metrics) + " metrics and " + n(a.indices) + " indices, in " + a.seconds + " s, without the LLM. Download: " }),
      el("a", { href: base + "docx", text: "Word" }), " ", el("a", { href: base + "pdf", text: "PDF" }), " ", el("a", { href: base + "md", text: "Markdown" })]),
      el("div", { class: "atlas-doc-cols" }, [toc, body]));
    S.fitTables(body);
  }
  function openDoc() {
    var mine = ++seq;
    tab("doc");
    tools.hidden = true;
    if (book && Date.now() - bookAt < 120000) return;
    docBox.replaceChildren(el("p", { class: "atlas-wait", text: "Writing the documentation\u2026" }));
    read("map/doc", mine).then(function (d) { if (d.making) return; book = d; bookAt = Date.now(); if (mine === seq) drawDoc(d); })
      .catch(function (e) { if (mine === seq) docBox.replaceChildren(el("p", { class: "atlas-wait", text: String(e.message || e) })); });
  }

  // ------------------------------------------------------------------ reading
  function load() {
    if (here() === "documentation") { openDoc(); return Promise.resolve(null); }
    if (here() === "names-to-confirm") return openNames();
    tab("");
    var ref = here(), mine = ++seq;
    stage.setAttribute("aria-busy", "true");
    if (ref) { path.replaceChildren(button("atlas-link-btn", "", ["Map"]), el("span", { text: " \u203A reading " + ref.split("/").pop() + "\u2026" })); }
    else if (home) drawHome(home);
    return read("map" + (ref ? "?ref=" + encodeURIComponent(ref) : ""), mine, function () {
      if (!ref && home) return;                               // (the one drawn stays meanwhile)
      links = []; boxes = {}; path.replaceChildren(); below.replaceChildren();
      stage.replaceChildren(el("p", { class: "atlas-wait", role: "status", text: "The map is being made: a few seconds, once after each restart\u2026" }));
    }).then(function (d) {
      if (mine !== seq) return null;
      if (d.error) throw new Error(d.message || d.error);
      stage.removeAttribute("aria-busy");
      if (ref && d.ref && d.ref !== ref) window.history.replaceState(null, "", "#" + encodeURI(d.ref).replace(/#/g, "%23"));      // (it is elsewhere since, or this was another of its names)
      if (ref) { drawOne(d); if (d.pending) rest(d, mine, 1); } else { home = d; drawHome(d); if (d.read < d.panels) later(mine); }
      return d;
    }).catch(function (e) {
      if (mine !== seq) return;
      stage.removeAttribute("aria-busy"); links = []; boxes = {}; below.replaceChildren();
      stage.replaceChildren(el("p", { class: "atlas-wait", text: String(e.message || e) }), button("btn", "", ["Back to the map"]));
      path.replaceChildren();
    });
  }
  function later(mine) {                                      // the state comes when the production dashboards are read
    var turns = 0, t = setInterval(function () {
      if (mine !== seq || ++turns > 8) { clearInterval(t); return; }
      S.chat("GET", "map").then(function (d) { if (mine !== seq || d.making || d.error) return; home = d; if (!stage.classList.contains("pointed")) drawHome(d); if (d.read === d.panels) clearInterval(t); }).catch(function () { clearInterval(t); });
    }, 5000);
  }

  // ------------------------------------------------------------------ the search
  var asked = 0, timer = null, rows = [], at = -1;
  function close() { found.hidden = true; input.setAttribute("aria-expanded", "false"); at = -1; }
  function mark(i) {
    at = i; Array.prototype.forEach.call(found.children, function (li, j) { li.classList.toggle("on", j === i); li.setAttribute("aria-selected", j === i ? "true" : "false"); });
    if (found.children[i]) found.children[i].scrollIntoView({ block: "nearest" });
  }
  function choose(r) { input.value = ""; close(); go(r.ref); }
  function search() {
    var q = input.value.trim(), mine = ++asked;
    if (q.length < 2) { close(); return; }
    S.chat("GET", "map/find?q=" + encodeURIComponent(q)).then(function (d) {
      if (mine !== asked) return;
      rows = d.found;
      found.replaceChildren.apply(found, rows.length ? rows.map(function (r, i) {
        var li = el("li", { role: "option", id: "atlas-o" + i }, [el("span", { text: r.name }), el("span", { class: "atlas-some", text: r.kind })]);
        li.addEventListener("mousedown", function (e) { e.preventDefault(); choose(r); });
        return li;
      }) : [el("li", { class: "none", text: "Nothing named \u201C" + q + "\u201D" })]);
      if (S.atlas.edit && !tools.hidden && !rows.some(function (r) { return r.name.toLowerCase() === q.toLowerCase(); })) {
        var plus = el("li", { class: "add", text: "+ Add \u201C" + q + "\u201D to the map" });
        plus.addEventListener("mousedown", function (e) { e.preventDefault(); input.value = ""; close(); S.atlas.edit.add("", q); });
        found.appendChild(plus);
      }
      found.hidden = false; input.setAttribute("aria-expanded", "true"); mark(rows.length ? 0 : -1);
    }).catch(close);
  }
  input.addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(search, 140); });
  input.addEventListener("keydown", function (e) {
    if (e.key === "Escape") { close(); return; }
    if (found.hidden || !rows.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); mark((at + (e.key === "ArrowDown" ? 1 : rows.length - 1)) % rows.length); }
    if (e.key === "Enter") { e.preventDefault(); choose(rows[Math.max(0, at)]); }
  });
  input.addEventListener("blur", close);
  document.addEventListener("keydown", function (e) {
    if (e.key === "/" && !/^(INPUT|TEXTAREA|SELECT)$/.test((document.activeElement || {}).tagName || "")) { e.preventDefault(); input.focus(); }
  });
  var wait = null;
  window.addEventListener("resize", function () { clearTimeout(wait); wait = setTimeout(draw, 80); });
  window.addEventListener("hashchange", function () { if (S.atlas.edit) S.atlas.edit.close(); load(); });
  // (atlas-edit.js, read just after, puts `edit` there for who may change the map)
  S.atlas = { edit: null, here: here, redraw: draw, reload: function () { home = null; book = null; return load(); },
    move: function (ref, on) {                                // the page goes there, and says when it has drawn it; `on`: Back returns to where it was
      window.history[on ? "pushState" : "replaceState"](null, "", ref ? "#" + encodeURI(ref).replace(/#/g, "%23") : window.location.pathname + window.location.search);
      home = null; book = null;
      return load();
    } };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", load); else load();
})();
