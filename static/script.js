// Small helpers for the Task Manager pages.
// The app still works without this file; it only makes things quicker to use.

document.addEventListener("DOMContentLoaded", function () {
  // 1. Selects marked with data-autosubmit send their form as soon as the
  //    value changes (status drop-down on each task, and the filters).
  document.querySelectorAll("select[data-autosubmit]").forEach(function (select) {
    select.addEventListener("change", function () {
      select.form.submit();
    });
  });

  // 2. Forms marked with data-confirm ask "OK / Cancel" before they are sent.
  //    Used for deleting a task.
  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      if (!window.confirm(form.dataset.confirm)) {
        event.preventDefault();
      }
    });
  });

  // 3. Success messages fade out after a few seconds. Error messages stay
  //    until the page is changed, so they are not missed.
  document.querySelectorAll(".flash-success").forEach(function (message) {
    setTimeout(function () {
      message.classList.add("is-hiding");
      setTimeout(function () {
        message.remove();
      }, 400);
    }, 5000);
  });
});
