/* supagent Teach (0.18.0): one sentence says what words mean; what was understood is shown, then kept. The chat uses the same line under an
   answer that is not right (S.teach). */
(function () {
  "use strict";
  var S = window.supagent, el = S.el, $ = function (id) { return document.getElementById(id); };
  var KIND = { figure: "Figure", dashboard: "Dashboard", meaning: "Explanation", page: "Wiki page", said: "Not right, said in the chat", chosen: "Chosen by the chat" };

  function button(text, run, main) { return el("button", { type: "button", class: "btn" + (main ? " primary" : " small"), text: text, onclick: run }); }
  function names(words) { return words.map(function (w) { return el("span", { class: "teach-word", text: w }); }); }
  function wrong(text) { return el("p", { class: "teach-bad", role: "alert", text: text }); }

  /* Reads `text`, shows in `out` what was understood, keeps it when the person says so; then done(what). */
  S.teach = function (text, out, opts) {
    opts = opts || {};
    out.hidden = false;
    out.replaceChildren(el("p", { class: "atlas-wait", text: "Reading your sentence\u2026" }));
    return S.chat("POST", "teach/read", { text: text, as_said: !!opts.as_said, instead_of: opts.instead_of || "" }).then(function (d) {
      if (d.error) { out.replaceChildren(wrong(d.error)); return; }
      if (d.kind === "question") { asked(d, out, opts); return; }
      var keep = button("Keep it", function () {
        keep.disabled = true;
        S.chat("POST", "teach", { keep: d.keep, instead_of: opts.instead_of || "" }).then(function (r) {
          if (r.error) { keep.disabled = false; out.appendChild(wrong(r.error)); return; }
          out.hidden = true; (opts.done || function () {})(d);
        });
      }, true);
      var acts = [keep];
      if (d.kind === "figure" || d.kind === "dashboard") acts.push(button("Not that: keep my words", function () { S.teach(text, out, Object.assign({}, opts, { as_said: true })); }));
      acts.push(button("Cancel", function () { out.hidden = true; if (opts.cancel) opts.cancel(); }));
      var means = d.kind === "page" ? [d.repository ? "This git repository, whole: " : "This page only, not the ones under it: ", el("b", { text: d.means })]
        : d.kind === "meaning" ? ["An explanation: the LLM reads it when a question says ", el("b", { text: d.words.join(", ") }), "."]
          : [el("b", { text: d.words.join(", ") }), " = " + d.means + (d.where ? " (" + d.where + ")" : "")];
      out.replaceChildren(el("p", { class: "teach-understood" }, means),
        d.kind === "meaning" && d.why ? el("p", { class: "atlas-some", text: "It is no figure for the chat: " + d.why + "." }) : el("span"),
        (d.instead || []).length ? el("p", { class: "atlas-some", text: "It takes the place of: " + d.instead.join("; ") }) : el("span"),
        el("div", { class: "actions" }, acts));
      keep.focus();
    });
  };

  function asked(d, out, opts) {
    var some = d.sources || [];
    out.replaceChildren(el("p", { class: "teach-understood" }, d.goes_to ? ["Goes to ", el("b", { text: d.goes_to })] : [el("b", { text: "No source found" })]),
      some.length ? el("ul", {}, some.slice(0, 6).map(function (s) { return el("li", {}, [el("b", { text: s.name }), s.calculates ? ": " + s.calculates : ""]); })) : el("p", { text: d.goes_to ? "" : d.text }),
      d.goes_to ? el("p", { class: "atlas-some", text: "Period: " + d.period + ". Decided by " + d.decided_by + ": " + d.why + "." }) : el("span"),
      opts.edit && d.words && d.words[0] ? el("div", { class: "actions" }, [button("Not right? Say what it means", function () { opts.edit(d.words[0] + " = "); })]) : el("span"));
  }

  // ------------------------------------------------------------------ the page
  var list = $("teach-list"), form = $("teach-form"), box = $("teach-text"), said = $("teach-said"), more = $("teach-more"), changing = "", data = null;
  if (!list) return;

  function write(text, from) { changing = from || ""; box.value = text; said.hidden = true; grow(); box.focus(); box.setSelectionRange(text.length, text.length); }
  function ask(text) { return S.teach(text, said, { instead_of: changing, edit: write, cancel: function () { changing = ""; }, done: function (d) { changing = ""; box.value = ""; grow(); load("Kept: " + (d.words[0] || d.means) + "."); } }); }
  form.addEventListener("submit", function (ev) {
    ev.preventDefault();
    var lines = box.value.split("\n").map(function (x) { return x.trim(); }).filter(Boolean);
    if (!lines.length) box.focus(); else if (lines.length === 1) ask(lines[0]); else several(lines);
  });
  box.addEventListener("keydown", function (ev) { if (ev.key === "Enter" && !ev.shiftKey && !ev.isComposing) { ev.preventDefault(); form.requestSubmit(); } });
  box.addEventListener("input", grow);
  function grow() { box.rows = Math.min(10, Math.max(1, box.value.split("\n").length)); }

  /* (0.19.0) A list brought at once, one sentence for each line: each is read as if it was alone, then all that was understood is kept in one click. */
  function several(lines) {
    var rows = el("ul", { class: "teach-lines" }), line = el("p", { class: "atlas-wait", role: "status" }), good = [], going = true, at = 0;
    var left = lines.slice(60);                              // read next time: they stay in the box, as the ones that are not understood
    lines = lines.slice(0, 60);
    var keep = button("Keep all", function () {
      var n = 0, bad = 0;
      keep.disabled = true;
      (function next() {
        if (n >= good.length) { said.hidden = true; box.value = left.join("\n"); grow(); load("Kept: " + (n - bad) + (left.length ? ". Still in the box: " + left.length : "") + "."); return; }
        var one = good[n++], g = one.keep; line.textContent = "Keeping " + n + " of " + good.length + "\u2026";
        S.chat("POST", "teach", { keep: g }).then(function (r) { if (r.error) { bad += 1; left.unshift(one.text); } next(); });
      })();
    }, true);
    keep.disabled = true;
    said.hidden = false;
    said.replaceChildren(line, rows, el("div", { class: "actions" }, [keep, button("Cancel", function () { going = false; said.hidden = true; })]));
    (function next() {
      if (!going) return;
      if (at >= lines.length) { line.textContent = good.length + " of " + lines.length + " understood."; keep.textContent = "Keep all (" + good.length + ")"; keep.disabled = !good.length; return; }
      var t = lines[at++]; line.textContent = "Reading " + at + " of " + lines.length + "\u2026";
      S.chat("POST", "teach/read", { text: t }).then(function (d) {
        var ok = !d.error && d.keep;
        if (ok) good.push({ keep: d.keep, text: t }); else left.push(t);
        rows.appendChild(el("li", { class: ok ? "" : "teach-bad" }, ok ? [el("b", { text: (d.words || []).join(", ") || d.means }), " = " + d.means, el("span", { class: "atlas-some", text: " " + (KIND[d.kind] || "") })] :
          [t + ": " + (d.error || "a question teaches nothing")]));
        next();
      });
    })();
  }

  function remove(x, b) {
    function go() {
      S.chat("POST", "teach/remove", { id: x.id }).then(function (r) {
        load(r.error || "Removed: " + x.words[0] + ".", r.back ? function () { S.chat("POST", "teach", { keep: r.back }).then(function (k) { load(k.error || "It is back."); }); } : null);
      });
    }
    if (x.kind === "page") S.confirm(b, "Remove this page?", { detail: "What the chat read in it is forgotten.", yes: "Remove" }).then(function (ok) { if (ok) go(); }); else go();
  }
  function row(x) {
    var acts = [];
    if (data.can_edit && x.kind === "chosen") {
      if (!x.bad) acts.push(button("It is right", function () { S.chat("POST", "teach", { keep: x.keep }).then(function (r) { load(r.error || "Kept: " + x.words[0] + "."); }); }));
      acts.push(button("Change", function () { window.scrollTo(0, 0); write(x.edit); }), button("Forget", function () { remove(x); }));
    } else if (data.can_edit) {
      if (x.ask && !x.off) acts.push(button("Try", function () { window.scrollTo(0, 0); ask(x.ask); }));
      if (x.edit) acts.push(button(x.kind === "said" ? "Put it right" : "Edit", function () { window.scrollTo(0, 0); write(x.edit, x.kind === "said" ? "" : x.id); }));
      else if (x.kind === "meaning" && document.body.dataset.dictionaryUrl) acts.push(el("a", { class: "btn small", href: document.body.dataset.dictionaryUrl + "#catalog", text: "Open", title: "A long text: it is changed in the catalog" }));
      var gone = button("Remove", function () { remove(x, gone); }); gone.setAttribute("aria-label", "Remove " + x.words[0]); acts.push(gone);
    }
    return el("tr", { class: x.off ? "teach-off" : "" }, [
      el("td", {}, x.kind === "figure" || x.kind === "dashboard" ? names(x.words) : [x.same ? el("span", { class: "atlas-some", text: "A fact" }) : x.words[0]]),
      el("td", {}, [/^https?:/.test(x.means) ? el("a", { href: x.means, target: "_blank", rel: "noopener", text: x.means }) : el("div", { class: "teach-means", title: x.means, text: x.means || x.words[0] }),
        x.bad ? el("div", { class: "teach-bad", text: (x.kind === "page" ? "Not read: " : "No longer used: ") + x.bad }) : x.waits ? el("div", { class: "atlas-some", text: "being read\u2026" }) : el("span"),
        el("div", { class: "atlas-some", text: [KIND[x.kind], x.who, x.when, x.off ? "switched off" : ""].filter(Boolean).join(" \u00B7 ") })]),
      el("td", { class: "teach-acts" }, acts)]);
  }
  function table(rows) { return el("div", { class: "table-wrap" }, [el("table", { class: "grid teach-table" }, [el("thead", {}, [el("tr", {}, ["When you say", "It means", ""].map(function (h) { return el("th", { text: h }); }))]), el("tbody", {}, rows)])]); }
  function draw(done, undo) {
    var kids = [], filter = el("input", { type: "search", class: "teach-filter", placeholder: "Find in the list", "aria-label": "Find in the list" }), body = el("div", {});
    if (done) kids.push(el("p", { class: "teach-done", role: "status" }, [done + " ", undo ? button("Undo", undo) : el("span")]));
    if (data.said.length) kids.push(el("h2", { text: "Said not right in the chat" }), table(data.said.map(row)));
    kids.push(el("div", { class: "sec-head teach-head" }, [el("h2", { text: "What the chat was taught" }), el("span", { class: "grow" }), data.taught.length > 8 ? filter : el("span"),
      data.can_edit ? button("Suggest some", suggest) : el("span")]), body);
    if ((data.chosen || []).length) {                          // (0.19.0) nothing is decided in secret: said here, right or changed in one click
      kids.push(el("details", { class: "advanced teach-chosen", open: data.chosen.some(function (x) { return x.bad; }) ? "open" : null }, [
        el("summary", { text: "What the chat chose by itself (" + data.chosen.length + ")" }), table(data.chosen.map(row))]));
    }
    function some() {
      var t = filter.value.trim().toLowerCase(), rows = data.taught.filter(function (x) { return !t || (x.words.join(" ") + " " + x.means).toLowerCase().indexOf(t) >= 0; });
      body.replaceChildren(rows.length ? table(rows.map(row)) : el("p", { class: "atlas-some", text: t ? "Nothing with these words." : "Nothing yet. The chat finds its sources alone by their names; teach it where it is wrong." }));
    }
    filter.addEventListener("input", some); some();
    list.replaceChildren.apply(list, kids);
    var e = data.elsewhere || {}, dict = document.body.dataset.dictionaryUrl || "";
    more.replaceChildren.apply(more, dict ? ["More, for a specialist: ", el("a", { href: dict + "#catalog", text: "the catalog as text" }), e.terms ? " (" + e.terms + (e.terms > 1 ? " glossaries)" : " glossary)") : "", ", ",
      el("a", { href: dict + "#docs", text: "pages that need a sign-in" }), ", ", el("a", { href: dict + "#dashboards", text: "the dashboards the chat reads" }), e.notes ? el("span", {}, [", ", el("a", { href: dict + "#notes", text: "notes (" + e.notes + ")" })]) : ""] : []);
  }
  function load(done, undo) {
    return S.chat("GET", "teach").then(function (d) {
      if (d.error) { list.replaceChildren(wrong(d.error)); return; }
      data = d; form.hidden = false; draw(done, undo);
      if (d.taught.some(function (x) { return x.waits; })) setTimeout(function () { if (!box.value && said.hidden) load(); }, 6000);
    });
  }

  // ------------------------------------------------------------------ what the LLM proposes, source by source; kept one by one
  function suggest(ev) {
    var b = ev.target, out = el("div", { class: "teach-said" }), line = el("p", { class: "atlas-wait", role: "status", text: "Looking for the sources nobody explained\u2026" }), going = true;
    b.disabled = true;
    out.append(line, el("div", { class: "actions" }, [button("Close", function () { going = false; out.remove(); load(); })]));
    list.insertBefore(out, list.firstChild);
    S.chat("POST", "routing/suggest", {}).then(function (d) {
      var some = (d.sources || []).slice(0, 6), at = 0, n = 0;
      if (d.error || !some.length) { line.textContent = d.error || "Every index is explained already."; return; }
      (function next() {
        if (!going) return;
        if (at >= some.length) { line.textContent = n ? "Keep the ones that are right." : "Nothing to suggest."; return; }
        var s = some[at++]; line.textContent = "Reading " + s.ask.slice(s.ask.indexOf(":") + 1) + " (" + at + " of " + some.length + ")\u2026";
        S.chat("POST", "routing/suggest", { ask: s.ask }).then(function (r) {
          if (!going) return;
          if (r.error && r._status === 502) { line.textContent = r.error; return; }
          (r.routes || []).forEach(function (x) {
            n += 1;
            var k = button("Keep it", function () { k.disabled = true; S.chat("POST", "teach", { keep: { route: x } }).then(function (z) { k.replaceWith(el("span", { class: z.error ? "teach-bad" : "atlas-some", text: z.error || "kept" })); }); });
            out.insertBefore(el("div", { class: "teach-idea" }, [el("span", {}, [el("b", { text: x.words.join(", ") }), " = " + x.said]), k]), out.lastChild);
          });
          next();
        });
      })();
    });
  }
  load().then(function () { var t = decodeURIComponent((location.hash || "").slice(1)); if (t) write(t); });
})();
