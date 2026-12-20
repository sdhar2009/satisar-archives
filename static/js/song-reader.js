// Song reading page: the Side by side / Verse only toggle, Copy verses, Print,
// the in-song verse search and the scroll-spy verse index.
// A no-op on every other page.
(function () {
  "use strict";

  var sheet = document.querySelector("[data-song-sheet]");
  if (!sheet) return;

  // ------------------------------------------------------------ reading view
  var viewButtons = Array.prototype.slice.call(document.querySelectorAll("button[data-song-view]"));
  viewButtons.forEach(function (button) {
    button.addEventListener("click", function () {
      var view = button.getAttribute("data-song-view");
      sheet.setAttribute("data-song-view", view);
      viewButtons.forEach(function (other) {
        var active = other.getAttribute("data-song-view") === view;
        other.setAttribute("aria-pressed", active ? "true" : "false");
      });
    });
  });

  // --------------------------------------------------- desktop rail hide/show
  // The rail can be folded away above 1024px. The choice is remembered so
  // the reader can carry it from one song to the next; on a phone the two
  // buttons are hidden and the rail keeps its folded layout.
  var layout = sheet.closest(".song-layout");
  var railHide = document.querySelector("[data-song-rail-hide]");
  var railShow = document.querySelector("[data-song-rail-show]");
  var railKey = "satisar-song-rail-hidden";

  function applyRailHidden(hidden, moveFocus) {
    if (!layout) return;
    layout.classList.toggle("is-rail-hidden", hidden);
    var expanded = hidden ? "false" : "true";
    if (railHide) railHide.setAttribute("aria-expanded", expanded);
    if (railShow) railShow.setAttribute("aria-expanded", expanded);
    if (moveFocus) {
      var target = hidden ? railShow : railHide;
      if (target) target.focus();
    }
  }

  function rememberRailHidden(hidden) {
    try {
      window.localStorage.setItem(railKey, hidden ? "1" : "0");
    } catch (error) {
      // Private mode or blocked storage: the choice still holds on this page.
    }
  }

  if (layout && railHide) {
    railHide.addEventListener("click", function () {
      applyRailHidden(true, true);
      rememberRailHidden(true);
    });
  }
  if (layout && railShow) {
    railShow.addEventListener("click", function () {
      applyRailHidden(false, true);
      rememberRailHidden(false);
    });
  }
  try {
    if (layout && window.localStorage.getItem(railKey) === "1") applyRailHidden(true, false);
  } catch (error) {
    // Storage is unavailable; start with the rail open.
  }

  // -------------------------------------------------------------------- print
  var printButton = document.querySelector("[data-song-print]");
  if (printButton) {
    printButton.addEventListener("click", function () {
      window.print();
    });
  }

  // ------------------------------------------------------------- copy verses
  var copyButton = document.querySelector("[data-song-copy]");
  var defaultLabel = copyButton ? copyButton.textContent : "";
  var resetTimer = null;
  var status = document.querySelector("[data-song-copy-status]");

  function announce(message) {
    if (status) status.textContent = message;
  }

  function showCopied() {
    if (!copyButton) return;
    copyButton.textContent = "Copied";
    copyButton.classList.add("is-copied");
    announce("Verses copied to the clipboard.");
    if (resetTimer) window.clearTimeout(resetTimer);
    resetTimer = window.setTimeout(function () {
      copyButton.textContent = defaultLabel;
      copyButton.classList.remove("is-copied");
    }, 1600);
  }

  function showFailure() {
    announce("Could not copy the verses. Select the words and copy them yourself.");
  }

  function verseText() {
    var stanzas = Array.prototype.slice.call(sheet.querySelectorAll(".song-stanza"));
    return stanzas.map(function (stanza) {
      return Array.prototype.slice.call(stanza.querySelectorAll(".song-verse p"))
        .map(function (line) { return line.textContent.trim(); })
        .join("\n");
    }).join("\n\n");
  }

  function fallbackCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "-1000px";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (error) {
      copied = false;
    }
    document.body.removeChild(area);
    return copied;
  }

  if (copyButton) {
    copyButton.addEventListener("click", function () {
      var text = verseText();
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(showCopied, function () {
          if (fallbackCopy(text)) showCopied();
          else showFailure();
        });
        return;
      }
      if (fallbackCopy(text)) showCopied();
      else showFailure();
    });
  }

  // ------------------------------------------------- mobile jump-to disclosure
  var jump = document.querySelector("[data-song-jump]");
  var desktop = window.matchMedia("(min-width: 1024px)");
  function syncJump() {
    if (jump) jump.open = desktop.matches;
  }
  syncJump();
  if (desktop.addEventListener) desktop.addEventListener("change", syncJump);
  else if (desktop.addListener) desktop.addListener(syncJump);

  // ------------------------------------------ mobile reading tools disclosure
  // On a phone the size, copy/print and jump controls stay folded behind one
  // quiet toolbar button so the verses begin near the top of the screen.
  var mobileToolsToggle = document.querySelector("[data-song-mobile-tools]");
  if (layout && mobileToolsToggle) {
    mobileToolsToggle.addEventListener("click", function () {
      var open = !layout.classList.contains("is-mobile-tools-open");
      layout.classList.toggle("is-mobile-tools-open", open);
      mobileToolsToggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (!open && jump && !desktop.matches) jump.open = false;
    });
  }

  // ------------------------------------------------------------------ stanzas
  var stanzas = Array.prototype.slice.call(sheet.querySelectorAll(".song-stanza"));
  var indexLinks = Array.prototype.slice.call(document.querySelectorAll("[data-song-index-link]"));

  function linkFor(number) {
    return document.querySelector('[data-song-index-link="' + number + '"]');
  }

  // The index entry hides with its stanza, inside its list item.
  function setHidden(element, hidden) {
    if (!element) return;
    if (hidden) element.setAttribute("hidden", "");
    else element.removeAttribute("hidden");
  }

  // --------------------------------------------------------- in-song search
  var searchInput = document.querySelector("[data-song-search]");
  var searchClear = document.querySelector("[data-song-search-clear]");
  var searchReset = document.querySelector("[data-song-search-reset]");
  var searchStatus = document.querySelector("[data-song-search-status]");
  var searchEmpty = document.querySelector("[data-song-search-empty]");

  var activeNumber = 0;

  function setActive(number) {
    activeNumber = number;
    indexLinks.forEach(function (link) {
      var active = Number(link.getAttribute("data-song-index-link")) === number;
      link.classList.toggle("is-active", active);
      if (active) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
  }

  function applySearch() {
    var query = searchInput ? searchInput.value.trim().toLowerCase() : "";
    var shown = 0;
    if (searchClear) setHidden(searchClear, !query);
    stanzas.forEach(function (stanza) {
      var number = Number(stanza.getAttribute("data-stanza-index"));
      var match = !query || stanza.textContent.toLowerCase().indexOf(query) !== -1;
      setHidden(stanza, !match);
      var link = linkFor(number);
      setHidden(link ? link.closest("li") : null, !match);
      if (match) shown += 1;
    });
    if (searchEmpty) setHidden(searchEmpty, !query || shown > 0);
    if (searchStatus) {
      searchStatus.textContent = query
        ? shown + " of " + stanzas.length + (shown === 1 ? " stanza" : " stanzas")
        : "";
    }
    if (query) {
      // Keep the highlight on a stanza the reader can still see.
      var activeStanza = document.getElementById("stanza-" + activeNumber);
      if (!activeStanza || activeStanza.hasAttribute("hidden")) {
        var firstMatch = stanzas.filter(function (stanza) { return !stanza.hasAttribute("hidden"); })[0];
        setActive(firstMatch ? Number(firstMatch.getAttribute("data-stanza-index")) : 0);
      }
    }
  }

  function clearSearch() {
    if (!searchInput) return;
    searchInput.value = "";
    applySearch();
    searchInput.focus();
  }

  if (searchInput) {
    searchInput.addEventListener("input", applySearch);
  }
  if (searchClear) searchClear.addEventListener("click", clearSearch);
  if (searchReset) searchReset.addEventListener("click", clearSearch);

  // --------------------------------------------------- index clicks + spy
  indexLinks.forEach(function (link) {
    link.addEventListener("click", function () {
      setActive(Number(link.getAttribute("data-song-index-link")));
    });
  });

  if ("IntersectionObserver" in window && stanzas.length) {
    var intersecting = {};
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var number = entry.target.getAttribute("data-stanza-index");
        if (entry.isIntersecting) intersecting[number] = true;
        else delete intersecting[number];
      });
      var visible = Object.keys(intersecting)
        .map(Number)
        .filter(function (number) {
          var stanza = document.getElementById("stanza-" + number);
          return stanza && !stanza.hasAttribute("hidden");
        })
        .sort(function (a, b) { return a - b; });
      if (visible.length) setActive(visible[0]);
    }, { rootMargin: "-104px 0px -55% 0px", threshold: 0 });
    stanzas.forEach(function (stanza) { observer.observe(stanza); });
  }

  // A rect check on scroll keeps the highlight exact when the browser skips
  // observer frames (background tabs, printing, reduced motion).
  function updateActiveFromRects() {
    var bandTop = 104;
    var bandBottom = window.innerHeight * 0.45;
    var found = null;
    for (var i = 0; i < stanzas.length; i += 1) {
      var stanza = stanzas[i];
      if (stanza.hasAttribute("hidden")) continue;
      var rect = stanza.getBoundingClientRect();
      if (rect.bottom > bandTop && rect.top < bandBottom) { found = stanza; break; }
    }
    if (found) setActive(Number(found.getAttribute("data-stanza-index")));
  }

  var spyTimer = null;
  function queueSpy() {
    if (spyTimer) return;
    spyTimer = window.setTimeout(function () {
      spyTimer = null;
      updateActiveFromRects();
    }, 50);
  }
  window.addEventListener("scroll", queueSpy, { passive: true });
  window.addEventListener("resize", queueSpy);

  if (stanzas.length) setActive(1);
})();
