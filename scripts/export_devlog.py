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


def search_text(entry):
    parts = [
        entry.get("date", ""),
        entry.get("title", ""),
        entry.get("category", ""),
        " ".join(entry.get("commits") or []),
        entry.get("trigger", ""),
        entry.get("fix", ""),
        entry.get("plain_trigger", ""),
        entry.get("plain_fix", ""),
    ]
    return " ".join(parts).lower()


def render_entries(entries):
    blocks = []
    for index, entry in enumerate(entries):
        tier = entry.get("tier", "standard")
        tier_pill = ""
        if tier in ("major", "moderate"):
            tier_pill = f'<span class="devlog-tier-pill" data-tier-pill>{esc(tier.upper())}</span>'
        commits = ""
        if entry.get("commits"):
            chips = "".join(
                f'<code class="devlog-commit">{esc(commit)}</code>'
                for commit in entry["commits"]
            )
            commits = (
                '<div class="devlog-commits" aria-label="Commits">'
                '<span class="devlog-commits-label">Commits</span>'
                f"{chips}</div>"
            )
        expanded = index == 0
        body_hidden = "" if expanded else " hidden"
        blocks.append(
            f'<article class="devlog-entry" id="{esc(entry["id"])}" '
            f'data-devlog-entry data-devlog-category="{esc(entry["category"])}" '
            f'data-tier="{esc(tier)}" '
            f'data-search="{esc(search_text(entry))}">'
            '<header class="devlog-entry-head">'
            '<h2 class="devlog-entry-title">'
            '<button type="button" class="devlog-toggle" data-devlog-toggle '
            f'aria-expanded="{"true" if expanded else "false"}" '
            f'aria-controls="devlog-body-{esc(entry["id"])}">'
            '<span class="devlog-entry-meta">'
            f'<time class="devlog-date" datetime="{esc(entry["date"])}">{esc(entry["date"])}</time>'
            f'<span class="devlog-category">{esc(entry["category"])}</span>'
            f"{tier_pill}"
            "</span>"
            f'<span class="devlog-title-text">{esc(entry["title"])}</span>'
            '<span class="devlog-chevron" aria-hidden="true">⌄</span>'
            "</button>"
            "</h2>"
            f'<a class="devlog-anchor" href="#{esc(entry["id"])}" '
            f'aria-label="Link to {esc(entry["title"])}">#</a>'
            "</header>"
            f'<div class="devlog-entry-body" id="devlog-body-{esc(entry["id"])}" data-devlog-body{body_hidden}>'
            '<div class="devlog-flip-row">'
            '<button type="button" class="devlog-flip" data-devlog-flip aria-pressed="false" '
            'aria-label="Flip between Technical and Plain English">Plain English ↻</button>'
            "</div>"
            '<div class="devlog-flip-wrap">'
            '<div class="devlog-stage" data-devlog-stage>'
            '<div class="devlog-face devlog-face--tech" data-devlog-face="tech" aria-hidden="false">'
            '<section class="devlog-block devlog-trigger">'
            "<h3>What broke / Trigger</h3>"
            f'<p>{esc(entry.get("trigger", ""))}</p>'
            "</section>"
            '<section class="devlog-block devlog-fix">'
            "<h3>How it was fixed</h3>"
            f'<p>{esc(entry.get("fix", ""))}</p>'
            "</section>"
            f"{commits}"
            "</div>"
            '<div class="devlog-face devlog-face--plain" data-devlog-face="plain" aria-hidden="true">'
            '<span class="devlog-plain-badge">Plain English</span>'
            '<section class="devlog-block devlog-plain-trigger">'
            "<h3>What happened</h3>"
            f'<p>{esc(entry.get("plain_trigger", ""))}</p>'
            "</section>"
            '<section class="devlog-block devlog-plain-fix">'
            "<h3>What changed</h3>"
            f'<p>{esc(entry.get("plain_fix", ""))}</p>'
            "</section>"
            "</div>"
            "</div>"
            "</div>"
            "</div>"
            "</article>"
        )
    return "\n".join(blocks)


