#!/usr/bin/env python3
"""Build docs/devlog-standalone.html from data/devlog.json.

The output is one self-contained HTML file with inline CSS and JavaScript, so
it can be opened from disk or dropped into a portfolio site without any build
step, fonts, scripts, or network requests.
"""

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "devlog.json"
OUTPUT = ROOT / "docs" / "devlog-standalone.html"
PREFERRED_CATEGORIES = ["Infrastructure", "Frontend", "Backend", "Archive", "Architecture"]


def esc(value):
    return html.escape(str(value or ""), quote=True)


def ordered_categories(entries):
    found = []
    for entry in entries:
        category = entry.get("category")
        if category and category not in found:
            found.append(category)
    ordered = [category for category in PREFERRED_CATEGORIES if category in found]
    ordered += [category for category in found if category not in ordered]
    return ordered


def render_entries(entries):
    blocks = []
    for entry in entries:
        commits = ""
        if entry.get("commits"):
            chips = "".join(
                f'<code class="commit">{esc(commit)}</code>'
                for commit in entry["commits"]
            )
            commits = (
                '<div class="commits" aria-label="Commits">'
                '<span class="commits-label">Commits</span>'
                f"{chips}</div>"
            )
        blocks.append(
            f'<article class="entry" id="{esc(entry["id"])}" '
            f'data-entry data-category="{esc(entry["category"])}">'
            '<header class="entry-head">'
            '<div class="entry-meta">'
            f'<time class="date" datetime="{esc(entry["date"])}">{esc(entry["date"])}</time>'
            f'<span class="category">{esc(entry["category"])}</span>'
            "</div>"
            f'<h2>{esc(entry["title"])}</h2>'
            f'<a class="anchor" href="#{esc(entry["id"])}" '
            f'aria-label="Link to {esc(entry["title"])}">#</a>'
            "</header>"
            '<div class="entry-body">'
            '<section class="block trigger">'
            "<h3>What broke / Trigger</h3>"
            f'<p>{esc(entry["trigger"])}</p>'
            "</section>"
            '<section class="block fix">'
            "<h3>How it was fixed</h3>"
            f'<p>{esc(entry["fix"])}</p>'
            "</section>"
            f"{commits}"
            "</div>"
            "</article>"
        )
    return "\n".join(blocks)


def build_html(entries):
    categories = ordered_categories(entries)
    filters = ['<button type="button" class="filter is-active" data-filter="all" aria-pressed="true">All</button>']
    for category in categories:
        filters.append(
            f'<button type="button" class="filter" data-filter="{esc(category)}" '
            f'aria-pressed="false">{esc(category)}</button>'
        )
    filter_html = "\n".join(filters)
    entries_html = render_entries(entries)
    count = len(entries)
    return (
        PAGE.replace("__COUNT__", str(count))
        .replace("__ENTRY_LABEL__", "entry" if count == 1 else "entries")
        .replace("__FILTERS__", filter_html)
        .replace("__ENTRIES__", entries_html)
    )


