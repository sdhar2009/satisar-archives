// -------------------------------------------------------------
// SMOOTH CALENDAR ENGINE (In-Place Updates, No Jumping / Scrolling)
// -------------------------------------------------------------
document.addEventListener("DOMContentLoaded", function () {
  var root = document.querySelector("[data-calendar-root]");
  if (!root) return;
  var activeDaysByKey = Object.create(null);
  var currentDay = null;

  function createMoonSvgNode(markup) {
    if (!markup) return null;
    try {
      var doc = new DOMParser().parseFromString(markup, "image/svg+xml");
      var svg = doc && doc.documentElement;
      if (!svg || String(svg.nodeName).toLowerCase() !== "svg" || doc.querySelector("parsererror")) return null;
      var allowedTags = { svg: true, circle: true, path: true };
      var allowedAttrs = { "class": true, "viewbox": true, "aria-hidden": true, "cx": true, "cy": true, "r": true, "d": true };
      var nodes = [svg].concat(Array.prototype.slice.call(svg.querySelectorAll("*")));
      for (var i = 0; i < nodes.length; i += 1) {
        var tag = String(nodes[i].nodeName).toLowerCase();
        if (!allowedTags[tag]) return null;
        var attrs = Array.prototype.slice.call(nodes[i].attributes || []);
        for (var j = 0; j < attrs.length; j += 1) {
          if (!allowedAttrs[attrs[j].name.toLowerCase()]) return null;
        }
      }
      return document.importNode(svg, true);
    } catch (error) {
      return null;
    }
  }

  function createBadgeDot(className, title) {
    var dot = document.createElement("span");
    dot.className = className;
    if (title) dot.setAttribute("title", title);
    return dot;
  }

  function buildDayCell(d, data, targetSelected) {
    var isSel = d.key === targetSelected;
    var p = (d.paksha || "").toLowerCase();
    var l = (d.lunarDay || "").toLowerCase();
    var paksha = d.paksha || "";
    var lunarDay = d.lunarDay || "";
    var observance = d.observance || "";
    var hasIllum = d.illumination !== null && d.illumination !== undefined && d.illumination !== "";
    var cls = "day-cell";
    if (d.isToday) cls += " is-today";
    if (isSel) cls += " is-selected";
    if (p.indexOf("shukla") !== -1) cls += " is-shukla";
    else if (p.indexOf("krishna") !== -1) cls += " is-krishna";
    if (l.indexOf("purnima") !== -1 || l.indexOf("punim") !== -1) cls += " is-purnima";
    else if (l.indexOf("amavasya") !== -1 || l.indexOf("mavas") !== -1) cls += " is-amavasya";
    if (d.panchak) cls += " is-panchak";
    if (d.isAdhik) cls += " has-adhik";
    if (observance) cls += " has-observance";

    var cell = document.createElement("a");
    cell.className = cls;
    cell.setAttribute("href", "/calendar?year=" + data.year + "&month=" + data.month + "&date=" + d.key);
    cell.setAttribute("data-day-key", d.key);
    cell.setAttribute("aria-pressed", isSel ? "true" : "false");
    var ariaLabel = (data.monthName || "") + " " + d.day + ", " + paksha + " paksha, " + lunarDay;
    if (hasIllum) ariaLabel += " (" + d.illumination + "% illuminated)";
    if (observance) ariaLabel += ", " + observance;
    if (d.isAdhik) ariaLabel += ", Adhik month";
    cell.setAttribute("aria-label", ariaLabel);

    var head = document.createElement("span");
    head.className = "day-cell-head";
    var num = document.createElement("span");
    num.className = "day-number";
    num.textContent = String(d.day);
    head.appendChild(num);

    var moon = document.createElement("span");
    moon.className = "day-moon-glyph";
    var moonTitle = paksha + " " + lunarDay;
    if (hasIllum) moonTitle += " · " + d.illumination + "% illuminated";
    moon.setAttribute("title", moonTitle);
    var moonNode = createMoonSvgNode(d.moonSvg || "");
    if (moonNode) moon.appendChild(moonNode);
    head.appendChild(moon);

    if (d.isToday) {
      var todayMark = document.createElement("span");
      todayMark.className = "day-today-mark";
      todayMark.setAttribute("title", "Today");
      head.appendChild(todayMark);
    }
    cell.appendChild(head);

    var tithi = document.createElement("span");
    tithi.className = "day-tithi";
    var pakshaLabel = document.createElement("span");
    pakshaLabel.className = "day-paksha";
    pakshaLabel.textContent = paksha + " · ";
    tithi.appendChild(pakshaLabel);
    tithi.appendChild(document.createTextNode(lunarDay + (d.isAdhik ? " (Adhik)" : "")));
    cell.appendChild(tithi);

    var badges = document.createElement("span");
    badges.className = "day-badges";
    badges.setAttribute("aria-hidden", "true");
    if (d.isAdhik) badges.appendChild(createBadgeDot("badge-dot is-adhik", "Adhik month"));
    if (l.indexOf("purnima") !== -1 || l.indexOf("punim") !== -1) badges.appendChild(createBadgeDot("badge-dot is-purnima", "Purnima"));
    else if (l.indexOf("amavasya") !== -1 || l.indexOf("mavas") !== -1) badges.appendChild(createBadgeDot("badge-dot is-amavasya", "Amavasya"));
    if (d.panchak) badges.appendChild(createBadgeDot("badge-dot is-panchak", "Panchak"));
    if (observance) badges.appendChild(createBadgeDot("badge-dot is-observance", observance));
    cell.appendChild(badges);

    if (observance) {
      var event = document.createElement("span");
      event.className = "day-event";
      event.textContent = observance;
      cell.appendChild(event);
    }
    return cell;
  }

  function loadMonthData(year, month, selectedDateKey) {
    var url = "/api/calendar/month/" + month + "?year=" + year;
    fetch(url)
      .then(function (res) { return res.json(); })
      .then(function (data) {
        if (!data.ok) return;

        // 1. Update root dataset
        root.setAttribute("data-year", data.year);
        root.setAttribute("data-month", data.month);

        // 2. Update Year dropdown & labels
        var yrDropdown = document.getElementById("calendarYearSelect");
        if (yrDropdown) yrDropdown.value = data.year;
        
        var yrSteppers = document.querySelectorAll("[data-year-nav]");
        yrSteppers.forEach(function (btn) {
          if (btn.textContent.indexOf("‹") !== -1) {
            btn.setAttribute("data-target-year", data.year - 1);
            btn.href = "/calendar?year=" + (data.year - 1) + "&month=" + data.month;
          } else {
            btn.setAttribute("data-target-year", data.year + 1);
            btn.href = "/calendar?year=" + (data.year + 1) + "&month=" + data.month;
          }
        });

        var actYr = document.querySelector("[data-active-year]");
        if (actYr) actYr.textContent = data.year;
        var pnlYr = document.querySelector("[data-panel-year]");
        if (pnlYr) pnlYr.textContent = data.year;
        var mName = document.querySelector("[data-month-name]");
        if (mName) mName.textContent = data.monthName;

        // 3. Update Prev / Next buttons
        var prevBtn = document.querySelector('[data-month-nav][data-direction="prev"]');
        var nextBtn = document.querySelector('[data-month-nav][data-direction="next"]');
        if (prevBtn) {
          prevBtn.setAttribute("data-year", data.prevYear);
          prevBtn.setAttribute("data-month", data.prevMonth);
          prevBtn.href = "/calendar?year=" + data.prevYear + "&month=" + data.prevMonth;
          if (!data.canGoPrevious) prevBtn.setAttribute("aria-disabled", "true");
          else prevBtn.removeAttribute("aria-disabled");
        }
        if (nextBtn) {
          nextBtn.setAttribute("data-year", data.nextYear);
          nextBtn.setAttribute("data-month", data.nextMonth);
          nextBtn.href = "/calendar?year=" + data.nextYear + "&month=" + data.nextMonth;
          if (!data.canGoNext) nextBtn.setAttribute("aria-disabled", "true");
          else nextBtn.removeAttribute("aria-disabled");
        }

        // 4. Update Facts
        var facts = document.querySelector("[data-month-facts]");
        var obsCount = data.days.filter(function (d) { return d.observance; }).length;
        if (facts) {
          facts.textContent = data.days.length + " days · " + obsCount + " observance" + (obsCount !== 1 ? "s" : "") + " noted";
        }

        // 5. Rebuild Grid with safe DOM nodes (no innerHTML)
        var grid = document.querySelector("[data-calendar-grid]");
        if (grid) {
          activeDaysByKey = Object.create(null);
          var firstWeekday = new Date(data.year, data.month - 1, 1).getDay();
          var fragment = document.createDocumentFragment();
          for (var i = 0; i < firstWeekday; i++) {
            var empty = document.createElement("div");
            empty.className = "calendar-empty";
            empty.setAttribute("aria-hidden", "true");
            fragment.appendChild(empty);
          }
          var targetSelected = selectedDateKey || (data.year + "-" + String(data.month).padStart(2, "0") + "-01");
          data.days.forEach(function (d) {
            activeDaysByKey[d.key] = d;
            fragment.appendChild(buildDayCell(d, data, targetSelected));
          });
          grid.textContent = "";
          grid.appendChild(fragment);

          // Select matching day details
          var selDayObj = data.days.find(function(d){ return d.key === targetSelected; }) || data.days[0];
          if (selDayObj) updateDetailSidebar(selDayObj, data.year, data.month);
        }

        // Push URL without page reload
        var newUrl = "/calendar?year=" + data.year + "&month=" + data.month + (selectedDateKey ? "&date=" + selectedDateKey : "");
        window.history.pushState({ year: data.year, month: data.month }, "", newUrl);
      })
      .catch(function (err) { console.error("Error loading calendar data:", err); });
  }

  // Observances that clearly match a published song or story get a quiet
  // "In the archive" row. The list is keyword-based so the calendar data,
  // dates and descriptions stay untouched.
  var OBSERVANCE_LINKS = [
    { match: ["herath", "shivratri"], links: [
      { href: "/songs/shiv-chamar-stotram", label: "Shiv Chamar Stotram", kind: "Song" },
      { href: "/folktales/amarnath-cave", label: "Amarnath: the secret in the cave", kind: "Folktale" }
    ]},
    { match: ["navreh"], links: [
      { href: "/songs/maej-sharikay-kar-daya", label: "Maej Sharikay Kar Daya", kind: "Song" },
      { href: "/folktales/sharika-hari-parbat", label: "Sharika and the stone at Hari Parbat", kind: "Folktale" }
    ]},
    { match: ["amarnath", "shravan purnima"], links: [
      { href: "/folktales/amarnath-cave", label: "Amarnath: the secret in the cave", kind: "Folktale" }
    ]},
    // The hymn names both shrines: Ragnya at Tulamulla and Jwala at Khrew.
    // The two rules point at one song, and the row keeps a single copy.
    { match: ["kheer bhawani", "jyeshtha", "zyeshtha", "tulamulla", "tulmulla", "ragnya"], links: [
      { href: "/songs/tulamulli-nagas-lagay-paer-paeri", label: "Tulamulli Nagas Lagay Paer Paeri", kind: "Song" }
    ]},
    { match: ["jwala", "khrew", "haar chodish"], links: [
      { href: "/songs/tulamulli-nagas-lagay-paer-paeri", label: "Tulamulli Nagas Lagay Paer Paeri", kind: "Song" }
    ]},
    { match: ["ganga ashtami", "haramukh", "gangabal"], links: [
      { href: "/songs/harmukh-bartal", label: "Harmukh Bartal", kind: "Song" },
      { href: "/places/gangabal", label: "Gangabal Lakes", kind: "Place" }
    ]},
    // Nine nights, one songbook: the Devi hymns carry the whole run.
    { match: ["navratri", "navaratri", "mahanavami"], links: [
      { href: "/songs/gauri-amba-gauri-dashakam", label: "Gauri Amba (Gauri Dashakam)", kind: "Song" },
      { href: "/songs/be-maejey-kyeh-ti-zaanay-ne-pooz-chaeni", label: "Be Maejey Kyeh Ti Zaanay Ne Pooz Chaeni", kind: "Song" }
    ]},
    { match: ["ganesh"], links: [
      { href: "/songs/aasay-sharan-kartam-daya", label: "Aasay Sharan Kartam Daya", kind: "Song" }
    ]}
  ];

  function updateObservanceLinks(observance) {
    var host = document.querySelector("[data-observance-links]");
    if (!host) return;
    host.textContent = "";
    var text = (observance || "").toLowerCase();
    var found = [];
    if (text) {
      OBSERVANCE_LINKS.forEach(function (rule) {
        if (!rule.match.some(function (word) { return text.indexOf(word) !== -1; })) return;
        rule.links.forEach(function (link) {
          if (!found.some(function (item) { return item.href === link.href; })) found.push(link);
        });
      });
    }
    if (!found.length) { host.hidden = true; return; }
    var label = document.createElement("span");
    label.className = "obs-links-label";
    label.textContent = "In the archive";
    host.appendChild(label);
    found.forEach(function (link) {
      var anchor = document.createElement("a");
      anchor.className = "obs-link";
      anchor.href = link.href;
      var kind = document.createElement("span");
      kind.className = "obs-link-kind";
      kind.textContent = link.kind;
      anchor.appendChild(kind);
      anchor.appendChild(document.createTextNode(link.label));
      host.appendChild(anchor);
    });
    host.hidden = false;
  }

  // The first day is drawn by the server, so paint its links without waiting
  // for a click on the grid.
  updateObservanceLinks((document.querySelector("[data-observance-text]") || {}).textContent);

  function updateDetailSidebar(dayObj, year, month) {
    var dt = new Date(year, month - 1, dayObj.day);
    var heading = dt.toLocaleDateString("en-US", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
    
    var hElem = document.querySelector("[data-detail-heading]");
    if (hElem) hElem.textContent = heading;
    
    var tithiVal = (dayObj.paksha || "") + " " + (dayObj.lunarDay || "");
    var tElem = document.querySelector("[data-metric-tithi]");
    if (tElem) tElem.textContent = tithiVal || "—";
    var lElem = document.querySelector("[data-metric-lunar]");
    if (lElem) lElem.textContent = dayObj.lunarDay || "—";
    var pElem = document.querySelector("[data-metric-paksha]");
    if (pElem) pElem.textContent = dayObj.paksha || "—";
    var monthElem = document.querySelector("[data-metric-month]");
    if (monthElem) monthElem.textContent = dayObj.lunarMonth || "—";

    var nElem = document.querySelector("[data-metric-nakshatra]");
    if (nElem) nElem.textContent = dayObj.nakshatra || "—";
    var nEnd = document.querySelector("[data-metric-nakshatra-end]");
    if (nEnd) {
      if (dayObj.nakshatraEnd) { nEnd.textContent = "until " + dayObj.nakshatraEnd; nEnd.hidden = false; }
      else { nEnd.hidden = true; }
    }
    var tEnd = document.querySelector("[data-metric-tithi-end]");
    if (tEnd) {
      if (dayObj.tithiEndLabel) { tEnd.textContent = dayObj.tithiEndLabel; tEnd.hidden = false; }
      else { tEnd.hidden = true; }
    }

    // Keep the share button pointed at the day the sidebar shows.
    currentDay = { day: dayObj, year: year, month: month };
    var shareBtn = document.querySelector("[data-share-day]");
    if (shareBtn && dayObj.key) shareBtn.setAttribute("data-share-date", dayObj.key);

    var banner = document.querySelector("[data-observance-banner]");
    var bannerText = document.querySelector("[data-observance-text]");
    if (banner && bannerText) {
      if (dayObj.observance) {
        bannerText.textContent = dayObj.observance;
        banner.style.display = "block";
      } else {
        banner.style.display = "none";
      }
    }
    updateObservanceLinks(dayObj.observance);
  }

  // Intercept Month Prev / Next clicks (Zero Jumping)
  document.addEventListener("click", function (e) {
    var navBtn = e.target.closest("[data-month-nav]");
    if (navBtn) {
      e.preventDefault();
      var y = parseInt(navBtn.getAttribute("data-year"), 10);
      var m = parseInt(navBtn.getAttribute("data-month"), 10);
      loadMonthData(y, m);
      return;
    }

    var yrBtn = e.target.closest("[data-year-nav]");
    if (yrBtn) {
      e.preventDefault();
      var targetY = parseInt(yrBtn.getAttribute("data-target-year"), 10);
      var curM = parseInt(root.getAttribute("data-month") || "1", 10);
      loadMonthData(targetY, curM);
      return;
    }

    var dayCell = e.target.closest(".day-cell");
    if (dayCell) {
      e.preventDefault();
      document.querySelectorAll(".day-cell.is-selected").forEach(function(c){
        c.classList.remove("is-selected");
        c.setAttribute("aria-pressed", "false");
      });
      dayCell.classList.add("is-selected");
      dayCell.setAttribute("aria-pressed", "true");
      var dObj = activeDaysByKey[dayCell.getAttribute("data-day-key")];
      var curY = parseInt(root.getAttribute("data-year"), 10);
      var curM = parseInt(root.getAttribute("data-month"), 10);
      if (!dObj) {
        loadMonthData(curY, curM, dayCell.getAttribute("data-day-key"));
        return;
      }
      updateDetailSidebar(dObj, curY, curM);
      // The address bar always names the day being read, so Copy or Share
      // from the browser gives the same link as the button below.
      window.history.replaceState({}, "", "/calendar?date=" + dObj.key);
    }
  });

  // Intercept Year Dropdown Change (Zero Jumping)
  var yrSelect = document.getElementById("calendarYearSelect");
  if (yrSelect) {
    yrSelect.addEventListener("change", function () {
      var chosenY = parseInt(this.value, 10);
      var curM = parseInt(root.getAttribute("data-month") || "1", 10);
      loadMonthData(chosenY, curM);
    });
  }

  // "Share this day": a WhatsApp- and family-group-ready summary.
  function calendarToast(message) {
    var host = document.querySelector("[data-toast-host]");
    if (!host) return;
    var node = document.createElement("div");
    node.className = "toast";
    node.setAttribute("role", "status");
    node.textContent = message;
    host.appendChild(node);
    window.setTimeout(function () { node.classList.add("is-leaving"); }, 2600);
    window.setTimeout(function () { node.remove(); }, 3200);
  }

  function calendarShareText(key) {
    function read(selector) {
      var el = document.querySelector(selector);
      return el ? el.textContent.replace(/\s+/g, " ").trim() : "";
    }
    var when = new Date(key + "T12:00:00");
    if (isNaN(when.getTime())) return "";
    var dateLine = when.toLocaleDateString("en-GB", {
      weekday: "short", day: "numeric", month: "short", year: "numeric"
    });
    var month = read("[data-metric-month]");
    var paksha = read("[data-metric-paksha]").split("·")[0].trim();
    var tithi = read("[data-metric-tithi]");
    var monthWord = month.replace(/\(.*\)/, "").trim();
    if (monthWord && tithi.indexOf(monthWord) === 0) tithi = tithi.slice(monthWord.length).trim();
    var tithiEnd = read("[data-metric-tithi-end]");
    var lunarLine = [month, [paksha, tithi].filter(Boolean).join(" ")]
      .filter(Boolean).join(" · ");
    if (tithiEnd) lunarLine += " (" + tithiEnd + ")";

    var nakshatra = read("[data-metric-nakshatra]");
    var nakshatraEnd = read("[data-metric-nakshatra-end]");
    var observance = read("[data-observance-text]");
    var lines = ["Satisar Archives · " + dateLine + " (Srinagar)"];
    if (lunarLine) lines.push(lunarLine);
    var detail = [];
    if (nakshatra && nakshatra !== "—") {
      detail.push("Nakshatra: " + nakshatra + (nakshatraEnd ? " (" + nakshatraEnd + ")" : ""));
    }
    if (observance) detail.push("Observance: " + observance);
    if (detail.length) lines.push(detail.join(" · "));
    lines.push(window.location.origin + "/calendar?date=" + key);
    return lines.join("\n");
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-share-day]");
    if (!button) return;
    var key = button.getAttribute("data-share-date");
    if (!key) return;
    var payload = calendarShareText(key);
    if (!payload) return;
    var url = window.location.origin + "/calendar?date=" + key;

    if (navigator.share && window.matchMedia("(max-width: 820px)").matches) {
      navigator.share({ title: "Satisar Archives · " + key, text: payload, url: url })
        .catch(function () {});
      return;
    }

    var label = button.querySelector("[data-share-day-label]");
    var restore = function () {
      if (label) label.textContent = "Share this day";
    };
    var done = function () {
      if (label) label.textContent = "Copied for sharing";
      calendarToast("Day copied — paste it into your family group.");
      window.setTimeout(restore, 2400);
    };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(payload).then(done).catch(function () {
        calendarToast("Could not copy. Select the day, then copy the address.");
      });
    } else {
      calendarToast("Copy the address in your browser to share this day.");
    }
  });

  // Gregorian Date Picker Jump (Finder Tool)
  var jumpBtn = document.getElementById("gregorianJumpBtn");
  var datePicker = document.getElementById("gregorianDatePicker");
  if (jumpBtn && datePicker) {
    jumpBtn.addEventListener("click", function () {
      var val = datePicker.value;
      if (!val) return;
      var parts = val.split("-");
      if (parts.length === 3) {
        var y = parseInt(parts[0], 10);
        var m = parseInt(parts[1], 10);
        loadMonthData(y, m, val);
      }
    });
  }
});


