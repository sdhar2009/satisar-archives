/* Click-to-zoom lightbox for archival story plates. */
(() => {
  const triggers = [...document.querySelectorAll("[data-plate-zoom]")];
  if (!triggers.length) return;

  triggers.forEach((trigger) => {
    const scope = trigger.closest(".archive-plate") || document;
    const dialog = scope.querySelector("[data-plate-dialog]");
    if (!dialog || typeof dialog.showModal !== "function") return;
    const closeButton = dialog.querySelector("[data-plate-close]");

    const open = () => {
      if (dialog.open) return;
      dialog.showModal();
      document.body.classList.add("is-plate-open");
    };
    const close = () => {
      if (dialog.open) dialog.close();
    };

    trigger.addEventListener("click", open);
    if (closeButton) closeButton.addEventListener("click", close);
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) close();
    });
    dialog.addEventListener("keydown", (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        close();
      }
    });
    dialog.addEventListener("close", () => {
      document.body.classList.remove("is-plate-open");
      trigger.focus();
    });
  });
})();
