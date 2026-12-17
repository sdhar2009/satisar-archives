(() => {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";

  // ---- Reactions -------------------------------------------------------
  // The three pills above a story carried data-reaction with no handler, so
  // tapping one did nothing at all.
  const slug = (window.location.pathname.match(/^\/stories\/([^/]+)\/?$/) || [])[1];

  document.querySelectorAll("[data-reaction]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!slug || button.disabled) return;
      button.disabled = true;
      try {
        const response = await fetch("/api/stories/" + encodeURIComponent(slug) + "/reactions", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({ kind: button.dataset.reaction }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Could not record that reaction.");
        const active = Boolean(result.active);
        button.classList.toggle("is-active", active);
        button.setAttribute("aria-pressed", String(active));
        const count = button.querySelector("[data-reaction-count]");
        const tally = result.counts && result.counts[button.dataset.reaction];
        if (count && typeof tally === "number") count.textContent = String(tally);
      } catch (error) {
        // Leave the pill as it was; the reader can try again.
      } finally {
        button.disabled = false;
      }
    });
  });

  document.querySelectorAll("[data-story-favorite]").forEach((button) => {
    button.addEventListener("click", async () => {
      const status = button.parentElement.querySelector("[data-favorite-status]") ||
        button.closest("header, .engagement-bar")?.querySelector("[data-favorite-status]");
      const nextSaved = button.dataset.saved !== "true";
      button.disabled = true;
      if (status) status.textContent = "Saving…";
      try {
        const response = await fetch(button.dataset.favoriteUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({ saved: nextSaved }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.error || "Could not save this story.");
        button.dataset.saved = String(result.saved);
        button.setAttribute("aria-pressed", String(result.saved));
        const label = button.querySelector("[data-favorite-label]");
        // A compact pill (the community story bar, the unified interaction bar)
        // uses one word; the older wide button keeps its full sentence.
        const shortLabel = button.classList.contains("community-favorite") ||
          button.classList.contains("save-button");
        if (label) label.textContent = result.saved
          ? (shortLabel ? "Saved" : "Saved to your favourites")
          : (shortLabel ? "Save" : "Save to your favourites");
        const icon = button.querySelector("[aria-hidden='true']");
        if (icon) icon.textContent = result.saved ? "♥" : "♡";
        if (status) status.textContent = result.saved ? "Added to your saved stories." : "Removed from your saved stories.";
      } catch (error) {
        if (status) status.textContent = error.message || "Could not save this story. Please try again.";
      } finally {
        button.disabled = false;
      }
    });
  });
})();