// ==========================================================================
// THEME TOGGLE
// ==========================================================================
function setupThemeToggle() {
  const buttons = Array.prototype.slice.call(document.querySelectorAll('[data-theme-toggle]'));
  if (!buttons.length) return;

  function applyTheme(theme) {
    const isLight = theme === 'light';
    const root = document.documentElement;
    root.setAttribute('data-theme', theme);
    root.classList.toggle('light-theme', isLight);
    root.classList.toggle('dark-theme', !isLight);
    if (document.body) {
      document.body.setAttribute('data-theme', theme);
      document.body.classList.toggle('light-theme', isLight);
      document.body.classList.toggle('dark-theme', !isLight);
    }
    buttons.forEach(function (button) {
      button.setAttribute('aria-label', isLight ? 'Switch to dark mode' : 'Switch to light mode');
      button.setAttribute('aria-pressed', String(!isLight));
      const label = button.querySelector('[data-theme-label]');
      const icon = button.querySelector('[data-theme-icon]');
      if (label) label.textContent = isLight ? 'Light' : 'Dark';
      if (icon) icon.textContent = isLight ? '☀' : '☾';
    });
  }

  applyTheme(document.documentElement.getAttribute('data-theme') || 'light');
  buttons.forEach(function (button) { button.addEventListener('click', function () {
    const next = document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    applyTheme(next);
    try {
      localStorage.setItem('satisar-theme', next);
      localStorage.setItem('theme', next);
      localStorage.setItem('satisar_theme', next);
    } catch (error) {}
  }); });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', setupThemeToggle);
} else {
  setupThemeToggle();
}

// =======================================================================
// MEMORY PROMPT: a new question fans the hearth ember and arrives gently.
// =======================================================================
function setupMemoryPrompt() {
  const card = document.querySelector('[data-memory-prompt]');
  if (!card) return;

  const question = card.querySelector('[data-prompt-question]');
  const nextButton = card.querySelector('[data-prompt-next]');
  const hearthStage = document.querySelector('.hearth-storyteller-stage');
  if (!question || !nextButton) return;

  let prompts = [];
  try {
    prompts = JSON.parse(card.getAttribute('data-prompts') || '[]');
  } catch (error) {
    return;
  }
  if (!Array.isArray(prompts) || prompts.length < 2) return;

  let currentIndex = prompts.indexOf(question.textContent.trim());
  if (currentIndex < 0) currentIndex = 0;
  let emberTimeout;

  nextButton.addEventListener('click', () => {
    currentIndex = (currentIndex + 1) % prompts.length;
    question.classList.remove('prompt-arrive');
    question.textContent = prompts[currentIndex];
    void question.offsetWidth;
    question.classList.add('prompt-arrive');

    if (!hearthStage) return;
    hearthStage.classList.remove('hearth-fanned');
    void hearthStage.offsetWidth;
    hearthStage.classList.add('hearth-fanned');
    window.clearTimeout(emberTimeout);
    emberTimeout = window.setTimeout(() => hearthStage.classList.remove('hearth-fanned'), 700);
  });
}

// ==========================================================================
// CALENDAR "TODAY" IN-PLACE NAVIGATION (No Full Page Reload)
// ==========================================================================
function setupTodayButton() {
  const todayBtn = document.querySelector('[data-calendar-today]')
                || document.getElementById('todayBtn')
                || Array.from(document.querySelectorAll('a, button')).find(el => el.textContent.trim().toLowerCase() === 'today');

  if (!todayBtn) return;

  todayBtn.addEventListener('click', (e) => {
    e.preventDefault();
    const now = new Date();
    const currentYear = now.getFullYear();
    const currentMonth = now.getMonth() + 1;
    const todayStr = now.toISOString().split('T')[0];

    // If year dropdown exists, sync it
    const yearSelect = document.getElementById('calendarYearSelect');
    if (yearSelect) yearSelect.value = currentYear;

    // Trigger in-place fetch if loadMonth is available
    if (typeof loadMonth === 'function') {
      loadMonth(currentYear, currentMonth, todayStr);
    } else {
      window.location.href = `/calendar?year=${currentYear}&month=${currentMonth}&date=${todayStr}`;
    }
  });
}

// Ensure both initialize on DOM load
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    setupTodayButton();
    setupMemoryPrompt();
  });
} else {
  setupTodayButton();
  setupMemoryPrompt();
}


// ==========================================================================
// REMINDER BELL DROPDOWN HANDLER
// ==========================================================================
function setupReminderDropdown() {
  const bellWrap = document.querySelector('[data-bell-wrap]');
  const bellBtn = document.querySelector('[data-bell-button]');
  const bellMenu = document.querySelector('[data-bell-menu]');

  if (!bellBtn || !bellMenu) return;

  bellBtn.addEventListener('click', (e) => {
    e.stopPropagation();
    const isHidden = bellMenu.hasAttribute('hidden');
    if (isHidden) {
      document.querySelectorAll('[data-more-menu], [data-profile-menu]').forEach((menu) => {
        menu.hidden = true;
      });
      document.querySelectorAll('[data-more-toggle], [data-profile-toggle]').forEach((button) => {
        button.setAttribute('aria-expanded', 'false');
      });
      bellMenu.removeAttribute('hidden');
      bellBtn.setAttribute('aria-expanded', 'true');
    } else {
      bellMenu.setAttribute('hidden', '');
      bellBtn.setAttribute('aria-expanded', 'false');
    }
  });

  // Bahar click karne par close ho jaye
  document.addEventListener('click', (e) => {
    if (bellWrap && !bellWrap.contains(e.target)) {
      bellMenu.setAttribute('hidden', '');
      bellBtn.setAttribute('aria-expanded', 'false');
    }
  });
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', setupReminderDropdown);
} else {
  setupReminderDropdown();
}


// Back Navigation Handler
document.addEventListener('click', (e) => {
  const backBtn = e.target.closest('[data-back-button]');
  if (backBtn) {
    e.preventDefault();
    if (window.history.length > 1) {
      window.history.back();
    } else {
      window.location.href = '/';
    }
  }
});


