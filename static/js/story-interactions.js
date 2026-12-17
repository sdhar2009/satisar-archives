// Story pages: appreciate a story, add a reflection, withdraw your own.
// ==========================================================================
// The bar and the thread below every recorded tale, chronicle entry, interview
// and folktale are real forms that POST on their own. This upgrades them to an
// in-place interaction: the appreciation count moves immediately and is corrected
// by the server's number, a reflection appears without a reload, and a member can
// take their own words back. Every failure falls back to the message the server
// sent, so nothing is swallowed.
// ==========================================================================
(function storyInteractions() {
  const meta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = meta ? meta.getAttribute('content') : '';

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
    }, 2400);
  };

  const post = async (url, body) => {
    const response = await fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'X-CSRF-Token': csrfToken,
        Accept: 'application/json',
      },
      body: JSON.stringify(body || {}),
    });
    const payload = await response.json().catch(() => ({}));
    return { ok: response.ok, payload };
  };

  // ---- Appreciate ---------------------------------------------------------
  const likeForm = document.querySelector('[data-story-like-form]');
  const likeButton = likeForm ? likeForm.querySelector('[data-story-like]') : null;
  if (likeForm && likeButton) {
    const countNode = likeButton.querySelector('[data-like-count]');
    const labelNode = likeButton.querySelector('[data-like-label]');
    const valueNode = likeForm.querySelector('[data-like-value]');

    const paint = (liked, count) => {
      likeButton.dataset.liked = String(liked);
      likeButton.classList.toggle('is-liked', liked);
      likeButton.setAttribute('aria-pressed', String(liked));
      if (labelNode) labelNode.textContent = liked ? 'Appreciated' : 'Appreciate';
      if (countNode && typeof count === 'number') countNode.textContent = String(count);
      if (valueNode) valueNode.value = liked ? '1' : '0';
    };

    likeForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (likeButton.disabled) return;

      const wasLiked = likeButton.dataset.liked === 'true';
      const previousCount = parseInt(countNode ? countNode.textContent : '0', 10) || 0;
      const next = !wasLiked;

      // Optimistic: the heart and its number move now. The server's own count
      // replaces the estimate as soon as it answers.
      paint(next, Math.max(0, previousCount + (next ? 1 : -1)));
      likeButton.disabled = true;
      try {
        const { ok, payload } = await post(likeForm.action, { liked: next });
        if (!ok) {
          if (payload.needProfile && payload.signIn) {
            window.location.assign(payload.signIn);
            return;
          }
          throw new Error(payload.error || 'Could not record that just now.');
        }
        paint(Boolean(payload.liked), payload.count);
      } catch (error) {
        paint(wasLiked, previousCount);
        toast(error.message || 'Could not record that just now.');
      } finally {
        likeButton.disabled = false;
      }
    });
  }

  // ---- Reflections --------------------------------------------------------
  const reflectionForm = document.querySelector('[data-reflection-form]');
  const reflectionList = document.querySelector('[data-reflection-list]');
  const totalNodes = document.querySelectorAll('[data-reflection-total]');

  const setTotal = (total) => {
    if (typeof total !== 'number') return;
    totalNodes.forEach((node) => { node.textContent = String(total); });
  };

  const buildReflection = (comment) => {
    const item = document.createElement('li');
    item.className = 'comment-item is-new';
    item.setAttribute('data-reflection-id', comment.id);

    if (comment.handle) {
      const link = document.createElement('a');
      link.className = 'comment-avatar-link';
      link.href = '/u/' + encodeURIComponent(comment.handle);
      link.appendChild(buildAvatar(comment));
      item.appendChild(link);
    } else {
      item.appendChild(buildAvatar(comment));
    }

    const bubble = document.createElement('div');
    bubble.className = 'comment-bubble';

    const head = document.createElement('p');
    head.className = 'comment-head';
    const strong = document.createElement('strong');
    if (comment.handle) {
      const link = document.createElement('a');
      link.href = '/u/' + encodeURIComponent(comment.handle);
      link.textContent = comment.author_name;
      strong.appendChild(link);
    } else {
      strong.textContent = comment.author_name;
    }
    const when = document.createElement('span');
    when.textContent = 'just now';
    head.append(strong, document.createTextNode(' '), when);
    head.appendChild(buildRemoveForm(comment.id));

    const text = document.createElement('p');
    text.className = 'comment-body';
    text.textContent = comment.body;

    bubble.append(head, text);
    item.appendChild(bubble);
    return item;
  };

  const buildAvatar = (comment) => {
    const avatar = document.createElement('span');
    avatar.className = 'byline-avatar avatar-' + (comment.avatar_color || 'moss');
    avatar.setAttribute('aria-hidden', 'true');
    if (comment.avatar_url) {
      const face = document.createElement('img');
      face.src = comment.avatar_url;
      face.alt = '';
      face.loading = 'lazy';
      avatar.appendChild(face);
    } else {
      avatar.textContent = (comment.author_name || '?').slice(0, 1).toUpperCase();
    }
    return avatar;
  };

  const buildRemoveForm = (id) => {
    const form = document.createElement('form');
    form.className = 'reflection-delete';
    form.method = 'post';
    form.action = reflectionForm.action + '/' + id + '/delete';
    form.setAttribute('data-reflection-delete', '');
    form.setAttribute('data-confirm', 'Remove your reflection?');
    const csrf = document.createElement('input');
    csrf.type = 'hidden';
    csrf.name = 'csrf_token';
    csrf.value = csrfToken;
    const button = document.createElement('button');
    button.type = 'submit';
    button.className = 'reflection-delete-button';
    button.textContent = 'Remove';
    form.append(csrf, button);
    return form;
  };

  if (reflectionForm && reflectionList) {
    const status = reflectionForm.querySelector('[data-reflection-status]');
    const submit = reflectionForm.querySelector('button[type="submit"]');
    const submitLabel = reflectionForm.querySelector('[data-reflection-submit-label]');
    const bodyField = reflectionForm.querySelector('[name="body"]');

    const say = (message, isError) => {
      if (!status) return;
      status.textContent = message || '';
      status.classList.toggle('is-error', Boolean(isError));
      status.classList.toggle('is-success', Boolean(message) && !isError);
    };

    reflectionForm.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (submit && submit.disabled) return;
      const body = bodyField ? bodyField.value.trim() : '';
      if (body.length < 2) {
        say('Write a line or two first.', true);
        if (bodyField) bodyField.focus();
        return;
      }
      const original = submitLabel ? submitLabel.textContent : '';
      if (submit) submit.disabled = true;
      if (submitLabel) submitLabel.textContent = 'Posting…';
      say('');
      try {
        const { ok, payload } = await post(reflectionForm.action, { body });
        if (!ok) throw new Error(payload.error || 'That reflection did not go through.');
        const empty = reflectionList.querySelector('[data-reflection-empty]');
        if (empty) empty.remove();
        reflectionList.insertBefore(buildReflection(payload.comment || {}), reflectionList.firstChild);
        if (typeof window.satisarClearDraft === 'function') window.satisarClearDraft(reflectionForm);
        if (bodyField) bodyField.value = '';
        setTotal(payload.total);
        say('Added to the thread.');
      } catch (error) {
        say(error.message || 'That reflection did not go through. Please try again.', true);
      } finally {
        if (submit) submit.disabled = false;
        if (submitLabel) submitLabel.textContent = original;
      }
    });
  }

  // ---- Withdrawing your own reflection -----------------------------------
  document.addEventListener('submit', async (event) => {
    const form = event.target.closest('[data-reflection-delete]');
    if (!form) return;
    event.preventDefault();
    if (form.dataset.busy === 'true') return;
    if (!window.confirm(form.getAttribute('data-confirm') || 'Remove your reflection?')) return;
    form.dataset.busy = 'true';
    try {
      const { ok, payload } = await post(form.action, {});
      if (!ok) throw new Error(payload.error || 'Could not remove that reflection.');
      const item = form.closest('[data-reflection-id]');
      if (item) item.remove();
      setTotal(payload.total);
      if (reflectionList && !reflectionList.querySelector('[data-reflection-id]')) {
        const empty = document.createElement('li');
        empty.className = 'comment-empty';
        empty.setAttribute('data-reflection-empty', '');
        empty.textContent = 'No reflections yet — yours would be the first.';
        reflectionList.appendChild(empty);
      }
      toast('Reflection removed');
    } catch (error) {
      toast(error.message || 'Could not remove that reflection.');
      form.dataset.busy = 'false';
    }
  });
})();
