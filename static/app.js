// Submit the dashboard filters as soon as a dropdown changes. This lives in
// a file because the Content Security Policy blocks inline onchange handlers.
// Without JavaScript, the Search button still submits the same form.
document.addEventListener("change", function (event) {
  var control = event.target;

  if (control.matches("select[data-auto-submit]") && control.form) {
    control.form.submit();
  }
});

// Ask before submitting a form marked data-confirm="question", for actions
// such as deactivating an account. Without JavaScript the form still works.
document.addEventListener("submit", function (event) {
  var question = event.target.getAttribute("data-confirm");

  if (question && !window.confirm(question)) {
    event.preventDefault();
  }
});

// Enhance the staff form only. Without JS each ticket remains selectable.
(function () {
  const group = document.getElementById("page-selection");
  if (!group) return;

  const toggle = document.getElementById("select-visible");
  const count = document.getElementById("selection-count");
  const boxes = Array.from(document.querySelectorAll('input[form="bulk-status"][name="selection"]'));

  function refreshSelection() {
    const selected = boxes.filter(box => box.checked).length;
    toggle.checked = selected === boxes.length;
    toggle.indeterminate = selected > 0 && selected < boxes.length;
    count.textContent = selected + " of " + boxes.length + " selected";
  }

  document.getElementById("bulk-status").addEventListener("submit", function (event) {
    const selected = boxes.filter(box => box.checked).length;
    const assigning = event.submitter && event.submitter.value === "assign";
    const target = document.getElementById(assigning ? "bulk-owner" : "bulk-target");
    if (!selected || !target || !target.value) return;

    const items = selected + (selected === 1 ? " ticket" : " tickets");
    const question = assigning
      ? "Assign " + items + " to " + target.value + "?"
      : "Change status of " + items + " to " + target.value + "?";
    if (!window.confirm(question)) event.preventDefault();
  });

  toggle.addEventListener("change", function () {
    boxes.forEach(box => { box.checked = toggle.checked; });
    refreshSelection();
  });
  boxes.forEach(box => box.addEventListener("change", refreshSelection));
  window.addEventListener("pageshow", refreshSelection);
  refreshSelection();
  group.hidden = false;
})();