/* === SATISAR UNIVERSAL THEME PERSISTENCE & DRAFT GUARD === */
(function() {
  // Keep the selected palette in sync across pages and existing tabs.
  function applySavedTheme(theme) {
    if (theme !== 'light' && theme !== 'dark') return;
    var isLight = theme === 'light';
    document.documentElement.setAttribute('data-theme', theme);
    document.documentElement.classList.toggle('light-theme', isLight);
    document.documentElement.classList.toggle('dark-theme', !isLight);
    if (document.body) {
      document.body.setAttribute('data-theme', theme);
      document.body.classList.toggle('light-theme', isLight);
      document.body.classList.toggle('dark-theme', !isLight);
    }
  }
  try {
    var initialTheme = localStorage.getItem('satisar-theme') || localStorage.getItem('theme') || localStorage.getItem('satisar_theme');
    if (initialTheme) applySavedTheme(initialTheme);
    window.addEventListener('storage', function(event) {
      if (event.key === 'satisar-theme' || event.key === 'theme' || event.key === 'satisar_theme') {
        applySavedTheme(event.newValue);
      }
    });
  } catch (error) {}

  // Saved stories: remove a card without a reload when scripts are running.
  // The form itself still posts to /profile/saved/remove as the fallback.
  document.querySelectorAll('[data-saved-remove]').forEach(function(form) {
    form.addEventListener('submit', async function(event) {
      event.preventDefault();
      const button = form.querySelector('button[type="submit"]');
      if (button) button.disabled = true;
      try {
        const response = await fetch(form.action, {
          method: 'POST',
          credentials: 'same-origin',
          body: new FormData(form),
          headers: { Accept: 'application/json', 'X-Requested-With': 'fetch' },
        });
        if (!response.ok) throw new Error('remove failed');
        const card = form.closest('.saved-story-item');
        if (card) card.remove();
        const grid = document.querySelector('.saved-stories-grid');
        if (grid && !grid.querySelector('.saved-story-item')) {
          const panel = document.getElementById('saved-stories');
          const empty = document.createElement('p');
          empty.className = 'saved-stories-empty';
          empty.innerHTML = 'No saved stories yet. Open any story and press <strong>Save</strong> to keep it here.';
          grid.replaceWith(empty);
          const count = panel && panel.querySelector('.saved-stories-count');
          if (count) count.textContent = '0';
        }
        const count = document.querySelector('#saved-stories .saved-stories-count');
        if (count) count.textContent = String(document.querySelectorAll('.saved-story-item').length);
      } catch (error) {
        if (button) button.disabled = false;
        form.submit();
      }
    });
  });

  // B. Universal Form Draft Auto-Save & Profile Gate Recovery
  var DRAFT_PREFIX = 'satisar_draft_v1_';
  window.satisarClearDraft = function(form) {
    try {
      var forms = document.querySelectorAll('form');
      var idx = Array.prototype.indexOf.call(forms, form);
      if (idx >= 0) localStorage.removeItem(DRAFT_PREFIX + window.location.pathname + '_' + idx);
    } catch (e) {}
    if (form) form.querySelectorAll('.satisar-draft-banner').forEach(function(node) { node.remove(); });
  };

  // A successful community post redirects with ?posted=1. Clear its draft
  // before the restore loop below can put the already-published text back.
  try {
    if (new URLSearchParams(window.location.search).has('posted')) {
      Object.keys(localStorage)
        .filter(function(key) { return key.indexOf(DRAFT_PREFIX) === 0; })
        .forEach(function(key) { localStorage.removeItem(key); });
    }
  } catch (e) {}

  var forms = document.querySelectorAll('form');

  forms.forEach(function(form, idx) {
    // Skip pure search or login/logout forms
    var action = (form.getAttribute('action') || window.location.pathname) + '_' + idx;
    if (/login|signin|logout|search/i.test(action)) return;
    // A hidden reply box should not hold text back into view later.
    if (form.hasAttribute('hidden')) return;
    // Forms with their own draft handler own the restore, save and clear steps.
    if (form.hasAttribute('data-draft-managed')) return;

    var storageKey = DRAFT_PREFIX + window.location.pathname + '_' + idx;

    // 1. Restore any saved progress automatically
    try {
      var raw = localStorage.getItem(storageKey);
      if (raw) {
        var savedData = JSON.parse(raw);
        var restoredCount = 0;
        var differs = false;
        Object.keys(savedData).forEach(function(name) {
          var field = form.elements[name];
          if (!field || field.type === 'hidden' || field.type === 'password' || field.type === 'file') return;
          var saved = savedData[name];
          if (field.type === 'checkbox' || field.type === 'radio') {
            // A switch that matches the saved row is not a restored draft.
            if (Boolean(field.checked) === Boolean(saved)) return;
            field.checked = Boolean(saved);
            restoredCount++;
            differs = true;
          } else {
            if (typeof saved !== 'string') return;
            // The server already rendered this value: nothing was lost.
            if (field.value === saved) return;
            differs = true;
            if (!field.value || field.value.trim() === '') {
              field.value = saved;
              restoredCount++;
            }
          }
        });
        // Nothing differed, so the draft is stale: drop it quietly instead of
        // telling the reader a draft was restored when the page already says it.
        if (!differs) localStorage.removeItem(storageKey);
        if (restoredCount > 0 && !form.querySelector('.satisar-draft-banner')) {
          var banner = document.createElement('div');
          banner.className = 'satisar-draft-banner';
          banner.innerHTML = '<span><strong style="color:#fdba74;">✓ Draft restored</strong> — Your progress was safely kept while you were away.</span>' +
                             '<button type="button" class="button button-soft" style="min-height:32px;padding:0 12px;font-size:11px;">Clear draft</button>';
          banner.querySelector('button').addEventListener('click', function() {
            localStorage.removeItem(storageKey);
            form.reset();
            banner.remove();
          });
          form.prepend(banner);
        }
      }
    } catch (e) {}

    // 2. Auto-save on every keystroke or date selection
    function saveCurrentDraft() {
      try {
        var payload = {};
        var hasContent = false;
        Array.from(form.elements).forEach(function(el) {
          if (!el.name || el.type === 'password' || el.type === 'hidden' || el.type === 'submit') return;
          if (el.type === 'checkbox' || el.type === 'radio') {
            payload[el.name] = el.checked;
          } else {
            payload[el.name] = el.value;
            if (el.value && el.value.trim().length > 0) hasContent = true;
          }
        });
        if (hasContent) {
          localStorage.setItem(storageKey, JSON.stringify(payload));
          localStorage.setItem('satisar_return_after_profile', window.location.pathname + window.location.search + window.location.hash);
        }
      } catch (e) {}
    }

    form.addEventListener('input', saveCurrentDraft);
    form.addEventListener('change', saveCurrentDraft);

    // 3. Save right before submit in case server redirects to /profile
    form.addEventListener('submit', function() {
      saveCurrentDraft();
    });
  });
})();