def build_html(entries):
    categories = ordered_categories(entries)
    filters = ['<button type="button" class="devlog-filter is-active" data-devlog-filter="all" aria-pressed="true">All</button>']
    for category in categories:
        filters.append(
            f'<button type="button" class="devlog-filter" data-devlog-filter="{esc(category)}" '
            f'aria-pressed="false">{esc(category)}</button>'
        )
    filter_html = "\n".join(filters)
    tier_counts = {
        tier: sum(1 for entry in entries if entry.get("tier") == tier)
        for tier in ("major", "moderate", "standard")
    }
    tier_filters = [
        '<button type="button" class="devlog-tier-filter is-active" '
        'data-devlog-tier-filter="all" aria-pressed="true">All impact '
        f'<span class="devlog-tier-count">{len(entries)}</span></button>'
    ]
    for key, label, dot in (
        ("major", "Major", "is-major"),
        ("moderate", "Moderate", "is-moderate"),
        ("standard", "Standard", "is-standard"),
    ):
        tier_filters.append(
            f'<button type="button" class="devlog-tier-filter" '
            f'data-devlog-tier-filter="{key}" aria-pressed="false">'
            f'<span class="devlog-tier-dot {dot}" aria-hidden="true"></span>'
            f'{label} <span class="devlog-tier-count">{tier_counts[key]}</span></button>'
        )
    tier_filter_html = "\n".join(tier_filters)
    entries_html = render_entries(entries)
    count = len(entries)
    return (
        PAGE.replace("__COUNT__", str(count))
        .replace("__ENTRY_LABEL__", "entry" if count == 1 else "entries")
        .replace("__FILTERS__", filter_html)
        .replace("__TIER_FILTERS__", tier_filter_html)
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
      --on-accent: #06251b;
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
      --on-accent: #ffffff;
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
    .expand-all { display: inline-flex; align-items: center; justify-content: center; flex: none; min-height: 42px; padding: 0 16px; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); color: var(--muted); font: inherit; font-size: 12px; font-weight: 700; line-height: 1; cursor: pointer; }
    .expand-all:hover { border-color: var(--accent); color: var(--accent); }
    .tools { margin: 0 0 16px; }
    .toolbar-row { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 18px; min-width: 0; max-width: 100%; }
    .search-wrap { flex: 1 1 320px; min-width: 0; max-width: 520px; }
    .search-label { display: block; margin: 0 0 6px; color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .search { display: block; width: 100%; min-height: 42px; padding: 0 14px; border: 1px solid var(--line); border-radius: 12px; background: var(--surface); color: var(--ink); font: inherit; font-size: 13.5px; }
    .search::placeholder { color: var(--subtle); }
    .search:focus-visible { outline: none; border-color: var(--accent); box-shadow: 0 0 0 3px color-mix(in srgb, var(--accent) 22%, transparent); }
    .count { display: inline-flex; align-items: center; min-height: 42px; margin: 0; color: var(--subtle); font-size: 12px; font-weight: 600; line-height: 1; font-variant-numeric: tabular-nums; white-space: nowrap; }
    .devlog-filter-panel { margin: 0 0 26px; }
    .filters { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 12px; }
    .devlog-filter { min-height: 36px; padding: 0 14px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--muted); font-family: inherit; font-size: 12.5px; font-weight: 650; cursor: pointer; transition: color 160ms ease, border-color 160ms ease, background 160ms ease; }
    .devlog-filter:hover { color: var(--ink); border-color: var(--accent); }
    .devlog-filter.is-active, .devlog-filter[aria-pressed="true"] { border-color: var(--accent); background: var(--accent); color: var(--on-accent); }
    .devlog-weight-row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; min-width: 0; max-width: 100%; }
    .devlog-weight-label { color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .devlog-tier-filters { display: flex; flex-wrap: wrap; gap: 6px; min-width: 0; max-width: 100%; }
    .devlog-tier-filter { display: inline-flex; align-items: center; gap: 6px; min-height: 32px; max-width: 100%; padding: 0 11px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--muted); font-family: inherit; font-size: 11.5px; font-weight: 650; cursor: pointer; transition: color 160ms ease, border-color 160ms ease, background 160ms ease, box-shadow 160ms ease; }
    .devlog-tier-filter:hover { color: var(--ink); border-color: var(--accent); }
    .devlog-tier-filter.is-active, .devlog-tier-filter[aria-pressed="true"] { border-color: color-mix(in srgb, var(--accent) 48%, var(--line)); background: var(--surface-soft); color: var(--ink); box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 28%, transparent); }
    .devlog-tier-dot { display: inline-block; width: 7px; height: 7px; flex: none; border-radius: 50%; background: var(--subtle); }
    .devlog-tier-dot.is-major { background: #c81e1e; box-shadow: 0 0 0 2px color-mix(in srgb, #c81e1e 22%, transparent); }
    .devlog-tier-dot.is-moderate { background: #b07a2d; box-shadow: 0 0 0 2px color-mix(in srgb, #b07a2d 22%, transparent); }
    .devlog-tier-dot.is-standard { background: #6f8f78; box-shadow: 0 0 0 2px color-mix(in srgb, #6f8f78 22%, transparent); }
    [data-theme="dark"] .devlog-tier-dot.is-major { background: #ef4444; }
    [data-theme="dark"] .devlog-tier-dot.is-moderate { background: #d9a64e; }
    [data-theme="dark"] .devlog-tier-dot.is-standard { background: #8fc8a8; }
    .devlog-tier-count { color: var(--subtle); font-size: 10.5px; font-weight: 700; font-variant-numeric: tabular-nums; }
    .timeline { display: grid; gap: 18px; }
    .devlog-entry { position: relative; scroll-margin-top: 24px; padding: 24px 26px; border: 1px solid var(--line); border-radius: 20px; background: radial-gradient(ellipse at 100% 0, var(--wash), transparent 55%), var(--surface); transition: border-color 160ms ease, box-shadow 160ms ease; }
    .devlog-entry:hover { border-color: color-mix(in srgb, var(--clay) 42%, var(--line)); }
    .devlog-entry[data-tier="moderate"] { --devlog-tier-accent: #8a5a16; --devlog-tier-ink: #6f4510; --devlog-tier-tint: #b07a2d; border-left: 3px solid var(--devlog-tier-accent); }
    [data-theme="dark"] .devlog-entry[data-tier="moderate"] { --devlog-tier-accent: #d9a64e; --devlog-tier-ink: #edd09a; --devlog-tier-tint: #d9a64e; }
    .devlog-entry[data-tier="major"] { --devlog-tier-accent: #c81e1e; --devlog-tier-ink: #991b1b; --devlog-tier-tint: #dc2626; border-left: 3px solid var(--devlog-tier-accent); }
    [data-theme="dark"] .devlog-entry[data-tier="major"] { --devlog-tier-accent: #ef4444; --devlog-tier-ink: #fca5a5; --devlog-tier-tint: #ef4444; }
    .devlog-entry[data-tier="moderate"]:hover, .devlog-entry[data-tier="moderate"]:focus-within,
    .devlog-entry[data-tier="major"]:hover, .devlog-entry[data-tier="major"]:focus-within { border-color: color-mix(in srgb, var(--devlog-tier-tint) 38%, var(--line)); border-left-color: var(--devlog-tier-accent); }
    .devlog-entry:target { border-color: var(--accent); box-shadow: 0 0 0 2px color-mix(in srgb, var(--accent) 28%, transparent); }
    .devlog-entry-head { position: relative; padding-right: 36px; }
    .devlog-entry-title { margin: 0; font-family: var(--serif); font-size: clamp(21px, 3vw, 28px); font-weight: 560; line-height: 1.18; letter-spacing: -0.02em; }
    .devlog-toggle { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px 14px; width: 100%; padding: 0; border: 0; background: none; color: inherit; font: inherit; text-align: left; cursor: pointer; }
    .devlog-toggle:focus-visible { outline: 2px solid var(--accent); outline-offset: 5px; border-radius: 6px; }
    .devlog-entry-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin: 0 0 10px; grid-column: 1 / -1; }
    .devlog-title-text { min-width: 0; overflow-wrap: anywhere; }
    .devlog-chevron { align-self: center; color: var(--subtle); font-size: 18px; line-height: 1; transition: transform 180ms ease, color 160ms ease; }
    .devlog-toggle[aria-expanded="false"] .devlog-chevron { transform: rotate(-90deg); }
    .devlog-toggle:hover .devlog-chevron, .devlog-toggle:focus-visible .devlog-chevron { color: var(--accent); }
    .devlog-date { color: var(--accent-strong); font-size: 11.5px; font-weight: 750; font-variant-numeric: tabular-nums; letter-spacing: 0.02em; }
    .devlog-category { display: inline-flex; align-items: center; padding: 3px 9px; border: 1px solid color-mix(in srgb, var(--accent) 34%, var(--line)); border-radius: 999px; color: var(--accent); font-size: 9.5px; font-weight: 750; letter-spacing: 0.09em; text-transform: uppercase; }
    .devlog-tier-pill { display: inline-flex; align-items: center; padding: 3px 9px; border: 1px solid color-mix(in srgb, var(--devlog-tier-accent) 44%, var(--line)); border-radius: 999px; background: color-mix(in srgb, var(--devlog-tier-accent) 10%, var(--surface)); color: var(--devlog-tier-ink); font-size: 9px; font-weight: 750; letter-spacing: 0.09em; line-height: 1.3; text-transform: uppercase; }
    .devlog-anchor { position: absolute; top: 0; right: 0; display: grid; place-items: center; width: 30px; height: 30px; border: 1px solid transparent; border-radius: 9px; color: var(--subtle); font-size: 14px; font-weight: 700; text-decoration: none; transition: color 160ms ease, border-color 160ms ease, background 160ms ease; }
    .devlog-anchor:hover, .devlog-anchor:focus-visible { border-color: var(--line); background: var(--surface-soft); color: var(--accent); }
    .devlog-entry-body { margin: 18px 0 0; padding: 18px 0 0; border-top: 1px solid var(--line); }
    .devlog-flip-row { display: flex; justify-content: flex-end; margin: 0 0 12px; }
    .devlog-flip { display: inline-flex; align-items: center; gap: 7px; min-height: 36px; padding: 0 14px; border: 1px solid color-mix(in srgb, var(--accent) 36%, var(--line)); border-radius: 999px; background: var(--surface-soft); color: var(--accent-strong); font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; transition: color 160ms ease, border-color 160ms ease, background 160ms ease; }
    .devlog-flip:hover { border-color: var(--accent); background: var(--surface); color: var(--ink); }
    .devlog-flip:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
    .devlog-flip-wrap { perspective: 1400px; }
    .devlog-stage { display: grid; transform-style: preserve-3d; transition: transform 420ms cubic-bezier(.22, .7, .25, 1); }
    .devlog-stage.is-flipped { transform: rotateY(180deg); }
    .devlog-face { grid-area: 1 / 1; display: grid; gap: 14px; align-content: start; backface-visibility: hidden; -webkit-backface-visibility: hidden; }
    .devlog-face--plain { transform: rotateY(180deg); }
    .devlog-plain-badge { justify-self: start; display: inline-flex; padding: 4px 9px; border: 1px solid color-mix(in srgb, var(--accent) 34%, var(--line)); border-radius: 999px; background: var(--surface-soft); color: var(--accent); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .devlog-block h3 { margin: 0 0 6px; color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .devlog-block p { margin: 0; max-width: 76ch; color: var(--ink); font-size: 14px; line-height: 1.7; overflow-wrap: anywhere; }
    .devlog-trigger p, .devlog-plain-trigger p { color: var(--muted); }
    .devlog-commits { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; margin-top: 2px; }
    .devlog-commits-label { margin-right: 2px; color: var(--subtle); font-size: 9.5px; font-weight: 750; letter-spacing: 0.11em; text-transform: uppercase; }
    .devlog-commit { padding: 4px 8px; border: 1px solid var(--line); border-radius: 7px; background: var(--surface-soft); color: var(--muted); font-family: var(--mono); font-size: 11px; line-height: 1.2; }
    .devlog-empty { margin: 10px 0 0; padding: 24px 18px; border: 1px solid var(--line); border-radius: 16px; background: var(--surface-soft); color: var(--muted); font-size: 13px; }
    .devlog-empty p { margin: 0; }
    .devlog-reset { margin: 12px 0 0; min-height: 36px; padding: 0 14px; border: 1px solid var(--line); border-radius: 999px; background: var(--surface); color: var(--ink); font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; }
    .devlog-reset:hover { border-color: var(--accent); }
    .foot { margin: 38px 0 0; padding-top: 18px; border-top: 1px solid var(--line); color: var(--subtle); font-size: 11.5px; }
    [hidden] { display: none !important; }
    @media (max-width: 640px) {
      .wrap { width: min(100% - 28px, 920px); padding: 24px 0 44px; }
      .top { gap: 12px; }
      .toolbar-row { gap: 8px 12px; }
      .search-wrap { flex: 1 1 100%; max-width: none; }
      .devlog-weight-row { gap: 8px; }
      .devlog-tier-filter { min-height: 34px; }
      .filters { flex-wrap: nowrap; overflow-x: auto; padding: 2px 16px 4px 1px; scrollbar-width: none; }
      .filters::-webkit-scrollbar { display: none; }
      .devlog-filter { flex: 0 0 auto; }
      .devlog-entry { padding: 18px 16px; border-radius: 16px; }
      .devlog-entry-head { padding-right: 30px; }
      .devlog-entry-title { font-size: clamp(20px, 5.6vw, 26px); }
      .devlog-block p { font-size: 13.5px; line-height: 1.65; }
    }
    @media (prefers-reduced-motion: reduce) {
      .devlog-stage { transition: none; transform-style: flat; transform: none !important; }
      .devlog-face { transition: opacity 160ms ease; }
      .devlog-face--plain { transform: none; opacity: 0; visibility: hidden; }
      .devlog-stage.is-flipped .devlog-face--tech { opacity: 0; visibility: hidden; }
      .devlog-stage.is-flipped .devlog-face--plain { opacity: 1; visibility: visible; }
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

    <div class="tools">
      <label class="search-label" for="devlog-search">Search the build log</label>
      <div class="toolbar-row">
        <div class="search-wrap">
          <input id="devlog-search" class="search" type="search" data-devlog-search
                 placeholder="Search by date, title, bug, or plain English..."
                 autocomplete="off" spellcheck="false" />
        </div>
        <p class="count" data-devlog-count aria-live="polite">Showing __COUNT__ of __COUNT__ entries</p>
        <button type="button" class="expand-all" data-devlog-expand-all aria-pressed="false">Expand all</button>
      </div>
    </div>

    <div class="devlog-filter-panel">
      <nav class="filters" aria-label="Filter build log entries">
        __FILTERS__
      </nav>
      <div class="devlog-weight-row" aria-label="Filter by engineering weight">
        <span class="devlog-weight-label" id="devlog-weight-label">Weight</span>
        <div class="devlog-tier-filters" role="group" aria-labelledby="devlog-weight-label">
          __TIER_FILTERS__
        </div>
      </div>
    </div>

    <div class="timeline">
      __ENTRIES__
    </div>

    <div class="devlog-empty" data-devlog-empty hidden>
      <p>No entries match these filters yet.</p>
      <button type="button" class="devlog-reset" data-devlog-reset>Reset filters</button>
    </div>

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
      if (!page) return;
      var search = page.querySelector("[data-devlog-search]");
      var count = page.querySelector("[data-devlog-count]");
      var empty = page.querySelector("[data-devlog-empty]");
      var reset = page.querySelector("[data-devlog-reset]");
      var expandAll = page.querySelector("[data-devlog-expand-all]");
      var buttons = Array.prototype.slice.call(page.querySelectorAll("[data-devlog-filter]"));
      var tierButtons = Array.prototype.slice.call(page.querySelectorAll("[data-devlog-tier-filter]"));
      var entries = Array.prototype.slice.call(page.querySelectorAll("[data-devlog-entry]"));
      var activeCategory = "all";
      var activeTier = "all";

      function applyFilters(updateUrl) {
        var query = (search && search.value ? search.value : "").trim().toLowerCase();
        var terms = query.split(/\\s+/).filter(Boolean);
        var visible = 0;
        entries.forEach(function (entry) {
          var categoryMatch = activeCategory === "all" || entry.getAttribute("data-devlog-category") === activeCategory;
          var tierMatch = activeTier === "all" || entry.getAttribute("data-tier") === activeTier;
          var haystack = entry.getAttribute("data-search") || "";
          var searchMatch = terms.every(function (term) { return haystack.indexOf(term) !== -1; });
          var show = categoryMatch && tierMatch && searchMatch;
          entry.hidden = !show;
          if (show) visible += 1;
        });
        buttons.forEach(function (button) {
          var active = button.getAttribute("data-devlog-filter") === activeCategory;
          button.classList.toggle("is-active", active);
          button.setAttribute("aria-pressed", active ? "true" : "false");
        });
        tierButtons.forEach(function (button) {
          var active = button.getAttribute("data-devlog-tier-filter") === activeTier;
          button.classList.toggle("is-active", active);
          button.setAttribute("aria-pressed", active ? "true" : "false");
        });
        if (count) count.textContent = "Showing " + visible + " of " + entries.length + " entries";
        if (empty) empty.hidden = visible > 0;
        syncExpandAll();
        if (updateUrl) {
          var base = window.location.pathname;
          var params = [];
          if (activeCategory !== "all") params.push("category=" + encodeURIComponent(activeCategory));
          if (activeTier !== "all") params.push("tier=" + encodeURIComponent(activeTier));
          var next = base + (params.length ? "?" + params.join("&") : "");
          if (window.location.pathname + window.location.search !== next) {
            window.history.replaceState(null, "", next + window.location.hash);
          }
        }
      }

      function setExpanded(entry, expanded) {
        var button = entry.querySelector("[data-devlog-toggle]");
        var body = entry.querySelector("[data-devlog-body]");
        if (!button || !body) return;
        button.setAttribute("aria-expanded", expanded ? "true" : "false");
        body.hidden = !expanded;
      }

      function visibleEntries() {
        return entries.filter(function (entry) { return !entry.hidden; });
      }

      function allVisibleExpanded() {
        var visible = visibleEntries();
        return visible.length > 0 && visible.every(function (entry) {
          var button = entry.querySelector("[data-devlog-toggle]");
          return button && button.getAttribute("aria-expanded") === "true";
        });
      }

      function syncExpandAll() {
        if (!expandAll) return;
        var expanded = allVisibleExpanded();
        expandAll.textContent = expanded ? "Collapse all" : "Expand all";
        expandAll.setAttribute("aria-pressed", expanded ? "true" : "false");
      }

      function expandFromHash() {
        var hash = (window.location.hash || "").replace(/^#/, "");
        if (!hash) return false;
        var target = null;
        try { target = document.getElementById(decodeURIComponent(hash)); } catch (error) { target = document.getElementById(hash); }
        if (!target || !target.hasAttribute("data-devlog-entry")) return false;
        activeCategory = "all";
        activeTier = "all";
        if (search) search.value = "";
        applyFilters(false);
        target.hidden = false;
        setExpanded(target, true);
        syncExpandAll();
        window.requestAnimationFrame(function () {
          target.scrollIntoView({ behavior: "smooth", block: "start" });
        });
        return true;
      }

      page.addEventListener("click", function (event) {
        var filterButton = event.target.closest("[data-devlog-filter]");
        if (filterButton) {
          activeCategory = filterButton.getAttribute("data-devlog-filter") || "all";
          applyFilters(true);
          return;
        }
        var tierButton = event.target.closest("[data-devlog-tier-filter]");
        if (tierButton) {
          activeTier = tierButton.getAttribute("data-devlog-tier-filter") || "all";
          applyFilters(true);
          return;
        }
        if (reset && event.target.closest("[data-devlog-reset]")) {
          activeCategory = "all";
          activeTier = "all";
          if (search) search.value = "";
          applyFilters(true);
          return;
        }
        if (expandAll && event.target.closest("[data-devlog-expand-all]")) {
          var open = !allVisibleExpanded();
          visibleEntries().forEach(function (entry) { setExpanded(entry, open); });
          syncExpandAll();
          return;
        }
        var expandButton = event.target.closest("[data-devlog-toggle]");
        if (expandButton) {
          var entry = expandButton.closest("[data-devlog-entry]");
          if (!entry) return;
          setExpanded(entry, expandButton.getAttribute("aria-expanded") !== "true");
          syncExpandAll();
          return;
        }
        var flip = event.target.closest("[data-devlog-flip]");
        if (flip) {
          var flipEntry = flip.closest("[data-devlog-entry]");
          if (!flipEntry) return;
          var stage = flipEntry.querySelector("[data-devlog-stage]");
          var tech = flipEntry.querySelector('[data-devlog-face="tech"]');
          var plain = flipEntry.querySelector('[data-devlog-face="plain"]');
          if (!stage) return;
          var flipped = !stage.classList.contains("is-flipped");
          stage.classList.toggle("is-flipped", flipped);
          flip.setAttribute("aria-pressed", flipped ? "true" : "false");
          flip.textContent = flipped ? "Technical ↻" : "Plain English ↻";
          if (tech) tech.setAttribute("aria-hidden", flipped ? "true" : "false");
          if (plain) plain.setAttribute("aria-hidden", flipped ? "false" : "true");
          return;
        }
        var anchor = event.target.closest(".devlog-anchor");
        if (anchor) {
          var id = (anchor.getAttribute("href") || "").replace(/^#/, "");
          var anchorEntry = id ? document.getElementById(id) : null;
          if (anchorEntry && anchorEntry.hasAttribute("data-devlog-entry")) {
            setExpanded(anchorEntry, true);
            syncExpandAll();
          }
        }
      });

      if (search) {
        search.addEventListener("input", function () { applyFilters(false); });
      }
      window.addEventListener("hashchange", expandFromHash);

      if (!expandFromHash()) {
        var initialCategory = "all";
        var initialTier = "all";
        try {
          var params = new URLSearchParams(window.location.search);
          initialCategory = params.get("category") || "all";
          initialTier = params.get("tier") || "all";
        } catch (error) {
          initialCategory = "all";
          initialTier = "all";
        }
        var validCategory = buttons.some(function (button) {
          return button.getAttribute("data-devlog-filter") === initialCategory;
        });
        var validTier = tierButtons.some(function (button) {
          return button.getAttribute("data-devlog-tier-filter") === initialTier;
        });
        activeCategory = validCategory ? initialCategory : "all";
        activeTier = validTier ? initialTier : "all";
        applyFilters(false);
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
