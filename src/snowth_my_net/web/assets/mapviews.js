// The networks, applications and hosts views: the server drew the SVG; this moves, zooms,
// searches it, and lets a click choose the services of a dependency. Without it the drawing is
// still there, whole, and the form still works.
(function () {
  "use strict";
  var holder = document.getElementById("map");
  var svg = document.getElementById("map-svg");
  if (!holder || !svg) { return; }
  var whole = svg.viewBox.baseVal;
  var full = {x: whole.x, y: whole.y, w: whole.width, h: whole.height};
  var cards = Array.prototype.slice.call(svg.querySelectorAll(".card"));
  var lines = Array.prototype.slice.call(svg.querySelectorAll(".line"));
  var view = {x: 0, y: 0, k: 1};              // screen = drawing * k + (x, y)

  function render() {
    svg.setAttribute("viewBox", [-view.x / view.k, -view.y / view.k,
      holder.clientWidth / view.k, holder.clientHeight / view.k].join(" "));
  }
  function fit(readable) {
    var w = holder.clientWidth, h = holder.clientHeight;
    var k = Math.min(1.3, w / full.w, h / full.h);
    var small = readable && k < 0.55;         // too small to read: open on the first boxes
    view.k = small ? 0.7 : k;
    view.x = small ? -full.x * view.k : (w - full.w * view.k) / 2 - full.x * view.k;
    view.y = small ? -full.y * view.k : (h - full.h * view.k) / 2 - full.y * view.k;
    render();
  }
  function zoom(factor, cx, cy) {
    var k = Math.min(3, Math.max(0.05, view.k * factor));
    view.x = cx - (cx - view.x) * (k / view.k);
    view.y = cy - (cy - view.y) * (k / view.k);
    view.k = k; render();
  }

  // ---------------------------------------------------------------- move and zoom
  var held = {}, moved = 0, spread = 0;
  function points() { return Object.keys(held).map(function (id) { return held[id]; }); }
  function here(ev) {
    var box = holder.getBoundingClientRect();
    return {x: ev.clientX - box.left, y: ev.clientY - box.top};
  }
  svg.addEventListener("pointerdown", function (ev) {
    if (ev.button) { return; }
    held[ev.pointerId] = here(ev);
    var p = points();
    spread = p.length === 2 ? Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y) : 0;
    if (p.length === 1) { moved = 0; }
  });
  window.addEventListener("pointermove", function (ev) {
    var before = held[ev.pointerId];
    if (!before) { return; }
    var now = here(ev);
    held[ev.pointerId] = now;
    var p = points();
    if (p.length === 2) {
      var d = Math.hypot(p[0].x - p[1].x, p[0].y - p[1].y);
      if (spread) { zoom(d / spread, (p[0].x + p[1].x) / 2, (p[0].y + p[1].y) / 2); }
      spread = d; moved = 99;
      return;
    }
    moved += Math.hypot(now.x - before.x, now.y - before.y);
    if (moved < 4) { return; }
    holder.classList.add("dragging");
    view.x += now.x - before.x; view.y += now.y - before.y; render();
  });
  function release(ev) { delete held[ev.pointerId]; holder.classList.remove("dragging"); }
  window.addEventListener("pointerup", release);
  window.addEventListener("pointercancel", release);
  svg.addEventListener("dragstart", function (ev) { ev.preventDefault(); });
  svg.addEventListener("wheel", function (ev) {
    ev.preventDefault();
    var p = here(ev);
    zoom(ev.deltaY < 0 ? 1.12 : 1 / 1.12, p.x, p.y);
  }, {passive: false});
  window.addEventListener("resize", render);

  // ---------------------------------------------------------------- a card and its lines
  function light(id) {
    var near = {};
    near[id] = true;
    lines.forEach(function (l) {
      var on = !!id && (l.dataset.a === id || l.dataset.b === id);
      l.classList.toggle("lit", on);
      if (on) { near[l.dataset.a] = near[l.dataset.b] = true; }
    });
    var any = Object.keys(near).length > 1;
    cards.forEach(function (c) { c.classList.toggle("dim", any && !near[c.dataset.id]); });
    if (!any) { search(); }
  }
  var form = document.getElementById("dep-add");
  var fields = form ? Array.prototype.slice.call(form.querySelectorAll("input[name=member]")) : [];
  function showFields() {
    var last = 0;
    fields.forEach(function (f, i) { if (f.value) { last = i + 1; } });
    fields.forEach(function (f, i) { f.hidden = i > Math.max(1, last); });
    var used = fields.map(function (f) { return f.value; });
    cards.forEach(function (c) {
      c.classList.toggle("picked", !!form && form.open && used.indexOf(c.dataset.id) >= 0);
    });
  }
  cards.forEach(function (c) {
    c.addEventListener("pointerenter", function () { light(c.dataset.id); });
    c.addEventListener("pointerleave", function () { light(""); });
    c.addEventListener("focus", function () { light(c.dataset.id); });
    c.addEventListener("blur", function () { light(""); });
    c.addEventListener("click", function (ev) {
      if (moved >= 4) { ev.preventDefault(); return; }       // the end of a drag, not a click
      if (form && form.open && !c.classList.contains("more")) {
        ev.preventDefault();
        var there = fields.filter(function (f) { return f.value === c.dataset.id; })[0];
        if (there) {                                          // clicked again: taken back
          var rest = fields.map(function (f) { return f.value; })
            .filter(function (v) { return v && v !== c.dataset.id; });
          fields.forEach(function (f, i) { f.value = rest[i] || ""; });
        } else {
          var free = fields.filter(function (f) { return !f.value; })[0];
          if (free) { free.value = c.dataset.id; }
        }
        showFields();
      }
    });
  });
  if (form) {
    form.addEventListener("toggle", showFields);
    form.addEventListener("input", showFields);
    showFields();
  }

  // ---------------------------------------------------------------- search and tools
  var box = document.getElementById("map-q");
  function search() {
    var q = box ? box.value.trim().toLowerCase() : "";
    cards.forEach(function (c) {
      c.classList.toggle("dim", !!q && (c.dataset.text || "").indexOf(q) < 0);
    });
  }
  if (box) {
    box.addEventListener("input", search);
    box.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape") { box.value = ""; search(); }
      if (ev.key !== "Enter" || !box.value) { return; }
      var first = cards.filter(function (c) { return !c.classList.contains("dim"); })[0];
      if (first) {
        var r = first.querySelector("rect");
        view.k = Math.max(view.k, 1);
        view.x = holder.clientWidth / 2 - (r.x.baseVal.value + 78) * view.k;
        view.y = holder.clientHeight / 2 - (r.y.baseVal.value + 21) * view.k;
        render();
      }
    });
  }
  var tools = document.getElementById("map-tools");
  function tool(text, label, action) {
    var b = document.createElement("button");
    b.type = "button"; b.textContent = text; b.title = label;
    b.setAttribute("aria-label", label);
    b.addEventListener("click", action);
    tools.appendChild(b);
  }
  function middle(factor) { zoom(factor, holder.clientWidth / 2, holder.clientHeight / 2); }
  tool("+", tools.dataset.in, function () { middle(1.25); });
  tool("−", tools.dataset.out, function () { middle(1 / 1.25); });
  tool("⤢", tools.dataset.fit, function () { fit(false); });
  holder.addEventListener("keydown", function (ev) {
    if (ev.target !== holder) { return; }
    var step = {ArrowLeft: [60, 0], ArrowRight: [-60, 0], ArrowUp: [0, 60], ArrowDown: [0, -60]};
    if (step[ev.key]) {
      ev.preventDefault();
      view.x += step[ev.key][0]; view.y += step[ev.key][1]; render();
    } else if (ev.key === "+") { middle(1.2); } else if (ev.key === "-") { middle(1 / 1.2); }
    else if (ev.key === "0") { fit(false); }
  });
  fit(true);
})();
