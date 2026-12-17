/* Inline glossary marks.
 *
 * On a story or folktale page, the first whole-word mention of each archive
 * term gets a quiet copper tint. Clicking or tapping it opens one small card
 * with the definition and a link to the term's place in /glossary.
 *
 * The list of terms comes from /api/glossary, so the glossary stays the single
 * source of truth. Pages without [data-glossary-prose] do nothing.
 */
(function () {
  'use strict';

  var roots = document.querySelectorAll('[data-glossary-prose]');
  if (!roots.length) return;

  var SKIP = [
    'a', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'button', 'figcaption',
    'script', 'style', '.gloss-mark', '.gloss-pop', '.story-photo-gallery',
    '.original-pdf-note', '.archive-text-note'
  ].join(', ');

  var matcher = null;
  var used = Object.create(null);
  var active = null;
  var card = null;

  function normalise(value) {
    return (value || '').trim().toLowerCase();
  }

  function escapeTerm(term) {
    return term.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  }

  function buildMatcher(entries) {
    var byKey = Object.create(null);
    var terms = [];
    entries.forEach(function (entry) {
      var key = normalise(entry.term);
      if (!key || byKey[key]) return;
      byKey[key] = entry;
      terms.push(entry.term);
    });
    if (!terms.length) return null;
    // Longest first so "Hari Parbat" wins over "parbat" on the same words.
    terms.sort(function (a, b) { return b.length - a.length; });
    var pattern = terms.map(escapeTerm).join('|');
    try {
      return {
        regex: new RegExp('(?<![\\p{L}\\p{N}])(' + pattern + ')(?![\\p{L}\\p{N}])', 'giu'),
        byKey: byKey
      };
    } catch (error) {
      return {
        regex: new RegExp('\\b(' + pattern + ')\\b', 'gi'),
        byKey: byKey
      };
    }
  }

  function makeMark(entry, word) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'gloss-mark';
    button.textContent = word;
    button.setAttribute('aria-expanded', 'false');
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('data-term', entry.term);
    button.title = entry.term + ' — open the glossary definition';
    return button;
  }

  function markNode(node) {
    var text = node.nodeValue;
    if (!text) return;
    matcher.regex.lastIndex = 0;
    var last = 0;
    var fragment = null;
    var match;
    while ((match = matcher.regex.exec(text)) !== null) {
      var key = normalise(match[1]);
      var entry = matcher.byKey[key];
      // One mark per word per page keeps the prose calm.
      if (!entry || used[key]) continue;
      used[key] = true;
      if (!fragment) fragment = document.createDocumentFragment();
      if (match.index > last) {
        fragment.appendChild(document.createTextNode(text.slice(last, match.index)));
      }
      fragment.appendChild(makeMark(entry, match[0]));
      last = match.index + match[0].length;
    }
    if (!fragment) return;
    if (last < text.length) {
      fragment.appendChild(document.createTextNode(text.slice(last)));
    }
    node.parentNode.replaceChild(fragment, node);
  }

  function ensureCard() {
    if (card) return card;
    card = document.createElement('div');
    card.className = 'gloss-pop';
    card.id = 'glossary-popover';
    card.hidden = true;
    card.setAttribute('role', 'dialog');
    card.setAttribute('aria-label', 'Glossary definition');
    document.body.appendChild(card);
    return card;
  }

  function fillCard(entry) {
    var node = ensureCard();
    node.textContent = '';
    var term = document.createElement('p');
    term.className = 'gloss-pop-term';
    term.textContent = entry.term;
    var meaning = document.createElement('p');
    meaning.className = 'gloss-pop-meaning';
    meaning.textContent = entry.meaning;
    var link = document.createElement('a');
    link.className = 'gloss-pop-link';
    link.href = '/glossary#' + entry.anchor;
    link.textContent = 'See in glossary →';
    node.appendChild(term);
    node.appendChild(meaning);
    node.appendChild(link);
  }

  function place(button) {
    var node = ensureCard();
    node.style.left = '0px';
    node.style.top = '0px';
    var rect = button.getBoundingClientRect();
    var width = node.offsetWidth;
    var height = node.offsetHeight;
    var margin = 12;
    var left = rect.left + rect.width / 2 - width / 2;
    left = Math.min(Math.max(margin, left), window.innerWidth - width - margin);
    var top = rect.bottom + 10;
    if (top + height > window.innerHeight - margin) {
      top = rect.top - height - 10;
    }
    if (top < margin) top = margin;
    node.style.left = Math.round(left) + 'px';
    node.style.top = Math.round(top) + 'px';
  }

  function close() {
    if (!active) return;
    active.setAttribute('aria-expanded', 'false');
    active.removeAttribute('aria-controls');
    active = null;
    if (card) card.hidden = true;
  }

  function open(button) {
    var entry = matcher.byKey[normalise(button.getAttribute('data-term'))];
    if (!entry) return;
    close();
    active = button;
    fillCard(entry);
    button.setAttribute('aria-expanded', 'true');
    button.setAttribute('aria-controls', 'glossary-popover');
    card.hidden = false;
    place(button);
  }

  document.addEventListener('click', function (event) {
    var target = event.target;
    if (!target || !target.closest) return;
    var mark = target.closest('.gloss-mark');
    if (mark) {
      event.preventDefault();
      if (mark === active) {
        close();
      } else {
        open(mark);
      }
      return;
    }
    if (!target.closest('.gloss-pop')) close();
  });

  document.addEventListener('keydown', function (event) {
    if (event.key !== 'Escape' || !active) return;
    var previous = active;
    close();
    previous.focus();
  });

  window.addEventListener('scroll', function () {
    if (active) place(active);
  }, { passive: true });
  window.addEventListener('resize', function () {
    if (active) place(active);
  });

  fetch('/api/glossary', { headers: { Accept: 'application/json' } })
    .then(function (response) {
      return response.ok ? response.json() : null;
    })
    .then(function (data) {
      if (!data || !Array.isArray(data.entries)) return;
      matcher = buildMatcher(data.entries);
      if (!matcher) return;
      Array.prototype.forEach.call(roots, function (root) {
        var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, {
          acceptNode: function (node) {
            if (!node.nodeValue || !node.nodeValue.trim()) {
              return NodeFilter.FILTER_REJECT;
            }
            var parent = node.parentElement;
            if (!parent || parent.closest(SKIP)) {
              return NodeFilter.FILTER_REJECT;
            }
            return NodeFilter.FILTER_ACCEPT;
          }
        });
        // Collect first: replacing a text node mid-walk drops the walker.
        var nodes = [];
        while (walker.nextNode()) nodes.push(walker.currentNode);
        nodes.forEach(markNode);
      });
    })
    .catch(function () {
      /* The story reads fine without marks. */
    });
}());
