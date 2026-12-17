// Reader controls: one remembered text size for every story and interview.
// Only the prose is scaled (see the [data-reading-size] rules in globals.css);
// headers, controls and the page layout stay at their designed size.
(function () {
  const KEY = 'satisar-reading-size';
  const SIZES = ['sm', 'md', 'lg'];
  const root = document.documentElement;

  let saved = null;
  try {
    saved = window.localStorage.getItem(KEY);
  } catch (error) {
    saved = null; // private mode or storage disabled: the controls still work.
  }

  const setButtons = (size) => {
    document.querySelectorAll('button[data-reading-size]').forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.readingSize === size));
    });
  };

  const apply = (size) => {
    if (!SIZES.includes(size)) return;
    if (size === 'md') root.removeAttribute('data-reading-size');
    else root.setAttribute('data-reading-size', size);
    setButtons(size);
  };

  if (saved && SIZES.includes(saved) && saved !== 'md') apply(saved);
  else setButtons('md');

  document.querySelectorAll('[data-reader-tools]').forEach((tools) => {
    tools.querySelectorAll('button[data-reading-size]').forEach((button) => {
      button.addEventListener('click', () => {
        const size = button.dataset.readingSize;
        apply(size);
        try {
          window.localStorage.setItem(KEY, size);
        } catch (error) {
          /* A refused write must never break reading. */
        }
      });
    });
  });
})();
