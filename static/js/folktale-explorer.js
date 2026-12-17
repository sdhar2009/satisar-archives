// Folktales page: search, category filters, "Saved stories", and save buttons.
// ==========================================================================
// FOLKTALES — the explorer on /folktales
// The chips, the search box, the saved filter and the card save buttons were
// markup and CSS with nothing behind them: no script on the page ever read
// them, so every one of those controls was inert. This wires them to the
// cards already on the page and to the existing favourites endpoint.
// ==========================================================================
(function () {
  const explorer = document.querySelector('[data-folktale-explorer]');
  if (!explorer) return;

  const cards = Array.from(explorer.querySelectorAll('[data-tale]'));
  const chips = Array.from(explorer.querySelectorAll('[data-category-filter]'));
  const search = explorer.querySelector('[data-search]');
  const savedChip = explorer.querySelector('[data-saved-filter]');
  const savedCount = explorer.querySelector('[data-saved-count]');
  const visibleCount = explorer.querySelector('[data-visible-count]');
  const empty = explorer.querySelector('[data-empty-state]');
  const clear = explorer.querySelector('[data-clear-filters]');
  const status = explorer.querySelector('[data-tale-status]');
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  const ALL = 'All stories';
  let category = ALL;
  let savedOnly = false;

  const say = (message, isError) => {
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('is-error', Boolean(isError));
  };

  const savedTotal = () => cards.filter((card) => card.dataset.saved === 'true').length;

  const paintSavedCount = () => {
    if (savedCount) savedCount.textContent = String(savedTotal());
  };

  const apply = () => {
    const term = (search && search.value ? search.value : '').trim().toLowerCase();
    let shown = 0;
    cards.forEach((card) => {
      const haystack = (card.textContent || '').toLowerCase();
      const matchesCategory = category === ALL || card.dataset.category === category;
      const matchesTerm = !term || haystack.indexOf(term) !== -1;
      const matchesSaved = !savedOnly || card.dataset.saved === 'true';
      const visible = matchesCategory && matchesTerm && matchesSaved;
      card.hidden = !visible;
      if (visible) shown += 1;
    });
    if (visibleCount) visibleCount.textContent = String(shown);
    if (empty) empty.hidden = shown !== 0;
    chips.forEach((chip) => {
      const active = chip.dataset.categoryFilter === category;
      chip.classList.toggle('is-active', active);
      chip.setAttribute('aria-pressed', String(active));
    });
    if (savedChip) {
      savedChip.classList.toggle('is-active', savedOnly);
      savedChip.setAttribute('aria-pressed', String(savedOnly));
    }
  };

  chips.forEach((chip) => {
    chip.addEventListener('click', () => {
      category = chip.dataset.categoryFilter || ALL;
      say('');
      apply();
    });
  });

  if (search) {
    search.addEventListener('input', () => {
      say('');
      apply();
    });
  }

  if (savedChip) {
    savedChip.addEventListener('click', () => {
      savedOnly = !savedOnly;
      if (savedOnly && savedTotal() === 0) {
        say('Nothing saved yet. Tap “Save ♡” on a story to keep it here.');
      } else {
        say('');
      }
      apply();
    });
  }

  if (clear) {
    clear.addEventListener('click', () => {
      category = ALL;
      savedOnly = false;
      if (search) search.value = '';
      say('');
      apply();
    });
  }

  // ---- Save / unsave a tale ----------------------------------------------
  const setButton = (button, saved) => {
    button.dataset.saved = String(saved);
    button.setAttribute('aria-pressed', String(saved));
    button.classList.toggle('is-saved', saved);
    button.textContent = saved ? 'Saved ♥' : 'Save ♡';
  };

  explorer.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-save-tale]');
    if (!button) return;
    const slug = button.dataset.saveTale;
    if (!slug) return;
    const card = button.closest('[data-tale]');
    const nextSaved = button.getAttribute('aria-pressed') !== 'true';
    button.disabled = true;
    say(nextSaved ? 'Saving…' : 'Removing…');
    try {
      const response = await fetch('/api/story-favorites/folktale/' + encodeURIComponent(slug), {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrfToken,
          Accept: 'application/json',
        },
        body: JSON.stringify({ saved: nextSaved }),
      });
      const result = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(result.error || 'Could not save that story.');
      const saved = Boolean(result.saved);
      setButton(button, saved);
      if (card) card.dataset.saved = String(saved);
      paintSavedCount();
      say(saved ? 'Saved to your favourites.' : 'Removed from your favourites.');
      apply();
    } catch (error) {
      say(error.message || 'Could not save that story. Please try again.', true);
    } finally {
      button.disabled = false;
    }
  });

  paintSavedCount();
  apply();
})();
