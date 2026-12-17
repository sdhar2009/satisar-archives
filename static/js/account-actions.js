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
