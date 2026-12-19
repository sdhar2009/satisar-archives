(() => {
  const tabs = document.querySelector("[data-story-tabs]");
  if (!tabs) return;
  const buttons = [...tabs.querySelectorAll("[data-story-tab]")];
  const panels = [...document.querySelectorAll("[data-story-panel]")];

  const select = (id, updateHash = true) => {
    const chosen = buttons.find((button) => button.dataset.storyTab === id) || buttons[0];
    buttons.forEach((button) => {
      const active = button === chosen;
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
    });
    panels.forEach((panel) => { panel.hidden = panel.id !== chosen.dataset.storyTab; });
    if (updateHash && location.hash !== `#${chosen.dataset.storyTab}`) {
      history.replaceState(null, "", `#${chosen.dataset.storyTab}`);
    }
  };

  buttons.forEach((button, index) => {
    button.addEventListener("click", () => select(button.dataset.storyTab));
    button.addEventListener("keydown", (event) => {
      if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
        : (index + (event.key === "ArrowRight" ? 1 : -1) + buttons.length) % buttons.length;
      buttons[next].focus();
      select(buttons[next].dataset.storyTab);
    });
  });

  const initial = location.hash.slice(1);
  const hashAliases = {
    "memories-of-home": "interviews",
    "rajatarangini": "rajatarangini-collection",
    "recorded": "recorded-archive",
  };
  const initialTab = hashAliases[initial] || initial;
  select(buttons.some((button) => button.dataset.storyTab === initialTab)
    ? initialTab : buttons[0].dataset.storyTab, false);
  const hashTarget = document.getElementById(hashAliases[initial] || initial);
  if (hashTarget && hashTarget.hasAttribute("data-story-panel")) {
    hashTarget.scrollIntoView();
  }

  // ---- Community panel: filter the shared stories by topic ----------------
  // The chips carried data-community-filter with nothing listening, so the
  // topic filter on the community shelf never did anything.
  const chips = [...document.querySelectorAll("[data-community-filter]")];
  const feed = document.querySelector("[data-community-feed]");
  if (chips.length && feed) {
    const cards = [...feed.querySelectorAll("[data-community-category]")];
    const ALL = "All stories";

    const apply = (category) => {
      let shown = 0;
      cards.forEach((card) => {
        const visible = category === ALL || card.dataset.communityCategory === category;
        card.hidden = !visible;
        if (visible) shown += 1;
      });
      chips.forEach((chip) => {
        const active = chip.dataset.communityFilter === category;
        chip.classList.toggle("is-active", active);
        chip.setAttribute("aria-pressed", String(active));
      });
      let empty = feed.querySelector("[data-community-empty]");
      if (!shown && !empty) {
        empty = document.createElement("p");
        empty.className = "rail-note";
        empty.setAttribute("data-community-empty", "");
        empty.textContent = "No stories in this topic yet.";
        feed.appendChild(empty);
      } else if (shown && empty) {
        empty.remove();
      }
    };

    chips.forEach((chip) => {
      chip.addEventListener("click", () => apply(chip.dataset.communityFilter || ALL));
    });
  }
})();