// =======================================================================
// TRINITY ENGINE UI — Sacred Geography filter bar ([All] [Shrines] …)
// =======================================================================
function setupTrinityFilters() {
  document.querySelectorAll('[data-trinity-filter-bar]').forEach(function(bar) {
    var grid = document.querySelector('[data-trinity-grid]');
    var cards = grid ? Array.from(grid.querySelectorAll('[data-trinity-category]')) : [];
    if (!cards.length) return;
    var countEl = bar.querySelector('[data-place-count]');
    bar.addEventListener('click', function(e) {
      var chip = e.target.closest('[data-trinity-filter]');
      if (!chip) return;
      var value = chip.getAttribute('data-trinity-filter');
      bar.querySelectorAll('[data-trinity-filter]').forEach(function(c) {
        var active = c === chip;
        c.classList.toggle('is-active', active);
        c.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
      var shown = 0;
      cards.forEach(function(card) {
        var categories = (card.getAttribute('data-trinity-category') || '').split(/\s+/);
        var match = value === 'all' || categories.indexOf(value) !== -1;
        card.hidden = !match;
        if (match) shown += 1;
      });
      var emptyNote = document.querySelector('[data-place-empty]');
      if (emptyNote) emptyNote.hidden = shown > 0;
    });
  });
}

(function initTrinity() {
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', setupTrinityFilters);
  } else {
    setupTrinityFilters();
  }
})();


// =======================================================================
// PROFILE AUTHENTICATION — email codes, username/password, and password setup
// =======================================================================
(function initProfileAuthentication() {
  function csrfFor(form) {
    var field = form && form.querySelector('[name="csrf_token"]');
    return field ? field.value : "";
  }

  function postJson(url, data, csrf) {
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify(data)
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (payload) {
        return { ok: response.ok, payload: payload };
      });
    });
  }

  function status(node, message, isError) {
    if (!node) return;
    node.textContent = message || "";
    node.classList.toggle("is-error", Boolean(isError));
    node.classList.toggle("is-success", Boolean(message) && !isError);
  }

  document.querySelectorAll("[data-auth-tabs]").forEach(function (tabs) {
    tabs.addEventListener("click", function (event) {
      var button = event.target.closest("[data-auth-tab]");
      if (!button) return;
      var selected = button.getAttribute("data-auth-tab");
      tabs.querySelectorAll("[data-auth-tab]").forEach(function (tab) {
        var active = tab === button;
        tab.classList.toggle("is-active", active);
        tab.setAttribute("aria-selected", active ? "true" : "false");
      });
      document.querySelectorAll("[data-auth-panel]").forEach(function (panel) {
        panel.hidden = panel.getAttribute("data-auth-panel") !== selected;
      });
    });
  });

  document.querySelectorAll("[data-register-form]").forEach(function (form) {
    var errorNote = form.querySelector("[data-register-status]");
    var step1 = form.querySelector("[data-register-step-1]");
    var step2 = form.querySelector("[data-register-step-2]");
    var email = form.querySelector("[data-verify-email]");
    var block = form.querySelector("[data-verify-block]");
    var note = block && block.querySelector("[data-verify-status]");
    var codeInput = form.querySelector("[data-verify-code]");
    var emailEcho = form.querySelector("[data-register-email-echo]");
    var nameInput = form.querySelector("[data-register-name]");
    var handleInput = form.querySelector("[data-handle-input]");
    var handlePreview = form.querySelector("[data-handle-preview]");
    var handlePreviewPath = form.querySelector("[data-handle-preview-path]");
    var handleEditor = form.querySelector("[data-handle-editor]");
    var backButton = form.querySelector("[data-register-back]");
    var step2Fields = Array.prototype.slice.call(form.querySelectorAll("[data-register-step-2] input, [data-register-step-2] textarea"));
    var sendButtons = Array.prototype.slice.call(form.querySelectorAll("[data-send-code], [data-resend-code]"));
    var sentEmail = "";
    var countdownTimer = null;
    var countdownUntil = 0;
    var handleManual = Boolean(handleInput && (handleInput.getAttribute("data-handle-manual") === "true" || handleInput.value.trim()));

    function registrationError(message) {
      if (!errorNote) return;
      status(errorNote, message, true);
      errorNote.hidden = !message;
      if (message && window.matchMedia("(max-width: 979px)").matches) {
        window.requestAnimationFrame(function () {
          errorNote.scrollIntoView({ behavior: "smooth", block: "center" });
        });
      }
    }

    function slugifyHandle(raw) {
      var text = (raw || "").trim();
      while (text.charAt(0) === "@") text = text.slice(1).trim();
      var cleaned = text;
      try {
        cleaned = text.replace(new RegExp("[^\\p{L}\\p{N}_]+", "gu"), "_");
      } catch (error) {
        cleaned = text.replace(/[^A-Za-z0-9_]+/g, "_");
      }
      cleaned = cleaned.replace(/^_+|_+$/g, "");
      cleaned = cleaned.slice(0, 24).replace(/^_+|_+$/g, "");
      return cleaned.toLowerCase();
    }

    function syncHandlePreview() {
      var slug = handleInput ? slugifyHandle(handleInput.value) : "";
      var shown = slug || "yourname";
      if (handlePreviewPath) handlePreviewPath.textContent = "/u/" + shown;
      if (handlePreview) handlePreview.setAttribute("aria-label", "Your public link: /u/" + shown + ". Edit username.");
    }

    function syncHandleFromName() {
      if (!nameInput || !handleInput || handleManual) return;
      handleInput.value = slugifyHandle(nameInput.value);
      syncHandlePreview();
    }

    function updateSendButtons() {
      var seconds = countdownUntil ? Math.max(0, Math.ceil((countdownUntil - Date.now()) / 1000)) : 0;
      sendButtons.forEach(function (button) {
        button.disabled = seconds > 0;
        var label = button.querySelector("[data-send-label]");
        if (!label) return;
        if (seconds > 0) label.textContent = "Resend code in " + seconds + "s";
        else if (button.hasAttribute("data-resend-code")) label.textContent = "Resend code";
        else label.textContent = sentEmail ? "Resend code" : "Send Verification Code";
      });
      if (!seconds && countdownUntil) {
        countdownUntil = 0;
        if (countdownTimer) {
          window.clearInterval(countdownTimer);
          countdownTimer = null;
        }
      }
    }

    function startCountdown() {
      countdownUntil = Date.now() + 20000;
      if (countdownTimer) window.clearInterval(countdownTimer);
      updateSendButtons();
      countdownTimer = window.setInterval(updateSendButtons, 1000);
    }

    function resetSent() {
      sentEmail = "";
      countdownUntil = 0;
      if (countdownTimer) {
        window.clearInterval(countdownTimer);
        countdownTimer = null;
      }
      updateSendButtons();
      if (codeInput) codeInput.value = "";
      status(note, "", false);
    }

    function setStep2Disabled(disabled) {
      step2Fields.forEach(function (field) {
        if (field.name === "password" || field.name === "verification_code") field.disabled = disabled;
      });
    }

    function showStep(step, focus) {
      if (step1) step1.hidden = step !== 1;
      if (step2) step2.hidden = step !== 2;
      setStep2Disabled(step !== 2);
      form.setAttribute("data-register-step", String(step));
      if (!focus) return;
      // Focus synchronously: the field is already visible, and this brings the
      // code into view on a phone without waiting for a frame.
      if (step === 2 && codeInput) codeInput.focus();
      else if (step === 1 && email) email.focus();
    }

    function sendCode(button) {
      registrationError("");
      syncHandleFromName();
      if (step1 && !step1.hidden && nameInput && !nameInput.reportValidity()) return;
      if (!email || !email.reportValidity()) return;
      var address = email.value.trim();
      sendButtons.forEach(function (item) { item.disabled = true; });
      var activeLabel = button && button.querySelector("[data-send-label]");
      if (activeLabel) activeLabel.textContent = "Sending code…";
      postJson("/auth/send-code", { email: address, action: "register" }, csrfFor(form))
        .then(function (result) {
          if (!result.ok) throw new Error(result.payload.error || "Could not send a code. Check the email and try again.");
          sentEmail = address;
          startCountdown();
          if (email.value.trim().toLowerCase() !== address.toLowerCase()) return;
          if (emailEcho) emailEcho.textContent = address;
          if (codeInput) codeInput.value = "";
          status(note, "", false);
          showStep(2, true);
        })
        .catch(function (error) {
          countdownUntil = 0;
          updateSendButtons();
          registrationError(error.message || "Could not send the code. Please try again.");
        });
    }

    form.addEventListener("invalid", function (event) {
      registrationError(event.target.validationMessage || "Check the highlighted field.");
    }, true);

    if (nameInput) nameInput.addEventListener("input", function () {
      registrationError("");
      syncHandleFromName();
    });
    if (handleInput) handleInput.addEventListener("input", function () {
      handleManual = true;
      registrationError("");
      syncHandlePreview();
    });
    if (handlePreview && handleEditor) handlePreview.addEventListener("click", function () {
      var open = handleEditor.hidden;
      handleEditor.hidden = !open;
      handlePreview.setAttribute("aria-expanded", open ? "true" : "false");
      if (open && handleInput) {
        handleInput.focus();
        if (handleInput.select) handleInput.select();
      }
    });
    if (email) email.addEventListener("input", function () {
      registrationError("");
      if (sentEmail && email.value.trim().toLowerCase() !== sentEmail.toLowerCase()) resetSent();
    });
    if (backButton) backButton.addEventListener("click", function () {
      registrationError("");
      showStep(1, true);
    });
    sendButtons.forEach(function (button) {
      button.addEventListener("click", function () { sendCode(button); });
    });

    // Enter / mobile "Go" on Step 1 sends the code instead of posting early.
    form.addEventListener("keydown", function (event) {
      if (event.key !== "Enter" || event.shiftKey || event.ctrlKey || event.metaKey || event.altKey) return;
      var target = event.target;
      if (!target || target.tagName === "TEXTAREA" || target.tagName === "BUTTON") return;
      if (step1 && !step1.hidden) {
        event.preventDefault();
        var firstSend = form.querySelector("[data-send-code]");
        if (firstSend) sendCode(firstSend);
      }
    });

    form.addEventListener("submit", function (event) {
      syncHandleFromName();
      if (handleInput && !handleInput.value.trim()) {
        event.preventDefault();
        if (handleEditor) {
          handleEditor.hidden = false;
          if (handlePreview) handlePreview.setAttribute("aria-expanded", "true");
        }
        registrationError("Choose a username with at least two letters or numbers.");
        handleInput.focus();
        return;
      }
      if (!codeInput || !step2 || step2.hidden || !/^\d{6}$/.test(codeInput.value.trim())) {
        event.preventDefault();
        if (step1 && !step1.hidden) {
          var firstSend = form.querySelector("[data-send-code]");
          if (firstSend) sendCode(firstSend);
          return;
        }
        registrationError("Enter the 6-digit verification code sent to your email.");
        if (codeInput) codeInput.focus();
        return;
      }
      var submit = form.querySelector("[data-register-submit]");
      var submitLabel = form.querySelector("[data-register-label]");
      if (submit) submit.disabled = true;
      if (submitLabel) submitLabel.textContent = "Creating profile…";
    });

    form.querySelectorAll("[data-verify-code]").forEach(function (input) {
      input.addEventListener("input", function () {
        registrationError("");
        var code = input.value.trim();
        if (!/^\d{6}$/.test(code)) return;
        postJson("/auth/verify-code", { email: email ? email.value : "", code: code }, csrfFor(form))
          .then(function (result) {
            if (!result.ok) throw new Error(result.payload.error || "The code did not match. Check it and try again.");
            status(note, "Email confirmed. You can create your profile now.", false);
          })
          .catch(function (error) { registrationError(error.message || "Could not verify the code."); });
      });
    });

    syncHandleFromName();
    syncHandlePreview();
    var initialStep = form.getAttribute("data-register-step") === "2" ||
      (errorNote && !errorNote.hidden && errorNote.textContent.trim()) ? 2 : 1;
    if (initialStep === 2) {
      if (errorNote && errorNote.textContent.trim()) registrationError(errorNote.textContent.trim());
      showStep(2, true);
    } else {
      showStep(1, false);
    }
  });

  // Show / Hide toggles for every password field on /profile (44px targets).
  document.querySelectorAll("[data-password-toggle]").forEach(function (button) {
    var field = button.closest(".password-field");
    var input = field && field.querySelector("input[data-password-input]");
    if (!input) return;
    button.addEventListener("click", function () {
      var show = input.type === "password";
      input.type = show ? "text" : "password";
      button.textContent = show ? "Hide" : "Show";
      button.setAttribute("aria-label", show ? "Hide password" : "Show password");
      button.setAttribute("aria-pressed", show ? "true" : "false");
    });
  });

  // Where to go after signing in: the validated same-site `next=` path (the
  // story the reader came from), otherwise the profile page. Mirrors _safe_next()
  // on the server: rooted path, no scheme, no host, no backslash.
  function afterSignIn(fallback) {
    var raw = "";
    try {
      raw = new URLSearchParams(window.location.search).get("next") || "";
    } catch (error) {
      raw = "";
    }
    if (raw.charAt(0) === "/" && raw.charAt(1) !== "/" &&
        raw.indexOf(String.fromCharCode(92)) === -1) {
      return raw;
    }
    return fallback;
  }

  var codeForm = document.querySelector("[data-auth-form]");
  if (codeForm) {
    var emailStep = codeForm.querySelector('[data-auth-step="email"]');
    var codeStep = codeForm.querySelector('[data-auth-step="code"]');
    var identifier = codeForm.querySelector('[name="email"]');
    var codeInput = codeForm.querySelector('[name="code"]');
    var signinStatus = codeForm.querySelector("[data-auth-status]");
    var signinEmail = "";
    codeForm.addEventListener("submit", function (event) {
      event.preventDefault();
      if (!codeStep || codeStep.hidden) {
        postJson("/api/auth/request-code", { identifier: identifier.value }, csrfFor(codeForm))
          .then(function (result) {
            if (!result.ok) throw new Error(result.payload.error || "Could not send a sign-in code.");
            signinEmail = result.payload.email;
            if (emailStep) emailStep.hidden = true;
            if (codeStep) codeStep.hidden = false;
            status(signinStatus, "If the account can receive a code, it has been sent.", false);
          })
          .catch(function (error) { status(signinStatus, error.message, true); });
        return;
      }
      postJson("/api/auth/verify", { email: signinEmail, code: codeInput.value }, csrfFor(codeForm))
        .then(function (result) {
          if (!result.ok) throw new Error(result.payload.error || "That code did not match. Request a fresh code and try again.");
          window.location.assign(afterSignIn(result.payload.redirect || "/profile"));
        })
        .catch(function (error) { status(signinStatus, error.message, true); });
    });
    var back = codeForm.querySelector("[data-auth-back]");
    if (back) back.addEventListener("click", function () {
      if (emailStep) emailStep.hidden = false;
      if (codeStep) codeStep.hidden = true;
      if (codeInput) codeInput.value = "";
      signinEmail = "";
      status(signinStatus, "", false);
    });
  }

  var passwordLogin = document.querySelector("[data-password-login-form]");
  if (passwordLogin) {
    passwordLogin.addEventListener("submit", function (event) {
      event.preventDefault();
      var formData = new FormData(passwordLogin);
      var note = passwordLogin.querySelector("[data-password-login-status]");
      postJson("/api/auth/password-login", {
        handle: formData.get("handle"), password: formData.get("password")
      }, csrfFor(passwordLogin)).then(function (result) {
        if (!result.ok) throw new Error(result.payload.error || "Could not sign in. Check your username and password.");
        window.location.assign(afterSignIn("/profile"));
      }).catch(function (error) { status(note, error.message, true); });
    });
  }

  var passwordSettings = document.querySelector("[data-password-settings-form]");
  if (passwordSettings) {
    passwordSettings.addEventListener("submit", function (event) {
      event.preventDefault();
      var formData = new FormData(passwordSettings);
      var note = passwordSettings.querySelector("[data-password-settings-status]");
      postJson("/api/auth/password/set", {
        current_password: formData.get("current_password") || "",
        new_password: formData.get("new_password") || ""
      }, csrfFor(passwordSettings)).then(function (result) {
        if (!result.ok) throw new Error(result.payload.error || "Could not save the password.");
        status(note, "Password saved. You can now sign in with your handle and password.", false);
        window.setTimeout(function () { window.location.reload(); }, 700);
      }).catch(function (error) { status(note, error.message, true); });
    });
  }
})();


// ==========================================================================
// NOTIFICATIONS — likes, replies and new followers in the bell menu
// ==========================================================================
function setupNotifications() {
  const body = document.querySelector('[data-bell-body]');
  const dot = document.querySelector('[data-bell-dot]');
  const bellBtn = document.querySelector('[data-bell-button]');
  if (!body) return;
  // The bell markup is shared, but only signed-in pages opt in to polling.
  if (!body.closest('[data-bell-signed-in]')) return;

  const meta = document.querySelector('meta[name="csrf-token"]');
  const token = meta ? meta.getAttribute('content') : '';
  const POLL_MS = 45000;
  const MAX_BACKOFF_MS = 300000;
  const RESUME_COOLDOWN_MS = 5000;
  let timer = null;
  let inFlight = false;
  let pendingRefresh = false;
  let delay = POLL_MS;
  let lastVisibleRefresh = 0;

  const paint = (data) => {
    const items = Array.isArray(data && data.items) ? data.items : [];
    const unread = data && Number(data.unread) > 0 ? Number(data.unread) : 0;
    const menu = body.closest('[data-bell-menu]');
    const bodyScroll = body.scrollTop;
    const menuScroll = menu ? menu.scrollTop : 0;
    if (dot) dot.hidden = unread === 0;
    if (bellBtn) {
      bellBtn.setAttribute('aria-label', unread ? 'Notifications, ' + unread + ' unread' : 'Notifications');
    }
    body.textContent = '';
    if (!items.length) {
      const empty = document.createElement('p');
      empty.className = 'bell-empty';
      empty.textContent = 'Nothing yet.';
      body.appendChild(empty);
      body.scrollTop = bodyScroll;
      if (menu) menu.scrollTop = menuScroll;
      return;
    }
    items.forEach((item) => {
      const link = document.createElement('a');
      link.className = 'bell-item' + (item.read ? '' : ' is-unread');
      link.href = item.url;

      const who = document.createElement('span');
      who.className = 'bell-item-title';
      who.textContent = item.actor_name;
      link.appendChild(who);

      const line = document.createElement('span');
      line.className = 'bell-item-line';
      line.textContent = item.line + (item.excerpt ? ' · “' + item.excerpt + '”' : '');
      link.appendChild(line);

      const when = document.createElement('span');
      when.className = 'bell-item-when';
      when.textContent = item.when;
      link.appendChild(when);

      body.appendChild(link);
    });
    body.scrollTop = bodyScroll;
    if (menu) menu.scrollTop = menuScroll;
  };

  const clearTimer = () => {
    if (timer !== null) {
      window.clearTimeout(timer);
      timer = null;
    }
  };

  const schedule = (wait) => {
    clearTimer();
    if (document.hidden) return;
    timer = window.setTimeout(() => {
      timer = null;
      refresh();
    }, wait);
  };

  const refresh = () => {
    if (document.hidden) return;
    if (inFlight) {
      pendingRefresh = true;
      return;
    }
    clearTimer();
    inFlight = true;
    fetch('/api/notifications', {
      headers: { Accept: 'application/json' },
      credentials: 'same-origin',
      cache: 'no-store',
    })
      .then((res) => {
        if (!res.ok) throw new Error('Notification request failed');
        return res.json();
      })
      .then((data) => {
        if (!data || data.ok === false) throw new Error('Notification payload failed');
        paint(data);
        delay = POLL_MS;
      })
      .catch(() => {
        delay = Math.min(delay * 2, MAX_BACKOFF_MS);
      })
      .finally(() => {
        inFlight = false;
        if (pendingRefresh) {
          pendingRefresh = false;
          if (!document.hidden) {
            refresh();
            return;
          }
        }
        schedule(delay);
      });
  };

  const refreshNow = () => {
    if (document.hidden) return;
    if (inFlight) {
      pendingRefresh = true;
      return;
    }
    refresh();
  };

  const markRead = () => {
    if (dot && dot.hidden) return Promise.resolve();
    return fetch('/api/notifications/read', {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRF-Token': token, Accept: 'application/json' },
    }).then((res) => {
      if (!res.ok) return;
      if (dot) dot.hidden = true;
      body.querySelectorAll('.bell-item.is-unread').forEach((el) => el.classList.remove('is-unread'));
    }).catch(() => {});
  };

  document.addEventListener('visibilitychange', () => {
    if (document.hidden) {
      clearTimer();
      return;
    }
    const now = Date.now();
    if (now - lastVisibleRefresh < RESUME_COOLDOWN_MS) {
      delay = POLL_MS;
      if (!inFlight) schedule(POLL_MS);
      return;
    }
    lastVisibleRefresh = now;
    delay = POLL_MS;
    refreshNow();
  });

  document.addEventListener('satisar:contribution-submitted', refreshNow);

  if (bellBtn) {
    bellBtn.addEventListener('click', () => {
      const menu = body.closest('[data-bell-menu]');
      const opening = menu && !menu.hasAttribute('hidden');
      const read = markRead();
      if (opening) read.then(refreshNow);
    });
  }
  refreshNow();
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', setupNotifications);
} else {
  setupNotifications();
}


