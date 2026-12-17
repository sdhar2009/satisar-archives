// Profile page: a privacy switch saves the moment it is flipped.
// ==========================================================================
// The switches live inside the profile form, so without JavaScript they are
// carried by "Save profile" like every other field — nothing is lost. With
// JavaScript, each flip posts just that one setting, shows a quiet "Saved"
// beside the row and reverts the box if the request fails, so a member never
// has to wonder whether the archive heard her.
// ==========================================================================
(function profilePrivacy() {
  const block = document.querySelector('.privacy-block');
  if (!block) return;

  const meta = document.querySelector('meta[name="csrf-token"]');
  const token = meta ? meta.getAttribute('content') : '';
  const endpoint = '/api/profile/privacy';

  const statusFor = (label) => {
    let status = label.querySelector('.privacy-status');
    if (status) return status;
    status = document.createElement('span');
    status.className = 'privacy-status';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    // Beside the words, not the box: the switch column stays aligned.
    const copy = label.querySelector('span');
    (copy || label).appendChild(status);
    return status;
  };

  const say = (label, message, isError) => {
    const status = statusFor(label);
    status.textContent = message || '';
    status.classList.toggle('is-error', Boolean(isError));
    status.classList.toggle('is-visible', Boolean(message));
  };

  const boxes = block.querySelectorAll('input[type="checkbox"][name]');
  Array.prototype.forEach.call(boxes, (box) => {
    const name = box.getAttribute('name');
    if (!name) return;
    const label = box.closest('.consent-field') || block;

    box.addEventListener('change', async () => {
      const wanted = box.checked;
      const hidden = label.querySelector(`input[type="hidden"][name="${name}"]`);
      box.disabled = true;
      say(label, 'Saving…', false);
      try {
        const response = await fetch(endpoint, {
          method: 'POST',
          credentials: 'same-origin',
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': token,
            Accept: 'application/json',
          },
          body: JSON.stringify({ field: name, value: wanted }),
        });
        const result = await response.json().catch(() => ({}));
        if (!response.ok || !result.ok) {
          throw new Error(result.error || 'That setting did not save.');
        }
        if (hidden) hidden.value = wanted ? '1' : '0';
        say(label, 'Saved', false);
        window.setTimeout(() => say(label, '', false), 2400);
      } catch (error) {
        // Put the switch back exactly where it was, so the box never claims a
        // setting the archive did not keep.
        box.checked = !wanted;
        if (hidden) hidden.value = box.checked ? '1' : '0';
        say(label, error.message || 'That setting did not save — try again.', true);
      } finally {
        box.disabled = false;
      }
    });
  });
})();
