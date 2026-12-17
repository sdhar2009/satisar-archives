// Story page: the Share menu, and "Copy link".
// ==========================================================================
// SHARE — the cluster under a story's title
// The toggle, the four options and the copy button were markup with no
// script behind them, so the menu could never open and "Copy link" did
// nothing. This opens it, closes it on an outside click or Escape, and
// copies the story's address.
// ==========================================================================
(function () {
  const cluster = document.querySelector('[data-share-menu]');
  if (!cluster) return;
  const toggle = cluster.querySelector('[data-share-toggle]');
  const options = cluster.querySelector('[data-share-options]');
  if (!toggle || !options) return;

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  const setOpen = (open) => {
    options.hidden = !open;
    toggle.setAttribute('aria-expanded', String(open));
    cluster.classList.toggle('is-open', open);
    if (open) {
      const first = options.querySelector('[data-share]');
      if (first) first.focus({ preventScroll: true });
    }
  };

  // A small, accessible confirmation. The toast host is announced politely and
  // sits above the page in both themes; it respects the page's reduced motion.
  const toast = (message) => {
    const host = document.querySelector('[data-toast-host]');
    if (!host) return;
    const node = document.createElement('div');
    node.className = 'toast';
    node.setAttribute('role', 'status');
    node.textContent = message;
    host.appendChild(node);
    window.setTimeout(() => {
      node.classList.add('is-leaving');
      window.setTimeout(() => node.remove(), 500);
    }, 2200);
  };

  toggle.addEventListener('click', (event) => {
    event.stopPropagation();
    setOpen(options.hidden);
  });

  document.addEventListener('click', (event) => {
    if (!cluster.contains(event.target)) setOpen(false);
  });

  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !options.hidden) {
      setOpen(false);
      toggle.focus();
    }
  });

  const noteChannel = (channel) => {
    // Best effort: the archive counts shares, but a failure must never stop a
    // reader from copying the link.
    const match = window.location.pathname.match(/^\/stories\/([^/]+)\/?$/);
    if (!match) return;
    fetch('/api/stories/' + encodeURIComponent(match[1]) + '/share', {
      method: 'POST',
      credentials: 'same-origin',
      keepalive: true,
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrfToken,
        Accept: 'application/json',
      },
      body: JSON.stringify({ channel }),
    }).catch(function () {});
  };

  // A phone's own share sheet is the frictionless path: WhatsApp, Instagram and
  // Messages all appear there without the reader hunting for an icon. The
  // button only exists when the browser can actually honour it.
  const nativeButton = options.querySelector('[data-share="native"]');
  if (nativeButton && typeof navigator.share === 'function') {
    nativeButton.hidden = false;
    nativeButton.addEventListener('click', async () => {
      try {
        await navigator.share({
          title: document.title,
          text: (document.querySelector('meta[name="description"]') || {}).content || '',
          url: window.location.href,
        });
        noteChannel('native');
      } catch (error) {
        if (error && error.name === 'AbortError') return;
        toast('Sharing is unavailable — copy the link instead');
      }
      setOpen(false);
    });
  }

  const copyButton = options.querySelector('[data-share="copy"]');
  if (copyButton) {
    const original = copyButton.innerHTML;
    let resetTimer = null;
    const flash = (text) => {
      copyButton.textContent = text;
      window.clearTimeout(resetTimer);
      resetTimer = window.setTimeout(function () {
        copyButton.innerHTML = original;
      }, 1800);
    };
    copyButton.addEventListener('click', async () => {
      const url = window.location.href;
      let copied = false;
      try {
        await navigator.clipboard.writeText(url);
        copied = true;
      } catch (error) {
        try {
          const field = document.createElement('textarea');
          field.value = url;
          field.setAttribute('readonly', '');
          field.style.position = 'fixed';
          field.style.opacity = '0';
          document.body.appendChild(field);
          field.select();
          copied = document.execCommand('copy');
          document.body.removeChild(field);
        } catch (fallbackError) {
          copied = false;
        }
      }
      flash(copied ? 'Link copied ✓' : 'Press Ctrl+C to copy');
      toast(copied ? 'Link copied' : 'Press Ctrl+C to copy the link');
      if (!copied) window.prompt('Copy this link', url);
      setOpen(false);
      noteChannel('copy');
    });
  }

  options.querySelectorAll('a[data-share]').forEach((link) => {
    link.addEventListener('click', () => {
      noteChannel(link.getAttribute('data-share'));
      setOpen(false);
    });
  });
})();