// --------------------------------------------------------------------------
// SHARE — copy a post's link, or hand it to the phone's own share sheet
// --------------------------------------------------------------------------
document.addEventListener('click', async (event) => {
  const button = event.target.closest('[data-share-post]');
  if (!button) return;
  const url = new URL(button.dataset.shareUrl || '', window.location.origin).href;
  const original = button.textContent;
  const flash = (text) => {
    button.textContent = text;
    setTimeout(() => { button.textContent = original; }, 1800);
  };

  if (navigator.share) {
    try {
      await navigator.share({ title: 'Satisar Archives', url });
      flash('Shared ✓');
    } catch (err) {
      if (!err || err.name !== 'AbortError') flash('Try again');
    }
    return;
  }
  try {
    await navigator.clipboard.writeText(url);
    flash('Link copied ✓');
  } catch (err) {
    window.prompt('Copy this link', url);
  }
});


// --------------------------------------------------------------------------
// FEED — like and reply in place.
// These were plain form posts, so every tap reloaded the page. The draft
// guard then put the already-sent reply back into the box, which is how the
// same comment could be posted three times in a row.
// --------------------------------------------------------------------------
(function () {
  const draftKeyFor = (form) => {
    const forms = document.querySelectorAll('form');
    const idx = Array.prototype.indexOf.call(forms, form);
    return idx < 0 ? null : 'satisar_draft_v1_' + window.location.pathname + '_' + idx;
  };

  const clearDraft = (form) => {
    try {
      const key = draftKeyFor(form);
      if (key) localStorage.removeItem(key);
    } catch (err) {}
    form.querySelectorAll('.satisar-draft-banner').forEach((node) => node.remove());
  };

  const postForm = (form) => fetch(form.action, {
    method: 'POST',
    body: new FormData(form),
    credentials: 'same-origin',
    headers: { Accept: 'application/json', 'X-Requested-With': 'fetch' },
  }).then((res) => res.json()
    .catch(() => ({}))
    .then((data) => {
      if (!res.ok) throw new Error(data.error || 'That did not go through. Please try again.');
      return data;
    }));

  const showReplyError = (form, message) => {
    let note = form.parentNode.querySelector('.feed-reply-error');
    if (!note) {
      note = document.createElement('p');
      note.className = 'form-banner is-error feed-reply-error';
      form.parentNode.insertBefore(note, form);
    }
    note.textContent = message;
    setTimeout(() => { if (note.parentNode) note.remove(); }, 7000);
  };

  const csrfField = () => {
    const field = document.createElement('input');
    field.type = 'hidden';
    field.name = 'csrf_token';
    const existing = document.querySelector('input[name="csrf_token"]');
    field.value = existing ? existing.value : '';
    return field;
  };

  const setCount = (value) => {
    if (typeof value !== 'number') return;
    document.querySelectorAll('[data-comment-count]').forEach((el) => {
      el.textContent = value;
    });
    const title = document.querySelector('.thread-title');
    if (title) title.textContent = value + (value === 1 ? ' reply' : ' replies');
  };

  const buildComment = (comment, nested) => {
    const li = document.createElement('li');
    li.className = 'feed-comment' + (nested ? ' is-nested' : '');
    li.id = 'comment-' + comment.id;

    const main = document.createElement('div');
    main.className = 'feed-comment-main';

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

    const wrap = document.createElement('div');
    wrap.className = 'feed-comment-body';

    const head = document.createElement('p');
    head.className = 'feed-comment-head';
    const who = document.createElement('strong');
    who.textContent = comment.author_name;
    const when = document.createElement('span');
    when.className = 'feed-comment-when';
    when.textContent = 'just now';
    head.appendChild(who);
    head.appendChild(document.createTextNode(' '));
    head.appendChild(when);

    const text = document.createElement('p');
    text.className = 'feed-comment-text';
    text.textContent = comment.body;

    const actions = document.createElement('div');
    actions.className = 'feed-comment-actions';

    const likeForm = document.createElement('form');
    likeForm.setAttribute('data-comment-like-form', '');
    likeForm.method = 'post';
    likeForm.action = '/community/comment/' + comment.id + '/like';
    likeForm.appendChild(csrfField());
    const likeButton = document.createElement('button');
    likeButton.className = 'feed-action';
    likeButton.type = 'submit';
    likeButton.setAttribute('aria-pressed', 'false');
    likeButton.innerHTML = '<span aria-hidden="true" data-comment-like-icon>♡</span> <span data-comment-like-count>0</span>';
    likeForm.appendChild(likeButton);
    actions.appendChild(likeForm);

    const deleteForm = document.createElement('form');
    deleteForm.setAttribute('data-comment-delete-form', '');
    deleteForm.setAttribute('data-confirm', 'Delete this reply?');
    deleteForm.method = 'post';
    deleteForm.action = '/community/comment/' + comment.id + '/delete';
    deleteForm.appendChild(csrfField());
    const deleteButton = document.createElement('button');
    deleteButton.className = 'feed-delete-button';
    deleteButton.type = 'submit';
    deleteButton.textContent = 'Delete';
    deleteForm.appendChild(deleteButton);
    actions.appendChild(deleteForm);

    // A reply rendered by the server also carries a "Reply" toggle and its own
    // inline form. Without them a just-posted reply could not be answered
    // until the page was reloaded.
    const replyToggle = document.createElement('button');
    replyToggle.className = 'feed-action';
    replyToggle.type = 'button';
    replyToggle.setAttribute('data-reply-toggle', comment.id);
    replyToggle.textContent = 'Reply';
    actions.appendChild(replyToggle);

    wrap.appendChild(head);
    wrap.appendChild(text);
    wrap.appendChild(actions);

    const nestedForm = document.createElement('form');
    nestedForm.className = 'feed-reply feed-reply-inline';
    nestedForm.method = 'post';
    const existingReplyForm = document.querySelector('[data-reply-form]');
    nestedForm.action = existingReplyForm
      ? existingReplyForm.getAttribute('action')
      : window.location.pathname.replace(/\/$/, '') + '/comment';
    nestedForm.setAttribute('data-reply-form', '');
    nestedForm.setAttribute('data-reply-for', comment.id);
    nestedForm.hidden = true;
    nestedForm.appendChild(csrfField());
    const nestedInput = document.createElement('input');
    nestedInput.name = 'body';
    nestedInput.type = 'text';
    nestedInput.setAttribute('placeholder', 'Reply to this reply…');
    nestedInput.setAttribute('aria-label', 'Reply to ' + (comment.author_name || 'this reply'));
    const nestedSubmit = document.createElement('button');
    nestedSubmit.className = 'button button-soft button-small';
    nestedSubmit.type = 'submit';
    nestedSubmit.textContent = 'Reply';
    nestedForm.appendChild(nestedInput);
    nestedForm.appendChild(nestedSubmit);
    wrap.appendChild(nestedForm);

    const replies = document.createElement('ul');
    replies.className = 'feed-comment-replies';
    replies.setAttribute('data-replies-for', comment.id);
    wrap.appendChild(replies);

    main.appendChild(avatar);
    main.appendChild(wrap);
    li.appendChild(main);
    return li;
  };

  // Show or hide the little reply box under a comment.
  document.addEventListener('click', (event) => {
    const toggle = event.target.closest('[data-reply-toggle]');
    if (!toggle) return;
    const form = document.querySelector(
      '[data-reply-form][data-reply-for="' + toggle.getAttribute('data-reply-toggle') + '"]'
    );
    if (!form) return;
    form.hidden = !form.hidden;
    if (!form.hidden) {
      const input = form.querySelector('input[name="body"]');
      if (input) input.focus();
    }
  });

  document.addEventListener('submit', async (event) => {
    const target = event.target;
    if (!target || !target.closest) return;
    const likeForm = target.closest('[data-like-form]');
    const replyForm = target.closest('[data-reply-form]');
    const replyLikeForm = target.closest('[data-comment-like-form]');
    const deleteForm = target.closest('[data-comment-delete-form]');
    if (!likeForm && !replyForm && !replyLikeForm && !deleteForm) return;
    event.preventDefault();

    const form = likeForm || replyForm || replyLikeForm || deleteForm;
    const button = form.querySelector('button');
    if (button && button.disabled) return;

    if (deleteForm) {
      const question = deleteForm.getAttribute('data-confirm');
      if (question && !window.confirm(question)) return;
    }
    if (button) button.disabled = true;

    try {
      const data = await postForm(form);

      if (likeForm) {
        const icon = likeForm.querySelector('[data-like-icon]');
        const count = likeForm.querySelector('[data-like-count]');
        if (icon) icon.textContent = data.liked ? '♥' : '♡';
        if (count) count.textContent = data.likes;
        if (button) {
          button.classList.toggle('is-active', Boolean(data.liked));
          button.setAttribute('aria-pressed', data.liked ? 'true' : 'false');
        }
        return;
      }

      if (replyLikeForm) {
        const icon = replyLikeForm.querySelector('[data-comment-like-icon]');
        const count = replyLikeForm.querySelector('[data-comment-like-count]');
        if (icon) icon.textContent = data.liked ? '♥' : '♡';
        if (count) count.textContent = data.likes;
        if (button) {
          button.classList.toggle('is-active', Boolean(data.liked));
          button.setAttribute('aria-pressed', data.liked ? 'true' : 'false');
        }
        return;
      }

      if (deleteForm) {
        const item = deleteForm.closest('.feed-comment');
        if (item) item.remove();
        setCount(data.comment_count);
        return;
      }

      const parentId = replyForm.getAttribute('data-reply-for');
      const container = parentId
        ? document.querySelector('[data-replies-for="' + parentId + '"]')
        : document.querySelector('[data-comment-list]');
      if (container && data.comment) {
        container.appendChild(buildComment(data.comment, Boolean(parentId)));
        const empty = document.querySelector('[data-comments-empty]');
        if (empty) empty.remove();
      }
      setCount(data.comment_count);

      const input = replyForm.querySelector('textarea[name="body"], input[name="body"]');
      if (input) input.value = '';
      clearDraft(replyForm);
      if (parentId) replyForm.hidden = true;
    } catch (err) {
      if (replyForm) showReplyError(replyForm, err.message);
      else if (button) button.title = err.message;
    } finally {
      if (button) button.disabled = false;
    }
  });

})();


// ==========================================================================
// FOLLOW & NOTES — the follow button and the note form on a member's page.
// The buttons have been in the templates since the profile pages shipped, but
// no script ever listened for them, so following did nothing at all.
// ==========================================================================
(function () {
  const meta = document.querySelector('meta[name="csrf-token"]');
  const token = meta ? meta.getAttribute('content') : '';

  const send = (url, fields) => fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: {
      'Content-Type': 'application/x-www-form-urlencoded',
      'X-CSRF-Token': token,
      Accept: 'application/json',
    },
    body: new URLSearchParams(fields || {}).toString(),
  }).then((res) => res.json().catch(() => ({})).then((data) => {
    if (!res.ok) {
      const error = new Error(data.error || 'That did not go through. Please try again.');
      error.needProfile = Boolean(data.needProfile);
      throw error;
    }
    return data;
  }));

  document.addEventListener('click', (event) => {
    const button = event.target.closest('[data-follow]');
    if (!button) return;
    event.preventDefault();
    const handle = button.getAttribute('data-handle');
    if (!handle || button.disabled) return;
    button.disabled = true;
    button.classList.add('is-busy');

    send('/api/profiles/' + encodeURIComponent(handle) + '/follow')
      .then((data) => {
        const following = Boolean(data.following);
        document.querySelectorAll('[data-follow][data-handle="' + handle + '"]').forEach((node) => {
          node.classList.toggle('is-following', following);
          node.setAttribute('aria-pressed', following ? 'true' : 'false');
          const label = node.querySelector('[data-follow-label]');
          if (label) label.textContent = following ? 'Following ✓' : 'Follow';
        });
        const total = document.querySelector('[data-followers-stat] strong');
        if (total && typeof data.followers === 'number') total.textContent = data.followers;
      })
      .catch((error) => {
        if (error.needProfile) {
          window.location.assign('/profile');
          return;
        }
        button.title = error.message;
      })
      .finally(() => {
        button.disabled = false;
        button.classList.remove('is-busy');
      });
  });

  const noteForm = document.querySelector('[data-note-form]');
  if (!noteForm) return;
  const noteStatus = document.querySelector('[data-note-status]');

  const say = (message, isError) => {
    if (!noteStatus) return;
    noteStatus.hidden = false;
    noteStatus.textContent = message;
    noteStatus.classList.toggle('is-error', Boolean(isError));
  };

  noteForm.addEventListener('submit', (event) => {
    event.preventDefault();
    const input = noteForm.querySelector('[name="body"]');
    const button = noteForm.querySelector('button');
    const body = input ? input.value.trim() : '';
    if (body.length < 2) {
      say('Write a line or two first.', true);
      return;
    }
    if (button) button.disabled = true;
    const handle = noteForm.getAttribute('data-handle') || '';
    send('/api/profiles/' + encodeURIComponent(handle) + '/note', { body })
      .then((data) => {
        window.satisarClearDraft(noteForm);
        if (input) input.value = '';
        noteForm.hidden = true;
        say(data.message || 'Note sent.', false);
      })
      .catch((error) => {
        if (error.needProfile) {
          window.location.assign('/profile');
          return;
        }
        say(error.message, true);
      })
      .finally(() => {
        if (button) button.disabled = false;
      });
  });
})();


