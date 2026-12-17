// Suggest a correction page: own draft memory and async submission.
(function () {
  const form = document.querySelector('[data-suggest-form]');
  if (!form) return;

  const status = form.querySelector('[data-suggest-status]');
  const submit = form.querySelector('button[type="submit"]');
  const csrfInput = form.querySelector('[name="csrf_token"]');
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = (csrfInput ? csrfInput.value : '') || (csrfMeta ? csrfMeta.getAttribute('content') : '') || '';
  const DRAFT_KEY = 'satisar-suggest-draft-v1';
  const LEGACY_PREFIX = 'satisar_draft_v1_/suggest';
  const DRAFT_FIELDS = [
    'target', 'field_name', 'suggested_value', 'rationale', 'contributor_name', 'email',
  ];
  const TEXT_FIELDS = ['suggested_value', 'rationale', 'contributor_name', 'email'];
  const draftPill = document.querySelector('[data-draft-pill]');
  let draftTimer = null;
  let inFlight = false;

  const field = (name) => form.querySelector('[name="' + name + '"]');

  const say = (message, isError) => {
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('is-error', Boolean(isError));
    status.classList.toggle('is-success', Boolean(message) && !isError);
  };

  const draftStore = () => {
    try {
      return window.localStorage;
    } catch (error) {
      return null; // private mode: the form still works, it just cannot remember.
    }
  };

  const hideDraftPill = () => {
    if (draftPill) draftPill.hidden = true;
  };

  const readDraft = () => {
    const store = draftStore();
    if (!store) return null;
    try {
      const raw = store.getItem(DRAFT_KEY);
      const data = raw ? JSON.parse(raw) : null;
      return data && data.values && typeof data.values === 'object' ? data : null;
    } catch (error) {
      return null;
    }
  };

  const clearLegacyDrafts = (store) => {
    try {
      const keys = Object.keys(store).filter((key) => key.indexOf(LEGACY_PREFIX) === 0);
      keys.forEach((key) => store.removeItem(key));
    } catch (error) {
      /* nothing to clear */
    }
  };

  const clearDraft = () => {
    window.clearTimeout(draftTimer);
    draftTimer = null;
    const store = draftStore();
    if (store) {
      try { store.removeItem(DRAFT_KEY); } catch (error) { /* nothing to clear */ }
      clearLegacyDrafts(store);
    }
    hideDraftPill();
  };

  const saveDraft = () => {
    const store = draftStore();
    if (!store) return;
    const values = {};
    let hasContent = false;
    DRAFT_FIELDS.forEach((name) => {
      const input = field(name);
      if (!input) return;
      const value = String(input.value || '');
      values[name] = value;
      if (TEXT_FIELDS.indexOf(name) !== -1 && value.trim()) hasContent = true;
    });
    try {
      if (hasContent) store.setItem(DRAFT_KEY, JSON.stringify({ values, saved_at: Date.now() }));
      else store.removeItem(DRAFT_KEY);
    } catch (error) {
      /* A full or blocked store must never interrupt writing. */
    }
  };

  const queueDraftSave = () => {
    window.clearTimeout(draftTimer);
    draftTimer = window.setTimeout(saveDraft, 400);
  };

  // A no-JS submit lands on /suggest?sent=1: drop the saved copy so an old
  // draft can never reappear after a confirmed submission.
  const sentPage = new URLSearchParams(window.location.search).get('sent') === '1';
  if (sentPage) {
    clearDraft();
  } else {
    const savedDraft = readDraft();
    if (savedDraft) {
      let restored = false;
      DRAFT_FIELDS.forEach((name) => {
        const input = field(name);
        if (!input) return;
        const value = savedDraft.values[name];
        if (input.tagName === 'SELECT') {
          if (typeof value !== 'string' || !value) return;
          const exists = Array.from(input.options).some((option) => option.value === value);
          if (exists && input.value !== value) {
            input.value = value;
            restored = true;
          }
          return;
        }
        if (typeof value !== 'string' || !value.trim() || input.value) return;
        input.value = value;
        restored = true;
      });
      if (restored && draftPill) draftPill.hidden = false;
    }
  }

  DRAFT_FIELDS.forEach((name) => {
    const input = field(name);
    if (!input) return;
    input.addEventListener('input', queueDraftSave);
    input.addEventListener('change', queueDraftSave);
  });

  const clearButton = document.querySelector('[data-draft-clear]');
  if (clearButton) {
    clearButton.addEventListener('click', () => {
      clearDraft();
      form.reset();
      say('');
    });
  }
  const dismissButton = document.querySelector('[data-draft-dismiss]');
  if (dismissButton) dismissButton.addEventListener('click', hideDraftPill);

  // Keep the draft while the page is being left, unless the submit clears it.
  window.addEventListener('pagehide', saveDraft);

  const validate = () => {
    const errors = [];
    const target = field('target');
    if (!target || !target.value) errors.push('Choose the entry you would like to correct.');
    const fieldName = field('field_name');
    if (!fieldName || !fieldName.value) {
      errors.push('Choose which part of the entry needs correcting.');
    }
    const suggested = field('suggested_value');
    const suggestedValue = suggested ? suggested.value.trim() : '';
    if (suggestedValue.length < 3) {
      errors.push('Write the corrected wording you propose.');
    } else if (suggestedValue.length > 4000) {
      errors.push('Please keep the proposed wording under 4000 characters.');
    }
    const name = field('contributor_name');
    const contributorName = name ? name.value.trim() : '';
    if (!contributorName) {
      errors.push('Add the name a keeper can credit this suggestion to.');
    } else if (contributorName.length > 120) {
      errors.push('Please keep your name under 120 characters.');
    }
    const email = field('email');
    const emailValue = email ? email.value.trim() : '';
    if (emailValue && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(emailValue)) {
      errors.push('That email address does not look right.');
    }
    return errors;
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (inFlight) return;
    const errors = validate();
    if (errors.length) {
      // Keep the saved draft intact when validation stops the submit.
      saveDraft();
      say(errors.join(' '), true);
      return;
    }
    inFlight = true;
    if (submit) submit.disabled = true;
    const originalLabel = submit ? submit.textContent : '';
    if (submit) submit.textContent = 'Sending…';
    say('');
    const payload = {
      target: (field('target') || {}).value || '',
      field_name: (field('field_name') || {}).value || '',
      suggested_value: (field('suggested_value') || {}).value || '',
      rationale: (field('rationale') || {}).value || '',
      contributor_name: (field('contributor_name') || {}).value || '',
      email: (field('email') || {}).value || '',
    };
    try {
      const response = await fetch('/suggest', {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'X-CSRF-Token': csrfToken,
        },
        body: JSON.stringify(payload),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok || !result.ok) {
        const message = Array.isArray(result.errors) && result.errors.length
          ? result.errors.join(' ')
          : (result.error || 'Your suggestion could not be saved. Your draft is safe — please try again.');
        throw new Error(message);
      }
      // Clear the local draft before resetting the form or showing success.
      clearDraft();
      form.reset();
      say(result.message || 'Received. The archive desk will read it — thank you.');
    } catch (error) {
      // Validation, network or storage failure: keep the draft intact.
      saveDraft();
      say(
        error.message || 'Your suggestion could not be saved. Your draft is safe — please try again.',
        true
      );
    } finally {
      inFlight = false;
      if (submit) {
        submit.disabled = false;
        submit.textContent = originalLabel;
      }
    }
  });
})();
