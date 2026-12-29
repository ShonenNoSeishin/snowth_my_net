// The setup form works without this script; it only hides what does not apply: the v3 fields
// of a v2c credential (and the reverse), and the empty credential rows until they are wanted.
(function () {
  "use strict";
  function sync(select) {
    var block = select.closest("fieldset");
    if (!block) { return; }
    var v3 = select.value === "3";
    block.querySelectorAll(".v2c").forEach(function (el) { el.hidden = v3; });
    block.querySelectorAll(".v3").forEach(function (el) { el.hidden = !v3; });
  }
  document.querySelectorAll('select[name$="_version"]').forEach(function (select) {
    sync(select);
    select.addEventListener("change", function () { sync(select); });
  });
  document.querySelectorAll("fieldset.cred[data-unused]").forEach(function (row) {
    row.hidden = true;
  });
  var add = document.querySelector("button.add-cred");
  function hiddenRows() { return document.querySelectorAll("fieldset.cred[hidden]"); }
  if (add && hiddenRows().length) {
    add.hidden = false;
    add.addEventListener("click", function () {
      var rows = hiddenRows();
      if (!rows.length) { return; }
      rows[0].hidden = false;
      var first = rows[0].querySelector("input");
      if (first) { first.focus(); }
      if (rows.length === 1) { add.hidden = true; }
    });
  }
  // A field being corrected no longer shows the error of the last attempt.
  document.querySelectorAll('[aria-invalid="true"]').forEach(function (field) {
    field.addEventListener("input", function () {
      field.removeAttribute("aria-invalid");
      var error = document.getElementById(field.id + "-error");
      if (error) { error.hidden = true; }
    }, { once: true });
  });
  // The portable edition: the mission is open, go to it.
  var go = document.querySelector("a[data-go]");
  if (go) { window.location.assign(go.href); }
  var form = document.querySelector("form.setup");
  if (form) {
    form.addEventListener("submit", function () {
      var button = form.querySelector('button[type="submit"]');
      if (button) { button.disabled = true; button.setAttribute("aria-busy", "true"); }
    });
  }
})();
