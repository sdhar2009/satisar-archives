#!/usr/bin/env bash
# Build the weekly panchang audit report and keep ONE open issue for it.
# Never creates a second open issue while one is open.
set -euo pipefail

LABEL="panchang-audit"
TITLE="Panchang audit: review needed"
EPHEMERIS="${RUNNER_TEMP:-/tmp}/panchang-report.md"
LIVE="${RUNNER_TEMP:-/tmp}/live-report.md"
BODY="${RUNNER_TEMP:-/tmp}/panchang-audit-issue.md"

ephemeris_outcome="${EPHEMERIS_OUTCOME:-unknown}"
live_outcome="${LIVE_OUTCOME:-unknown}"

needs_attention=0
if [ "$ephemeris_outcome" != "success" ] || [ "$live_outcome" != "success" ]; then
  needs_attention=1
fi
if [ -f "$EPHEMERIS" ] && grep -qE '^### (Hard mismatches|Borderline sunrise days)' "$EPHEMERIS"; then
  needs_attention=1
fi

if [ "$needs_attention" -eq 0 ]; then
  echo "Panchang monitor: all clear — no hard mismatch, no borderline sunrise, live checks passed."
  exit 0
fi

{
  echo "## Panchang audit — $(date -u +%Y-%m-%d)"
  echo
  echo "- Ephemeris cross-check (35 days): **${ephemeris_outcome}**"
  echo "- Live calendar smoke check: **${live_outcome}**"
  echo "- Run: ${RUN_URL:-see the Actions tab}"
  echo
  if [ -f "$EPHEMERIS" ]; then
    cat "$EPHEMERIS"
  else
    echo "_The ephemeris report was not written. Check the workflow log._"
  fi
  echo
  if [ -f "$LIVE" ]; then
    cat "$LIVE"
  else
    echo "_The live report was not written. Check the workflow log._"
  fi
  echo
  echo "---"
  echo "_Updated automatically by the weekly Panchang monitor. This issue is reused, never duplicated._"
} > "$BODY"

gh label create "$LABEL" \
  --color FBCA04 \
  --description "Automated Swiss Ephemeris and live calendar audit" 2>/dev/null || true

existing="$(gh issue list --label "$LABEL" --state open --limit 1 --json number --jq '.[0].number // empty')"

if [ -n "$existing" ]; then
  gh issue edit "$existing" --body-file "$BODY"
  echo "Updated open issue #$existing."
else
  gh issue create --title "$TITLE" --label "$LABEL" --body-file "$BODY"
  echo "Created a new panchang-audit issue."
fi
