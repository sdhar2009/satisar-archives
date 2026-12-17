// Inline icon registry.
// ==========================================================================
// Every `<span class="icon-inline" data-icon="heart">` in the templates used to
// render as an empty 1em box: the stylesheet promised "filled by site.js from
// the icon registry", and no registry was ever shipped. Story stat rows, share
// menus and small circular buttons therefore showed a blank gap where an icon
// should be, which is what made several controls look clipped or microscopic.
//
// One 24×24 stroke set, drawn at the size the surrounding text asks for, filled
// here once and re-applied to anything added later (a posted comment, a painted
// reflection).
// ==========================================================================
(function icons() {
  var PATHS = {
    heart: '<path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.6l-1-1a5.5 5.5 0 1 0-7.8 7.8l8.8 8.8 8.8-8.8a5.5 5.5 0 0 0 0-7.8Z"/>',
    comment: '<path d="M21 11.5a8.4 8.4 0 0 1-9 8.4 9.9 9.9 0 0 1-4-.8L3 21l1.9-4.5a8.2 8.2 0 0 1-.9-3.7 8.4 8.4 0 0 1 8.5-8.3 8.4 8.4 0 0 1 8.5 8.3Z"/>',
    eye: '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    share: '<path d="M4 12v7a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-7"/><path d="M16 6l-4-4-4 4"/><path d="M12 2v14"/>',
    send: '<path d="M22 2 11 13"/><path d="M22 2l-7 20-4-9-9-4 20-7Z"/>',
    feather: '<path d="M20.2 3.8a5.5 5.5 0 0 0-7.8 0L4 12.2V20h7.8l8.4-8.4a5.5 5.5 0 0 0 0-7.8Z"/><path d="M16 8 4 20"/><path d="M9 15h6"/>',
    'book-open': '<path d="M2 3h6a4 4 0 0 1 4 4v14a3 3 0 0 0-3-3H2Z"/><path d="M22 3h-6a4 4 0 0 0-4 4v14a3 3 0 0 1 3-3h7Z"/>',
    'arrow-left': '<path d="M19 12H5"/><path d="m12 19-7-7 7-7"/>',
    'arrow-right': '<path d="M5 12h14"/><path d="m12 5 7 7-7 7"/>',
    x: '<path d="M4 4l16 16"/><path d="M20 4 4 20"/>',
    whatsapp: '<path d="M21 11.5a8.4 8.4 0 0 1-12.4 7.4L3.5 20.5l1.7-4.7A8.4 8.4 0 1 1 21 11.5Z"/><path d="M8.8 9.2c0 3 2.4 5.4 5.4 5.4l1.3-1.4-1.9-.9-.9.9a5 5 0 0 1-2.5-2.5l.9-.9-.9-1.9Z"/>',
    'map-pin': '<path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0Z"/><circle cx="12" cy="10" r="3"/>',
    mail: '<rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 6-10 7L2 6"/>',
    link: '<path d="M10 13a5 5 0 0 0 7 0l3-3a5 5 0 0 0-7-7l-1 1"/><path d="M14 11a5 5 0 0 0-7 0l-3 3a5 5 0 0 0 7 7l1-1"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    bell: '<path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.7 21a2 2 0 0 1-3.4 0"/>',
    play: '<path d="m8 5 12 7-12 7Z"/>',
    pause: '<path d="M9 5v14"/><path d="M15 5v14"/>',
    stop: '<rect x="6" y="6" width="12" height="12" rx="1.5"/>',
    bookmark: '<path d="M19 21l-7-5-7 5V4a1 1 0 0 1 1-1h12a1 1 0 0 1 1 1Z"/>',
    globe: '<circle cx="12" cy="12" r="10"/><path d="M2 12h20"/><path d="M12 2a15 15 0 0 1 0 20"/><path d="M12 2a15 15 0 0 0 0 20"/>',
    linkedin: '<rect x="3" y="3" width="18" height="18" rx="3"/><path d="M7.5 10.5v6"/><path d="M7.5 7.6v.01"/><path d="M11.5 16.5v-3.6a2 2 0 0 1 4 0v3.6"/>',
    instagram: '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17 7v.01"/>',
    medium: '<ellipse cx="6" cy="12" rx="3" ry="5"/><ellipse cx="13.4" cy="12" rx="1.9" ry="5"/><ellipse cx="19.2" cy="12" rx="0.9" ry="5"/>'
  };

  var fill = function (root) {
    var nodes = (root || document).querySelectorAll('[data-icon]');
    Array.prototype.forEach.call(nodes, function (node) {
      if (node.firstElementChild) return; // already drawn
      var body = PATHS[node.getAttribute('data-icon')];
      if (!body) return;
      var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('fill', 'none');
      svg.setAttribute('stroke', 'currentColor');
      svg.setAttribute('stroke-width', '1.85');
      svg.setAttribute('stroke-linecap', 'round');
      svg.setAttribute('stroke-linejoin', 'round');
      svg.setAttribute('aria-hidden', 'true');
      svg.setAttribute('focusable', 'false');
      svg.innerHTML = body;
      node.appendChild(svg);
    });
  };

  fill(document);

  if ('MutationObserver' in window) {
    var pending = false;
    new MutationObserver(function () {
      if (pending) return;
      pending = true;
      window.requestAnimationFrame(function () {
        pending = false;
        fill(document);
      });
    }).observe(document.body, { childList: true, subtree: true });
  }
})();
