// Account actions: sign out of this browser.
// ==========================================================================
// The profile page shipped a "Sign out" button with data-signout and no
// handler, so pressing it did nothing at all. The endpoint already existed.
// ==========================================================================
(function () {
  const button = document.querySelector('[data-signout]');
  if (!button) return;
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  button.addEventListener('click', async () => {
    const original = button.textContent;
    button.disabled = true;
    button.textContent = 'Signing out…';
    try {
      const response = await fetch('/api/auth/signout', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrfToken,
          Accept: 'application/json',
        },
        body: JSON.stringify({}),
      });
      if (!response.ok) throw new Error('Could not sign out.');
      window.location.assign('/profile');
    } catch (error) {
      button.disabled = false;
      button.textContent = original;
      window.alert(error.message || 'Could not sign out. Please try again.');
    }
  });
})();

// Hold to delete: keep the delete button pressed for 2.5 seconds to submit
// the profile deletion form. Releasing early or moving away cancels it.
(function () {
  const HOLD_MS = 2500;
  const buttons = document.querySelectorAll('[data-hold-delete]');
  buttons.forEach((button) => {
    const form = button.closest('form');
    const fill = button.querySelector('[data-hold-fill]');
    const label = button.querySelector('[data-hold-label]');
    if (!form || !fill || !label) return;
    const holdAttr = parseInt(button.getAttribute('data-hold-ms'), 10);
    const holdMs = Number.isFinite(holdAttr) && holdAttr > 0 ? holdAttr : HOLD_MS;
    const idleText = button.getAttribute('data-label-idle') || 'Hold to delete account';
    const holdingText = button.getAttribute('data-label-holding') || 'Keep holding...';
    const doneText = button.getAttribute('data-label-done') || 'Deleting...';
    let timer = null;
    let holding = false;
    let submitted = false;

    function cancel() {
      if (submitted || !holding) return;
      holding = false;
      if (timer) {
        window.clearTimeout(timer);
        timer = null;
      }
      button.classList.remove('is-holding');
      fill.style.transition = 'none';
      fill.style.width = '0%';
      label.textContent = idleText;
    }

    function complete() {
      if (submitted) return;
      submitted = true;
      holding = false;
      timer = null;
      button.classList.remove('is-holding');
      button.classList.add('is-deleting');
      fill.style.transition = 'none';
      fill.style.width = '100%';
      label.textContent = doneText;
      button.disabled = true;
      if (typeof form.requestSubmit === 'function') {
        form.requestSubmit();
      } else {
        form.submit();
      }
    }

    function start() {
      if (holding || submitted) return;
      holding = true;
      button.classList.add('is-holding');
      fill.style.transition = 'none';
      fill.style.width = '0%';
      // Force a reflow so the width transition starts from zero.
      void fill.offsetWidth;
      fill.style.transition = 'width ' + holdMs + 'ms linear';
      fill.style.width = '100%';
      label.textContent = holdingText;
      timer = window.setTimeout(complete, holdMs);
    }

    function isHoldKey(event) {
      return event.key === ' ' || event.key === 'Spacebar' || event.key === 'Enter';
    }

    button.addEventListener('pointerdown', (event) => {
      if (event.button !== undefined && event.button !== 0) return;
      start();
    });
    button.addEventListener('pointerup', cancel);
    button.addEventListener('pointerleave', cancel);
    button.addEventListener('pointercancel', cancel);
    window.addEventListener('pointerup', cancel);
    window.addEventListener('blur', cancel);
    button.addEventListener('keydown', (event) => {
      if (!isHoldKey(event)) return;
      event.preventDefault();
      if (event.repeat) return;
      start();
    });
    button.addEventListener('keyup', (event) => {
      if (!isHoldKey(event)) return;
      event.preventDefault();
      cancel();
    });
    button.addEventListener('contextmenu', (event) => event.preventDefault());
    button.addEventListener('blur', cancel);
  });
})();
