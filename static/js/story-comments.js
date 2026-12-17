// Story page: post a comment without leaving the page.
// ==========================================================================
// COMMENTS — the composer under a story
// The form had no handler, so pressing "Post comment" submitted it as a GET
// and put the whole comment into the address bar and the browser history,
// posting nothing. This sends it to the story's comment endpoint, appends the
// result and clears the box. The template now carries method/action too, so
// even the no-script path can never put the text in the URL.
// ==========================================================================
(function () {
  const form = document.querySelector('[data-comment-form]');
  if (!form) return;

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
  const status = form.querySelector('[data-comment-status]');
  const submit = form.querySelector('button[type="submit"]');
  const submitLabel = form.querySelector('[data-comment-submit-label]');
  const bodyField = form.querySelector('[name="body"]');
  const nameField = form.querySelector('[name="authorName"]');
  const list = document.querySelector('[data-comment-list]');
  const totalNodes = document.querySelectorAll('[data-comments-total]');

  const endpoint = form.getAttribute('action') ||
    (window.location.pathname.replace(/\/$/, '') + '/comments');

  const say = (message, isError) => {
    if (!status) return;
    status.textContent = message || '';
    status.classList.toggle('is-error', Boolean(isError));
  };

  const render = (comment, total) => {
    if (!list) return;
    const empty = list.querySelector('[data-comment-empty]');
    if (empty) empty.remove();

    const item = document.createElement('li');
    item.className = 'comment-item';

    const initial = (comment.author_name || '?').slice(0, 1).toUpperCase();
    let avatar;
    if (comment.handle) {
      avatar = document.createElement('a');
      avatar.className = 'comment-avatar-link';
      avatar.href = '/u/' + encodeURIComponent(comment.handle);
    } else {
      avatar = document.createElement('span');
    }
    const bubbleAvatar = document.createElement('span');
    bubbleAvatar.className = 'byline-avatar avatar-' + (comment.avatar_color || 'moss');
    bubbleAvatar.setAttribute('aria-hidden', 'true');
    if (comment.avatar_url) {
      const face = document.createElement('img');
      face.src = comment.avatar_url;
      face.alt = '';
      face.loading = 'lazy';
      bubbleAvatar.appendChild(face);
    } else {
      bubbleAvatar.textContent = initial;
    }
    avatar.appendChild(bubbleAvatar);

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

    const text = document.createElement('p');
    text.className = 'comment-body';
    text.textContent = comment.body;

    bubble.append(head, text);
    item.append(avatar, bubble);
    list.insertBefore(item, list.firstChild);

    if (typeof total === 'number') {
      totalNodes.forEach((node) => { node.textContent = String(total); });
    }
  };

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (submit && submit.disabled) return;
    const body = bodyField ? bodyField.value.trim() : '';
    const name = nameField ? nameField.value.trim() : '';
    if (body.length < 2) {
      say('Write a line or two first.', true);
      if (bodyField) bodyField.focus();
      return;
    }
    if (nameField && (name.length < 2 || name.length > 40)) {
      say('Please use a name between 2 and 40 characters.', true);
      nameField.focus();
      return;
    }
    const original = submitLabel ? submitLabel.textContent : '';
    if (submit) submit.disabled = true;
    if (submitLabel) submitLabel.textContent = 'Posting…';
    say('');
    try {
      const response = await fetch(endpoint, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRF-Token': csrfToken,
          Accept: 'application/json',
        },
        body: JSON.stringify({ authorName: name, body }),
      });
      const result = await response.json().catch(function () { return {}; });
      if (!response.ok) throw new Error(result.error || 'That comment did not go through.');
      render(result.comment || { author_name: name, body }, result.total);
      if (bodyField) bodyField.value = '';
      say('Posted.');
    } catch (error) {
      say(error.message || 'That comment did not go through. Please try again.', true);
    } finally {
      if (submit) submit.disabled = false;
      if (submitLabel) submitLabel.textContent = original;
    }
  });
})();
