#!/usr/bin/env bash
# Audit of the lab agent setup: scans this checkout with a pinned harness-eval and
# refreshes report.txt beside this script. Needs uv (uvx) and network on first run.
# Run: projects/harness/config-audit/run.sh
set -euo pipefail

PIN="harness-eval==8.1.0"
here="$(cd "$(dirname "$0")" && pwd)"
root="$(cd "$here" && git rev-parse --show-toplevel)"
tmp="$(mktemp "$here/report.XXXXXX")"
trap 'rm -f "$tmp"' EXIT

export NO_COLOR=1
scanner() { uvx --from "$PIN" harness-eval "$@"; }

version="$(scanner --version)"

rc_auto=0
auto_out="$(scanner harness-autonomy "$root")" || rc_auto=$?
rc_sec=0
sec_out="$(scanner harness-security "$root")" || rc_sec=$?

{
  printf '%s\n\n' "$version"
  printf -- '--- harness-autonomy (exit code %s)\n%s\n\n' "$rc_auto" "$auto_out"
  printf -- '--- harness-security (exit code %s)\n%s\n' "$rc_sec" "$sec_out"
} > "$tmp"

if [ "$rc_auto" -gt 2 ] || [ "$rc_sec" -ne 0 ]; then
  echo "run.sh: no verdict (harness-autonomy exit $rc_auto, harness-security exit $rc_sec); report.txt left unchanged" >&2
  exit 1
fi

chmod 644 "$tmp"
mv "$tmp" "$here/report.txt"