PAGE = """<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Build Log · Satisar Archives</title>
  <meta name="description" content="Engineering notes from Satisar Archives: what broke, why, and how it was fixed." />
  <style>
    :root {
      --bg: #0d1410;
      --surface: #121b16;
      --surface-soft: #17231c;
      --line: rgba(226, 232, 220, 0.14);
      --ink: #eef1e8;
      --muted: #a7b3a8;
      --subtle: #7e8c82;
      --accent: #6fc39b;
      --accent-strong: #8ddbb4;
      --clay: #c98d63;
      --wash: rgba(201, 141, 99, 0.12);
      --shadow: 0 18px 44px rgba(0, 0, 0, 0.34);
      --sans: "Inter", system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      --serif: "Newsreader", Georgia, "Times New Roman", serif;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    html[data-theme="light"] {
      --bg: #f6f4ee;
      --surface: #fffdf8;
      --surface-soft: #f1eee5;
      --line: rgba(31, 35, 29, 0.14);
      --ink: #1d211c;
      --muted: #556156;
      --subtle: #6f7a70;
      --accent: #2f6f4f;
      --accent-strong: #1f5239;
      --clay: #9a4a20;
      --wash: rgba(154, 74, 32, 0.08);
      --shadow: 0 16px 36px rgba(31, 35, 29, 0.10);
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--sans);
      line-height: 1.6;
      -webkit-font-smoothing: antialiased;
    }
    .wrap { width: min(920px, calc(100% - 36px)); margin: 0 auto; padding: 42px 0 64px; }
    .top { display: flex; align-items: flex-start; justify-content: space-between; gap: 18px; margin-bottom: 26px; }
    .kicker { margin: 0 0 10px; color: var(--accent); font-size: 10.5px; font-weight: 750; letter-spacing: 0.12em; text-transform: uppercase; }
    h1 { margin: 0 0 12px; font-family: var(--serif); font-size: clamp(34px, 6vw, 58px); font-weight: 500; line-height: 1.04; letter-spacing: -0.03em; }
    h1 em { color: var(--accent); font-style: italic; }
    .lead { margin: 0 0 12px; max-width: 62ch; color: var(--muted); font-size: 15px; line-height: 1.7; }
    .meta { margin: 0; color: var(--subtle); font-size: 12px; font-weight: 600; }
    .meta strong { color: var(--ink); }
    .theme { flex: none; min-height: 38px; padding: 0 14px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--ink); font-family: inherit; font-size: 12px; font-weight: 650; cursor: pointer; }
    .theme:hover { border-color: var(--accent); }
    .filters { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 30px; }
    .filter { min-height: 36px; padding: 0 14px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--muted); font-family: inherit; font-size: 12.5px; font-weight: 650; cursor: pointer; transition: color 160ms ease, border-color 160ms ease, background 160ms ease; }
    .filter:hover { color: var(--ink); border-color: var(--accent); }
    .filter.is-active, .filter[aria-pressed="true"] { border-color: var(--accent); background: var(--accent); color: #fff; }
    .timeline { display: grid; gap: 18px; }
    .entry { position: relative; scroll-margin-top: 24px; padding: 24px 26px; border: 1px solid var(--line); border-radius: 20px; background: radial-gradient(ellipse at 100% 0, var(--wash), transparent 55%), var(--surface); transition: border-color 160ms ease, box-shadow 160ms ease; }
    .entry:hover { border-color: color-mix(in srgb, var(--clay) 42%, var(--line)); }
    .entry:target { border-color: var(--accent); box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 28%, transparent); }
    .entry-head { position: relative; padding-right: 34px; }
    .entry-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin: 0 0 10px; }
    .date { color: var(--accent-strong); font-size: 11.5px; font-weight: 750; font-variant-numeric: tabular-nums; letter-spacing: 0.02em; }
    .category { display: inline-flex; align-items: center; padding: 3px 9px; border: 1px solid color-mix(in srgb, var(--accent) 34%, var(--line)); border-radius: 999px; color: var(--accent); font-size: 9.5px; font-weight: 750; letter-spacing: 0.09em; text-transform: uppercase; }
    .entry h2 { margin: 0; font-family: var(--serif); font-size: clamp(21px, 3vw, 28px); font-weight: 560; line-height: 1.18; letter-spacing: -0.02em; }
    .anchor { position: absolute; top: 0; right: 0; display: grid; place-items: center; width: 30px; height: 30px; border: 1px solid transparent; border-radius: 9px; color: var(--subtle); font-size: 14px; font-weight: 700; text-decoration: none; transition: color 160ms ease, border-color 160ms ease, background 160ms ease; }
    .anchor:hover, .anchor:focus-visible { border-color: var(--line); background: var(--surface-soft); color: var(--accent); }
    .entry-body { display: grid; gap: 14px; margin-top: 18px; padding-top: 18px; border-top: 1px solid var(--line); }
    .block h3 { margin: 0 0 6px; color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .block p { margin: 0; max-width: 76ch; color: var(--ink); font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
    .trigger p { color: var(--muted); }
    .commits { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 2px; }
    .commits-label { margin-right: 2px; color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .commit { padding: 4px 8px; border: 1px solid var(--line); border-radius: 7px; background: var(--surface-soft); color: var(--muted); font-family: var(--mono); font-size: 11px; line-height: 1.2; }
    .empty { margin: 10px 0 0; padding: 24px 18px; border: 1px solid var(--line); border-radius: 16px; background: var(--surface-soft); color: var(--muted); font-size: 13px; }
    .foot { margin: 38px 0 0; padding-top: 18px; border-top: 1px solid var(--line); color: var(--subtle); font-size: 11.5px; }
    [hidden] { display: none !important; }
    @media (max-width: 640px) {
      .wrap { width: min(100% - 28px, 920px); padding: 24px 0 44px; }
      .top { gap: 12px; }
      .filters { flex-wrap: nowrap; overflow-x: auto; padding: 2px 16px 4px 1px; scrollbar-width: none; }
      .filters::-webkit-scrollbar { display: none; }
      .filter { flex: 0 0 auto; }
      .entry { padding: 18px 16px; border-radius: 16px; }
      .entry-head { padding-right: 30px; }
      .block p { font-size: 13.5px; line-height: 1.65; }
    }
  </style>
</head>
<body>
  <main class="wrap" data-devlog>
    <div class="top">
      <div>
        <p class="kicker">✳ Engineering notes</p>
        <h1>Build <em>Log.</em></h1>
        <p class="lead">Challenges and decisions behind Satisar Archives. Each entry records what broke, the root cause, and the fix that shipped.</p>
        <p class="meta"><strong>__COUNT__</strong> __ENTRY_LABEL__ · newest first</p>
      </div>
      <button type="button" class="theme" data-theme-toggle aria-label="Switch to light mode">Light</button>
    </div>

    <nav class="filters" aria-label="Filter build log entries">
      __FILTERS__
    </nav>

    <div class="timeline">
      __ENTRIES__
    </div>

    <p class="empty" data-empty hidden>No entries in this category yet.</p>

    <p class="foot">Satisar Archives · Memory · Place · Culture</p>
  </main>
  <script>
    (function () {
      var root = document.documentElement;
      var toggle = document.querySelector("[data-theme-toggle]");
      function setTheme(theme) {
        root.setAttribute("data-theme", theme);
        if (toggle) {
          toggle.textContent = theme === "dark" ? "Light" : "Dark";
          toggle.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
        }
      }
      var saved = "dark";
      try { saved = localStorage.getItem("satisar-devlog-theme") || "dark"; } catch (error) {}
      setTheme(saved === "light" ? "light" : "dark");
      if (toggle) {
        toggle.addEventListener("click", function () {
          var next = root.getAttribute("data-theme") === "light" ? "dark" : "light";
          setTheme(next);
          try { localStorage.setItem("satisar-devlog-theme", next); } catch (error) {}
        });
      }

      var page = document.querySelector("[data-devlog]");
      var buttons = Array.prototype.slice.call(document.querySelectorAll("[data-filter]"));
      var entries = Array.prototype.slice.call(document.querySelectorAll("[data-entry]"));
      var empty = document.querySelector("[data-empty]");
      function applyFilter(key) {
        var visible = 0;
        entries.forEach(function (entry) {
          var show = key === "all" || entry.getAttribute("data-category") === key;
          entry.hidden = !show;
          if (show) visible += 1;
        });
        buttons.forEach(function (button) {
          var active = button.getAttribute("data-filter") === key;
          button.classList.toggle("is-active", active);
          button.setAttribute("aria-pressed", active ? "true" : "false");
        });
        if (empty) empty.hidden = visible > 0;
      }
      if (page) {
        page.addEventListener("click", function (event) {
          var button = event.target.closest("[data-filter]");
          if (!button) return;
          applyFilter(button.getAttribute("data-filter") || "all");
        });
      }
      var hash = (window.location.hash || "").replace(/^#/, "");
      if (hash && document.getElementById(decodeURIComponent(hash))) {
        applyFilter("all");
      } else {
        applyFilter("all");
      }
    })();
  </script>
</body>
</html>
"""


def main():
    entries = json.loads(SOURCE.read_text(encoding="utf-8"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(build_html(entries), encoding="utf-8")
    print(f"Wrote {OUTPUT} with {len(entries)} entries")


if __name__ == "__main__":
    main()