// ==========================================================================
// HEADER MENUS — "More" on a laptop, the ☰ panel on a phone.
// The ☰ button had no script behind it at all, so tapping it did nothing and
// everything outside the four primary links was unreachable on mobile.
// ==========================================================================
(function () {
  const closeDesktopMenus = () => {
    document.querySelectorAll('[data-more-menu]').forEach((menu) => {
      menu.hidden = true;
    });
    document.querySelectorAll('[data-more-toggle]').forEach((button) => {
      button.setAttribute('aria-expanded', 'false');
    });
    document.querySelectorAll('[data-bell-menu]').forEach((menu) => {
      menu.hidden = true;
    });
    document.querySelectorAll('[data-bell-button]').forEach((button) => {
      button.setAttribute('aria-expanded', 'false');
    });
    document.querySelectorAll('[data-profile-menu]').forEach((menu) => {
      menu.hidden = true;
    });
    document.querySelectorAll('[data-profile-toggle]').forEach((button) => {
      button.setAttribute('aria-expanded', 'false');
    });
  };

  const setMenuScrim = (open) => {
    const scrim = document.querySelector('[data-menu-scrim]');
    if (scrim) scrim.classList.toggle('is-open', open);
  };

  const closeMobileMenu = () => {
    const nav = document.getElementById('mobile-navigation');
    const button = document.querySelector('[data-menu-toggle]');
    if (!nav) return;
    nav.classList.remove('is-open');
    nav.setAttribute('aria-hidden', 'true');
    setMenuScrim(false);
    if (button) {
      button.setAttribute('aria-expanded', 'false');
      button.setAttribute('aria-label', 'Open navigation menu');
    }
  };

  document.addEventListener('click', (event) => {
    const moreButton = event.target.closest('[data-more-toggle]');
    if (moreButton) {
      event.preventDefault();
      const menu = document.querySelector('[data-more-menu]');
      if (!menu) return;
      const opening = menu.hidden;
      closeDesktopMenus();
      if (opening) {
        menu.hidden = false;
        moreButton.setAttribute('aria-expanded', 'true');
      }
      return;
    }

    const profileButton = event.target.closest('[data-profile-toggle]');
    if (profileButton) {
      event.preventDefault();
      const menu = document.getElementById(profileButton.getAttribute('aria-controls') || '')
        || document.querySelector('[data-profile-menu]');
      if (!menu) return;
      const opening = menu.hidden;
      closeDesktopMenus();
      if (opening) {
        menu.hidden = false;
        profileButton.setAttribute('aria-expanded', 'true');
      }
      return;
    }

    const drawerMore = event.target.closest('[data-drawer-more]');
    if (drawerMore) {
      event.preventDefault();
      const targetId = drawerMore.getAttribute('aria-controls');
      const target = targetId ? document.getElementById(targetId) : null;
      if (!target) return;
      const opening = target.hidden;
      target.hidden = !opening;
      drawerMore.setAttribute('aria-expanded', opening ? 'true' : 'false');
      return;
    }

    const menuButton = event.target.closest('[data-menu-toggle]');
    if (menuButton) {
      event.preventDefault();
      const nav = document.getElementById('mobile-navigation');
      if (!nav) return;
      const opening = !nav.classList.contains('is-open');
      nav.classList.toggle('is-open', opening);
      nav.setAttribute('aria-hidden', opening ? 'false' : 'true');
      setMenuScrim(opening);
      menuButton.setAttribute('aria-expanded', opening ? 'true' : 'false');
      menuButton.setAttribute('aria-label', opening ? 'Close navigation menu' : 'Open navigation menu');
      return;
    }

    if (event.target.closest('[data-menu-link]')) {
      closeMobileMenu();
    }

    if (event.target.closest('[data-menu-scrim]')) {
      closeMobileMenu();
      return;
    }

    // A tap anywhere else puts the dropdowns away — but not the click that just
    // opened one, which is why the two wrappers are excluded.
    if (!event.target.closest('[data-more-menu]')
        && !event.target.closest('[data-bell-wrap]')
        && !event.target.closest('[data-profile-wrap]')) {
      closeDesktopMenus();
    }
  });

  document.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape') return;
    closeDesktopMenus();
    closeMobileMenu();
  });
})();

/* ------------------------------------------------------------------ read aloud */
// "Listen" beside A-/A/A+ reads the title and the prose aloud. The control is
// revealed only when this browser can actually speak, so a device without a
// speech engine never shows a dead button.
(function readAloud() {
  var groups = document.querySelectorAll("[data-listen-group]");
  if (!groups.length) return;
  if (!("speechSynthesis" in window) || typeof window.SpeechSynthesisUtterance !== "function") {
    return;
  }
  var synth = window.speechSynthesis;
  var active = null;
  var activeUtterance = null;
  var paused = false;
  var voice = null;

  // en-IN first (the names in these stories are Kashmiri), then any English,
  // then whatever the device offers. Voices arrive asynchronously in Chrome.
  var pickVoice = function () {
    var voices = synth.getVoices ? synth.getVoices() : [];
    if (!voices.length) return null;
    var indian = voices.filter(function (v) { return /^en[-_]IN/i.test(v.lang); });
    if (indian.length) return indian[0];
    var english = voices.filter(function (v) { return /^en([-_]|$)/i.test(v.lang); });
    return english.length ? english[0] : voices[0];
  };
  voice = pickVoice();
  if (synth.addEventListener) {
    synth.addEventListener("voiceschanged", function () { voice = pickVoice(); });
  }

  var mark = function (group, state) {
    var play = group.querySelector("[data-listen]");
    var label = group.querySelector("[data-listen-label]");
    if (play) play.setAttribute("aria-pressed", state === "playing" ? "true" : "false");
    group.classList.toggle("is-playing", state === "playing");
    group.classList.toggle("is-paused", state === "paused");
    if (label) {
      label.textContent = state === "playing" ? "Pause" : state === "paused" ? "Resume" : "Listen";
    }
  };

  var reset = function () {
    if (active) mark(active, "idle");
    active = null;
    activeUtterance = null;
    paused = false;
  };

  var stop = function () {
    if (synth.speaking || synth.pending || synth.paused) synth.cancel();
    reset();
  };

  var textFor = function (group) {
    var title = group.getAttribute("data-speech-title") || "";
    var target = document.querySelector(group.getAttribute("data-speech-target") || "");
    var body = target ? target.innerText : "";
    return (title + ". " + body).replace(/\s+/g, " ").trim();
  };

  var start = function (group) {
    var text = textFor(group);
    if (!text) return;
    stop();
    var utterance = new SpeechSynthesisUtterance(text.slice(0, 30000));
    utterance.rate = 0.95;
    if (voice) {
      utterance.voice = voice;
      utterance.lang = voice.lang;
    } else {
      utterance.lang = "en-IN";
    }
    utterance.onend = utterance.onerror = function () {
      if (activeUtterance === utterance) reset();
    };
    active = group;
    activeUtterance = utterance;
    mark(group, "playing");
    synth.speak(utterance);
  };

  document.addEventListener("click", function (event) {
    var group = event.target.closest("[data-listen-group]");
    if (!group) return;
    if (event.target.closest("[data-listen-stop]")) {
      stop();
      return;
    }
    if (!event.target.closest("[data-listen]")) return;

    if (active !== group) {
      start(group);
      return;
    }
    if (paused) {
      synth.resume();
      paused = false;
      mark(group, "playing");
    } else if (synth.speaking) {
      synth.pause();
      paused = true;
      mark(group, "paused");
    } else {
      start(group);
    }
  });

  // Never leave a voice reading over the next page.
  window.addEventListener("pagehide", stop);
  window.addEventListener("beforeunload", stop);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "hidden") stop();
  });

  groups.forEach(function (group) { group.classList.add("is-supported"); });
})();

/* --------------------------------------------------------------- offline shell */
if ("serviceWorker" in navigator) {
  window.addEventListener("load", function () {
    navigator.serviceWorker.register("/sw.js").catch(function () { /* older browser */ });
  });
}

/* --------------------------------------------------------------- copy a link */
document.addEventListener("click", function (event) {
  var button = event.target.closest("[data-copy-link]");
  if (!button || !navigator.clipboard) return;
  var url = new URL(button.dataset.copyLink, location.origin).href;
  navigator.clipboard.writeText(url).then(function () {
    var label = button.textContent;
    button.textContent = "Copied";
    setTimeout(function () { button.textContent = label; }, 1800);
  }).catch(function () { /* clipboard blocked */ });
});

/* ------------------------------------------------------------ cite an entry */
(function citeEntry() {
  function announce(button, ok) {
    var row = button.parentNode;
    var status = row ? row.querySelector("[data-cite-status]") : null;
    if (status) status.textContent = ok ? "Citation copied" : "Could not copy the citation";
    button.classList.toggle("is-copied", ok);
    clearTimeout(button._citeTimer);
    button._citeTimer = setTimeout(function () {
      if (status) status.textContent = "";
      button.classList.remove("is-copied");
    }, 2400);
  }

  // Fallback for browsers where the async clipboard is blocked.
  function legacyCopy(text) {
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

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-cite-entry]");
    if (!button) return;
    var title = (button.dataset.citeTitle || "").trim();
    var url = (button.dataset.citeUrl || "").trim();
    if (!url) return;
    var citation = '"' + (title || "Archive entry") + '." Satisar Archives. ' + url;
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(citation).then(function () {
        announce(button, true);
      }).catch(function () {
        announce(button, legacyCopy(citation));
      });
      return;
    }
    announce(button, legacyCopy(citation));
  });
})();

/* A day tap on a phone reloads the page for that date; bring its panel into
   view so the answer to the tap is visible without hunting below the month. */
(function dayPanelFocus() {
  var KEY = "satisar-picked-day";
  document.addEventListener("click", function (event) {
    if (!event.target.closest(".day-cell")) return;
    try { sessionStorage.setItem(KEY, "1"); } catch (error) { /* ignore */ }
  });

  var picked = false;
  try {
    picked = sessionStorage.getItem(KEY) === "1";
    sessionStorage.removeItem(KEY);
  } catch (error) { /* ignore */ }

  if (picked && window.matchMedia("(max-width: 900px)").matches) {
    var panel = document.querySelector(".calendar-details");
    if (panel) setTimeout(function () { panel.scrollIntoView({ block: "start" }); }, 60);
  }
})();

