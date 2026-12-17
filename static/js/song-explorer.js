// Songs & Chants: category filters for the editorial card grid.
// Cards carry their category in data-song-category; the count and the empty
// state follow the filter, and nothing leaves the page.
(function () {
  const grid = document.querySelector('.songs-grid');
  if (!grid) return;
  const cards = Array.from(grid.querySelectorAll('[data-song]'));
  const buttons = Array.from(document.querySelectorAll('[data-song-filter]'));
  const count = document.querySelector('[data-song-count]');
  const empty = document.querySelector('[data-song-empty]');
  const clear = document.querySelector('[data-song-clear]');

  const apply = (category) => {
    let visible = 0;
    cards.forEach((card) => {
      const show = category === 'All songs' || card.dataset.songCategory === category;
      card.hidden = !show;
      if (show) visible += 1;
    });
    buttons.forEach((button) => {
      const active = button.dataset.songFilter === category;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', String(active));
    });
    if (count) count.textContent = String(visible);
    if (empty) empty.hidden = visible !== 0;
  };

  buttons.forEach((button) => {
    button.addEventListener('click', () => apply(button.dataset.songFilter));
  });
  if (clear) clear.addEventListener('click', () => apply('All songs'));
})();