// ==========================================================================
// PROFILE DASHBOARD — personal dates and the reminder actions
// The markup shipped without any behaviour attached, so "Add the date",
// the × on a saved date, "Enable browser reminders", "Show a sample" and
// "Preview my digest" all looked dead. The endpoints already existed.
// ==========================================================================
(function () {
  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';

  const sendJson = (url, body) => fetch(url, {
    method: 'POST',
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrfToken, Accept: 'application/json' },
    body: JSON.stringify(body || {}),
  }).then((response) => response.json().catch(() => ({})).then((payload) => {
    if (!response.ok) throw new Error(payload.error || 'That did not go through. Please try again.');
    return payload;
  }));

  const say = (node, message, isError) => {
    if (!node) return;
    node.textContent = message || '';
    node.classList.toggle('is-error', Boolean(isError));
    node.classList.toggle('is-success', Boolean(message) && !isError);
  };

  // ---- Dates: add, remove, and repaint the list in place -----------------
  const dateForm = document.querySelector('[data-date-form]');
  const upcomingList = document.querySelector('[data-upcoming-list]');

  const paintUpcoming = (items) => {
    if (!upcomingList) return;
    upcomingList.textContent = '';
    if (!items || !items.length) {
      const empty = document.createElement('p');
      empty.className = 'rail-empty';
      empty.setAttribute('data-upcoming-empty', '');
      empty.textContent = 'No dates yet — add the first one above.';
      upcomingList.appendChild(empty);
      return;
    }
    items.forEach((d) => {
      const paksha = ((d.tithi && d.tithi.paksha) || '').toLowerCase();
      const item = document.createElement('div');
      item.className = 'upcoming-item';
      if (paksha.indexOf('shukla') !== -1) item.classList.add('is-shukla');
      else if (paksha.indexOf('krishna') !== -1) item.classList.add('is-krishna');
      item.setAttribute('data-date-id', d.id);

      const when = document.createElement('div');
      when.className = 'upcoming-when' + (Number(d.days_until) <= Number(d.days_before || 0) ? ' is-due' : '');
      const whenStrong = document.createElement('strong');
      whenStrong.textContent = d.days_until === 0 ? 'Today' : (d.days_until === 1 ? 'Tomorrow' : d.days_until + ' days');
      const whenSpan = document.createElement('span');
      whenSpan.textContent = d.date_label || '';
      when.append(whenStrong, whenSpan);

      const what = document.createElement('div');
      what.className = 'upcoming-what';
      const whatStrong = document.createElement('strong');
      whatStrong.textContent = d.title || '';
      const meta = document.createElement('span');
      meta.textContent = (d.remind ? 'reminders on' : 'no reminders') + (d.is_public ? ' · public' : '');
      what.append(whatStrong, meta);
      if (d.tithi && d.tithi.tithi_name) {
        const lunar = document.createElement('span');
        lunar.className = 'upcoming-lunar';
        lunar.textContent = d.tithi.tithi_name + ' · ' + (paksha.indexOf('shukla') !== -1 ? 'waxing' : 'waning');
        what.appendChild(lunar);
      }

      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'upcoming-remove';
      remove.setAttribute('data-date-remove', d.id);
      remove.setAttribute('aria-label', 'Remove ' + (d.title || 'this date'));
      remove.textContent = '×';

      item.append(when, what, remove);
      upcomingList.appendChild(item);
    });
  };

  if (dateForm) {
    const dateStatus = dateForm.querySelector('[data-date-status]');
    const submit = dateForm.querySelector('[type="submit"]');
    const submitLabel = dateForm.querySelector('[data-date-submit-label]');

    dateForm.addEventListener('submit', (event) => {
      event.preventDefault();
      const value = (name) => {
        const control = dateForm.querySelector('[name="' + name + '"]');
        return control ? control.value : '';
      };
      const isPublic = dateForm.querySelector('[name="is_public"]');
      const original = submitLabel ? submitLabel.textContent : '';
      if (submit) submit.disabled = true;
      if (submitLabel) submitLabel.textContent = 'Adding…';
      say(dateStatus, '');
      sendJson('/api/profile/dates', {
        title: value('title').trim(),
        month: value('month'),
        day: value('day'),
        year: value('year'),
        days_before: value('days_before'),
        remind: true,
        is_public: Boolean(isPublic && isPublic.checked),
      }).then((payload) => {
        window.satisarClearDraft(dateForm);
        const saved = (payload && payload.upcoming) || [];
        paintUpcoming(saved);
        const titleInput = dateForm.querySelector('[name="title"]');
        if (titleInput) titleInput.value = '';
        const yearInput = dateForm.querySelector('[name="year"]');
        if (yearInput) yearInput.value = '';
        // The list only carries dates inside the reminder horizon, so a far-off
        // date is saved but invisible — say so instead of showing an empty box.
        say(dateStatus, saved.length
          ? 'Saved — reminders follow the schedule above.'
          : 'Saved. It will appear here once it is within three months.', false);
      }).catch((error) => {
        say(dateStatus, error.message, true);
      }).then(() => {
        if (submit) submit.disabled = false;
        if (submitLabel) submitLabel.textContent = original;
      });
    });
  }

  if (upcomingList) {
    upcomingList.addEventListener('click', (event) => {
      const button = event.target.closest('[data-date-remove]');
      if (!button || button.disabled) return;
      const dateId = button.getAttribute('data-date-remove');
      button.disabled = true;
      // The status line lives in the add form, which is outside this list, so
      // it is looked up fresh rather than captured here.
      const noteDate = (message, isError) => {
        const note = document.querySelector('[data-date-status]');
        if (!note) return;
        note.textContent = message || '';
        note.classList.toggle('is-error', Boolean(isError));
      };
      sendJson('/api/profile/dates/' + encodeURIComponent(dateId) + '/delete')
        .then((payload) => {
          paintUpcoming(payload.upcoming);
          noteDate('Date removed.');
        })
        .catch((error) => {
          button.disabled = false;
          noteDate(error.message || 'That date could not be removed.', true);
        });
    });
  }

  // ---- Reminder actions -------------------------------------------------
  const remindersPanel = document.querySelector('[data-reminders-panel]');
  const reminderStatus = remindersPanel ? remindersPanel.querySelector('[data-reminders-status]') : null;
  const remindersDue = remindersPanel ? remindersPanel.querySelector('[data-reminders-due]') : null;

  const paintSample = (title, line) => {
    if (!remindersDue) return;
    remindersDue.textContent = '';
    const card = document.createElement('p');
    card.className = 'rail-note reminder-sample';
    const strong = document.createElement('strong');
    strong.textContent = title;
    card.append(strong, document.createTextNode(' — ' + line));
    remindersDue.appendChild(card);
  };

  const enableButton = remindersPanel ? remindersPanel.querySelector('[data-enable-notifications]') : null;
  if (enableButton) {
    enableButton.addEventListener('click', () => {
      if (!('Notification' in window)) {
        say(reminderStatus, 'This browser cannot show reminders. The email digest above still works.', true);
        return;
      }
      const markOn = () => {
        enableButton.classList.add('is-on');
        enableButton.setAttribute('aria-pressed', 'true');
        say(reminderStatus, 'Browser reminders are on for this browser.', false);
      };
      if (Notification.permission === 'granted') {
        markOn();
        return;
      }
      if (Notification.permission === 'denied') {
        say(reminderStatus, 'Reminders are blocked in this browser. Allow notifications for this site in the browser settings, then try again.', true);
        return;
      }
      Notification.requestPermission().then((permission) => {
        if (permission === 'granted') markOn();
        else say(reminderStatus, 'Reminders stay off until this browser allows them. The email digest still works.', true);
      }).catch(() => {
        say(reminderStatus, 'This browser did not answer the permission request.', true);
      });
    });
  }

  const sampleButton = remindersPanel ? remindersPanel.querySelector('[data-test-reminder]') : null;
  if (sampleButton) {
    sampleButton.addEventListener('click', () => {
      const line = 'Nani’s birthday is in 3 days (14 September).';
      if ('Notification' in window && Notification.permission === 'granted') {
        try { new Notification('A date is coming up', { body: line, tag: 'satisar-sample' }); } catch (err) { /* the card below still shows it */ }
      }
      paintSample('Sample reminder', line);
      say(reminderStatus, 'That is how a reminder reads. Turn on browser reminders to get it on this device.', false);
    });
  }

  const digestButton = remindersPanel ? remindersPanel.querySelector('[data-digest-test]') : null;
  if (digestButton) {
    digestButton.addEventListener('click', () => {
      const label = digestButton.querySelector('[data-digest-label]');
      const original = label ? label.textContent : '';
      digestButton.disabled = true;
      if (label) label.textContent = 'Sending the preview…';
      say(reminderStatus, '');
      sendJson('/api/profile/digest-test')
        .then((payload) => {
          say(reminderStatus, payload.delivery === 'email'
            ? 'Preview sent — check your inbox.'
            : 'No mail server is set up yet, so the preview was written to the review desk outbox.', false);
        })
        .catch((error) => { say(reminderStatus, error.message, true); })
        .then(() => {
          digestButton.disabled = false;
          if (label) label.textContent = original;
        });
    });
  }
})();

/* Profile dashboard: four tabs, phones only. Above 900px the tab bar is hidden
   by CSS and every card is shown at once, so the desktop dashboard is the
   dashboard it always was. The cards are grouped, not re-created — every
   input, form id and data hook is untouched. */
(function () {
  const narrow = window.matchMedia('(max-width: 900px)');
  document.querySelectorAll('[data-profile-tabs]').forEach(function (tabs) {
    const root = tabs.closest('[data-profile-root]');
    if (!root) return;
    const buttons = Array.prototype.slice.call(tabs.querySelectorAll('[data-profile-tab]'));
    const panels = Array.prototype.slice.call(root.querySelectorAll('[data-profile-panel]'));
    if (!buttons.length || !panels.length) return;
    let view = 'overview';

    function activate(next, focus) {
      view = next;
      buttons.forEach(function (button) {
        const on = button.getAttribute('data-profile-tab') === next;
        button.classList.toggle('is-active', on);
        button.setAttribute('aria-selected', on ? 'true' : 'false');
        button.setAttribute('tabindex', on ? '0' : '-1');
        if (on && focus) button.focus();
      });
      panels.forEach(function (panel) {
        panel.hidden = panel.getAttribute('data-profile-panel') !== next;
      });
    }

    function sync() {
      if (narrow.matches) {
        activate(view);
      } else {
        panels.forEach(function (panel) { panel.hidden = false; });
      }
    }

    tabs.addEventListener('click', function (event) {
      const button = event.target.closest('[data-profile-tab]');
      if (button) activate(button.getAttribute('data-profile-tab'));
    });

    tabs.addEventListener('keydown', function (event) {
      if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') return;
      const current = buttons.findIndex(function (button) {
        return button.classList.contains('is-active');
      });
      if (current === -1) return;
      event.preventDefault();
      const step = event.key === 'ArrowRight' ? 1 : -1;
      const next = buttons[(current + step + buttons.length) % buttons.length];
      activate(next.getAttribute('data-profile-tab'), true);
    });

    narrow.addEventListener('change', sync);
    // "/profile#dates" is already handed out by the calendar and the bell.
    if (narrow.matches && window.location.hash === '#dates') view = 'dates';
    sync();
  });
})();

/* Mobile community composer expands only when a member chooses to write. */
(function () {
  document.querySelectorAll('[data-feed-composer]').forEach(function (form) {
    const button = form.querySelector('[data-composer-expand]');
    const fields = form.querySelector('[data-composer-fields]');
    const narrow = window.matchMedia('(max-width: 768px)');
    if (!button || !fields) return;
    function sync() {
      if (!narrow.matches) {
        fields.hidden = false;
        button.hidden = true;
        button.setAttribute('aria-expanded', 'true');
      } else {
        fields.hidden = true;
        button.hidden = false;
        button.setAttribute('aria-expanded', 'false');
      }
    }
    button.addEventListener('click', function () {
      fields.hidden = false;
      button.setAttribute('aria-expanded', 'true');
      form.querySelector('#post-body')?.focus();
    });
    narrow.addEventListener('change', sync);
    sync();
  });
})();

/* Community topic chips keep one native form value and allow a clear action. */
(function () {
  document.querySelectorAll('[data-topic-chooser]').forEach(function (chooser) {
    const value = chooser.querySelector('[data-topic-value]');
    if (!value) return;
    chooser.addEventListener('click', function (event) {
      const button = event.target.closest('[data-topic-option]');
      if (!button || !chooser.contains(button)) return;
      const next = value.value === button.getAttribute('data-topic-option')
        ? '' : button.getAttribute('data-topic-option');
      value.value = next;
      chooser.querySelectorAll('[data-topic-option]').forEach(function (option) {
        const active = option.getAttribute('data-topic-option') === next;
        option.setAttribute('aria-pressed', active ? 'true' : 'false');
        option.classList.toggle('is-active', active);
      });
    });
  });
})();

/* The dates form starts folded so upcoming dates and reminder settings lead. */
(function () {
  document.querySelectorAll('[data-date-form-toggle]').forEach(function (button) {
    const form = document.getElementById(button.getAttribute('aria-controls'));
    if (!form) return;
    button.addEventListener('click', function () {
      const open = form.hidden;
      form.hidden = !open;
      button.setAttribute('aria-expanded', open ? 'true' : 'false');
      if (open) form.querySelector('input[name="title"]')?.focus();
    });
  });
})();

/* Phones fold a long explanatory block behind its own summary; desktop keeps it
   open, and the summary is hidden there by CSS. One handler serves /contribute
   and /places, and it follows a resize in either direction. */
(function () {
  const narrow = window.matchMedia('(max-width: 768px)');
  function sync() {
    document.querySelectorAll('[data-collapse-on-mobile]').forEach(function (block) {
      if (narrow.matches) block.removeAttribute('open');
      else block.setAttribute('open', '');
    });
  }
  narrow.addEventListener('change', sync);
  sync();
})();

/* Member Memories: instant in-page category filtering.
   The server renders every approved memory with data-memory-category; the
   active filter only marks items hidden. Clicking a pill filters in place and
   updates ?category= with replaceState, so the page never reloads and the pill
   bar keeps its horizontal scroll position. */
(function () {
  const page = document.querySelector('[data-memories-page]');
  if (!page) return;
  const pills = Array.from(page.querySelectorAll('[data-memory-filter]'));
  const items = Array.from(page.querySelectorAll('[data-memory-item]'));
  const sections = Array.from(page.querySelectorAll('[data-memory-section]'));
  const empty = page.querySelector('[data-memories-empty]');
  const filtersBar = page.querySelector('.memories-filters');
  const reduceMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function matches(item, key) {
    if (key === 'all') return true;
    const keys = (item.getAttribute('data-memory-category') || '').split(/\s+/);
    return keys.indexOf(key) !== -1;
  }

  function applyFilter(key, updateUrl) {
    let visibleCount = 0;
    items.forEach(function (item) {
      const show = matches(item, key);
      const wasHidden = item.hidden;
      item.hidden = !show;
      if (show) visibleCount += 1;
      if (show && wasHidden && !reduceMotion && typeof item.animate === 'function') {
        item.animate(
          [{ opacity: 0, transform: 'translateY(4px)' }, { opacity: 1, transform: 'none' }],
          { duration: 200, easing: 'ease-out' }
        );
      }
    });
    sections.forEach(function (section) {
      section.hidden = !section.querySelector('[data-memory-item]:not([hidden])');
    });
    if (empty) empty.hidden = visibleCount > 0;
    pills.forEach(function (pill) {
      const active = pill.getAttribute('data-memory-filter') === key;
      pill.classList.toggle('is-active', active);
      pill.setAttribute('aria-pressed', active ? 'true' : 'false');
      if (active) pill.setAttribute('aria-current', 'page');
      else pill.removeAttribute('aria-current');
    });
    if (updateUrl) {
      const base = window.location.pathname;
      const next = key === 'all' ? base : base + '?category=' + encodeURIComponent(key);
      if (window.location.pathname + window.location.search !== next) {
        window.history.replaceState(null, '', next + window.location.hash);
      }
    }
  }

  function selectFilter(key, updateUrl) {
    const scrollLeft = filtersBar ? filtersBar.scrollLeft : 0;
    applyFilter(key, updateUrl);
    if (filtersBar) filtersBar.scrollLeft = scrollLeft;
  }

  page.addEventListener('click', function (event) {
    const pill = event.target.closest('[data-memory-filter]');
    if (pill && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button)) {
      event.preventDefault();
      selectFilter(pill.getAttribute('data-memory-filter') || 'all', true);
      return;
    }
    const showAll = event.target.closest('[data-memory-show-all]');
    if (showAll && !(event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button)) {
      event.preventDefault();
      selectFilter('all', true);
    }
  });

  const activePill = pills.find(function (pill) {
    return pill.getAttribute('aria-pressed') === 'true' || pill.classList.contains('is-active');
  });
  applyFilter(activePill ? activePill.getAttribute('data-memory-filter') || 'all' : 'all', false);
})();

/* Member Memories photo fallback, on the list and the detail page.
   Frames stay visible by default, so a lazy image can load and an image that
   already finished loading before this script ran is never hidden. A frame is
   hidden only when the browser reports an actual error (or the image is
   already complete with no pixels). */
(function () {
  function guard(img) {
    const frame = img.closest('.memory-photo-frame');
    if (!frame) return;
    function hide() {
      frame.hidden = true;
      frame.classList.add('is-broken');
      const card = frame.closest('[data-memory-card]');
      if (card) {
        card.classList.remove('has-photo');
        card.classList.add('is-photo-broken');
      }
    }
    img.addEventListener('error', hide);
    if (img.complete && img.naturalWidth === 0) hide();
  }
  document.querySelectorAll('[data-memory-photo]').forEach(guard);
})();

/* Build Log (/devlog): search + category pills combine in place, cards expand
   and collapse, and each card flips between Technical and Plain English.
   CSP-safe: no inline handlers, and a #hash link expands its target. */
(function () {
  const page = document.querySelector('[data-devlog-page]');
  if (!page) return;
  const search = page.querySelector('[data-devlog-search]');
  const count = page.querySelector('[data-devlog-count]');
  const empty = page.querySelector('[data-devlog-empty]');
  const reset = page.querySelector('[data-devlog-reset]');
  const expandAll = page.querySelector('[data-devlog-expand-all]');
  const buttons = Array.from(page.querySelectorAll('[data-devlog-filter]'));
  const tierButtons = Array.from(page.querySelectorAll('[data-devlog-tier-filter]'));
  const entries = Array.from(page.querySelectorAll('[data-devlog-entry]'));
  let activeCategory = 'all';
  let activeTier = 'all';

  function applyFilters(updateUrl) {
    const query = (search && search.value ? search.value : '').trim().toLowerCase();
    const terms = query.split(/\s+/).filter(Boolean);
    let visible = 0;
    entries.forEach(function (entry) {
      const categoryMatch = activeCategory === 'all' || entry.getAttribute('data-devlog-category') === activeCategory;
      const tierMatch = activeTier === 'all' || entry.getAttribute('data-tier') === activeTier;
      const haystack = entry.getAttribute('data-search') || '';
      const searchMatch = terms.every(function (term) { return haystack.indexOf(term) !== -1; });
      const show = categoryMatch && tierMatch && searchMatch;
      entry.hidden = !show;
      if (show) visible += 1;
    });
    buttons.forEach(function (button) {
      const active = button.getAttribute('data-devlog-filter') === activeCategory;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    tierButtons.forEach(function (button) {
      const active = button.getAttribute('data-devlog-tier-filter') === activeTier;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-pressed', active ? 'true' : 'false');
    });
    if (count) count.textContent = 'Showing ' + visible + ' of ' + entries.length + ' entries';
    if (empty) empty.hidden = visible > 0;
    syncExpandAll();
    if (updateUrl) {
      const base = window.location.pathname;
      const params = [];
      if (activeCategory !== 'all') params.push('category=' + encodeURIComponent(activeCategory));
      if (activeTier !== 'all') params.push('tier=' + encodeURIComponent(activeTier));
      const next = base + (params.length ? '?' + params.join('&') : '');
      if (window.location.pathname + window.location.search !== next) {
        window.history.replaceState(null, '', next + window.location.hash);
      }
    }
  }

  function setExpanded(entry, expanded) {
    const toggle = entry.querySelector('[data-devlog-toggle]');
    const body = entry.querySelector('[data-devlog-body]');
    if (!toggle || !body) return;
    toggle.setAttribute('aria-expanded', expanded ? 'true' : 'false');
    body.hidden = !expanded;
  }

  function visibleEntries() {
    return entries.filter(function (entry) { return !entry.hidden; });
  }

  function allVisibleExpanded() {
    const visible = visibleEntries();
    return visible.length > 0 && visible.every(function (entry) {
      const toggle = entry.querySelector('[data-devlog-toggle]');
      return toggle && toggle.getAttribute('aria-expanded') === 'true';
    });
  }

  function syncExpandAll() {
    if (!expandAll) return;
    const expanded = allVisibleExpanded();
    expandAll.textContent = expanded ? 'Collapse all' : 'Expand all';
    expandAll.setAttribute('aria-pressed', expanded ? 'true' : 'false');
  }

  function expandFromHash() {
    const hash = (window.location.hash || '').replace(/^#/, '');
    if (!hash) return false;
    let target = null;
    try { target = document.getElementById(decodeURIComponent(hash)); } catch (error) { target = document.getElementById(hash); }
    if (!target || !target.hasAttribute('data-devlog-entry')) return false;
    activeCategory = 'all';
    activeTier = 'all';
    if (search) search.value = '';
    applyFilters(false);
    target.hidden = false;
    setExpanded(target, true);
    syncExpandAll();
    window.requestAnimationFrame(function () {
      target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    return true;
  }

  page.addEventListener('click', function (event) {
    const filterButton = event.target.closest('[data-devlog-filter]');
    if (filterButton) {
      activeCategory = filterButton.getAttribute('data-devlog-filter') || 'all';
      applyFilters(true);
      return;
    }
    const tierButton = event.target.closest('[data-devlog-tier-filter]');
    if (tierButton) {
      activeTier = tierButton.getAttribute('data-devlog-tier-filter') || 'all';
      applyFilters(true);
      return;
    }
    if (reset && event.target.closest('[data-devlog-reset]')) {
      activeCategory = 'all';
      activeTier = 'all';
      if (search) search.value = '';
      applyFilters(true);
      return;
    }
    if (expandAll && event.target.closest('[data-devlog-expand-all]')) {
      const open = !allVisibleExpanded();
      visibleEntries().forEach(function (entry) { setExpanded(entry, open); });
      syncExpandAll();
      return;
    }
    const toggle = event.target.closest('[data-devlog-toggle]');
    if (toggle) {
      const entry = toggle.closest('[data-devlog-entry]');
      if (!entry) return;
      setExpanded(entry, toggle.getAttribute('aria-expanded') !== 'true');
      syncExpandAll();
      return;
    }
    const flip = event.target.closest('[data-devlog-flip]');
    if (flip) {
      const entry = flip.closest('[data-devlog-entry]');
      if (!entry) return;
      const stage = entry.querySelector('[data-devlog-stage]');
      const tech = entry.querySelector('[data-devlog-face="tech"]');
      const plain = entry.querySelector('[data-devlog-face="plain"]');
      if (!stage) return;
      const flipped = !stage.classList.contains('is-flipped');
      stage.classList.toggle('is-flipped', flipped);
      flip.setAttribute('aria-pressed', flipped ? 'true' : 'false');
      flip.textContent = flipped ? 'Technical ↻' : 'Plain English ↻';
      if (tech) tech.setAttribute('aria-hidden', flipped ? 'true' : 'false');
      if (plain) plain.setAttribute('aria-hidden', flipped ? 'false' : 'true');
      return;
    }
    const anchor = event.target.closest('.devlog-anchor');
    if (anchor) {
      const id = (anchor.getAttribute('href') || '').replace(/^#/, '');
      const entry = id ? document.getElementById(id) : null;
      if (entry && entry.hasAttribute('data-devlog-entry')) {
        setExpanded(entry, true);
        syncExpandAll();
      }
    }
  });

  if (search) {
    search.addEventListener('input', function () { applyFilters(false); });
  }
  window.addEventListener('hashchange', expandFromHash);

  if (!expandFromHash()) {
    let initialCategory = 'all';
    let initialTier = 'all';
    try {
      const params = new URLSearchParams(window.location.search);
      initialCategory = params.get('category') || 'all';
      initialTier = params.get('tier') || 'all';
    } catch (error) {
      initialCategory = 'all';
      initialTier = 'all';
    }
    const validCategory = buttons.some(function (button) {
      return button.getAttribute('data-devlog-filter') === initialCategory;
    });
    const validTier = tierButtons.some(function (button) {
      return button.getAttribute('data-devlog-tier-filter') === initialTier;
    });
    activeCategory = validCategory ? initialCategory : 'all';
    activeTier = validTier ? initialTier : 'all';
    applyFilters(false);
  }
})();

/* Member Memory feature page: a thin reading-progress bar, copy-link feedback,
   and a print button. The font-size buttons are handled by reader-controls.js;
   the photo lightbox by archive-plate.js. Everything here is CSP-safe. */
(function () {
  const page = document.querySelector('[data-memory-detail]');
  if (!page) return;

  const progress = page.querySelector('[data-reading-progress]');
  const article = page.querySelector('.memory-feature-prose') || page;
  let ticking = false;
  function updateProgress() {
    ticking = false;
    if (!progress) return;
    const rect = article.getBoundingClientRect();
    const viewport = window.innerHeight || document.documentElement.clientHeight || 1;
    const span = Math.max(rect.height - viewport * 0.55, 1);
    const done = Math.min(Math.max(-rect.top, 0) / span, 1);
    progress.style.width = (done * 100).toFixed(1) + '%';
  }
  function queueProgress() {
    if (ticking) return;
    ticking = true;
    window.requestAnimationFrame(updateProgress);
  }
  if (progress) {
    updateProgress();
    window.addEventListener('scroll', queueProgress, { passive: true });
    window.addEventListener('resize', queueProgress, { passive: true });
  }

  const share = page.querySelector('[data-memory-share]');
  const copyStatus = page.querySelector('[data-memory-copy-status]');
  if (share) {
    const originalLabel = share.textContent;
    let labelTimer = null;
    function announce(text) {
      if (copyStatus) copyStatus.textContent = text;
      share.textContent = text;
      window.clearTimeout(labelTimer);
      labelTimer = window.setTimeout(function () {
        share.textContent = originalLabel;
      }, 1800);
    }
    share.addEventListener('click', async function () {
      const url = window.location.href;
      let copied = false;
      try {
        if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
          await navigator.clipboard.writeText(url);
          copied = true;
        }
      } catch (error) {
        copied = false;
      }
      if (!copied) {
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
        } catch (error) {
          copied = false;
        }
      }
      announce(copied ? 'Copied' : 'Copy failed');
    });
  }

  const printButton = page.querySelector('[data-memory-print]');
  if (printButton) {
    printButton.addEventListener('click', function () {
      window.print();
    });
  }
})();

/* Mobile More sheet (<= 768px): bottom-sheet navigation with scroll lock. */
(function () {
  const sheet = document.querySelector('[data-more-sheet]');
  const scrim = document.querySelector('[data-more-sheet-scrim]');
  const trigger = document.querySelector('[data-more-sheet-toggle]');
  if (!sheet || !trigger) return;
  const closeButton = sheet.querySelector('[data-more-sheet-close]');
  const mq = window.matchMedia('(max-width: 768px)');
  let lastFocus = null;

  function closeHeaderPopovers() {
    document.querySelectorAll('[data-bell-menu]').forEach((menu) => { menu.hidden = true; });
    document.querySelectorAll('[data-bell-button]').forEach((button) => { button.setAttribute('aria-expanded', 'false'); });
    document.querySelectorAll('[data-profile-menu]').forEach((menu) => { menu.hidden = true; });
    document.querySelectorAll('[data-profile-toggle]').forEach((button) => { button.setAttribute('aria-expanded', 'false'); });
    document.querySelectorAll('[data-more-menu]').forEach((menu) => { menu.hidden = true; });
    document.querySelectorAll('[data-more-toggle]').forEach((button) => { button.setAttribute('aria-expanded', 'false'); });
  }

  function openSheet() {
    if (!mq.matches) return;
    closeHeaderPopovers();
    lastFocus = document.activeElement && document.activeElement !== document.body
      ? document.activeElement : trigger;
    sheet.classList.add('is-open');
    sheet.setAttribute('aria-hidden', 'false');
    if (scrim) scrim.classList.add('is-open');
    trigger.setAttribute('aria-expanded', 'true');
    document.documentElement.classList.add('sheet-open');
    document.body.classList.add('sheet-open');
    if (closeButton) closeButton.focus();
  }

  function closeSheet(restoreFocus) {
    const wasOpen = sheet.classList.contains('is-open');
    sheet.classList.remove('is-open');
    sheet.setAttribute('aria-hidden', 'true');
    if (scrim) scrim.classList.remove('is-open');
    trigger.setAttribute('aria-expanded', 'false');
    document.documentElement.classList.remove('sheet-open');
    document.body.classList.remove('sheet-open');
    if (wasOpen && restoreFocus !== false && lastFocus && typeof lastFocus.focus === 'function') {
      lastFocus.focus();
    }
  }

  trigger.addEventListener('click', function (event) {
    event.preventDefault();
    if (sheet.classList.contains('is-open')) closeSheet();
    else openSheet();
  });
  if (closeButton) closeButton.addEventListener('click', function () { closeSheet(); });
  if (scrim) scrim.addEventListener('click', function () { closeSheet(); });
  sheet.querySelectorAll('[data-more-sheet-link]').forEach((link) => {
    link.addEventListener('click', function () { closeSheet(false); });
  });
  document.addEventListener('keydown', function (event) {
    if (!sheet.classList.contains('is-open')) return;
    if (event.key === 'Escape') {
      event.preventDefault();
      closeSheet();
      return;
    }
    if (event.key !== 'Tab') return;
    var focusable = Array.prototype.slice.call(sheet.querySelectorAll(
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter(function (el) { return el.offsetParent !== null || el === document.activeElement; });
    if (!focusable.length) return;
    var first = focusable[0];
    var last = focusable[focusable.length - 1];
    if (event.shiftKey && (document.activeElement === first || !sheet.contains(document.activeElement))) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && (document.activeElement === last || !sheet.contains(document.activeElement))) {
      event.preventDefault();
      first.focus();
    }
  });
  const onChange = function (event) { if (!event.matches) closeSheet(false); };
  if (typeof mq.addEventListener === 'function') mq.addEventListener('change', onChange);
  else if (typeof mq.addListener === 'function') mq.addListener(onChange);
})();
