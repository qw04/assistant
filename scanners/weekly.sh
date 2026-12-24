#!/usr/bin/env bash
# Fails if a package has a known weakness that a newer version fixes.
#   scanners/weekly.sh packages        the locked Python and npm packages
#   scanners/weekly.sh image <name>    everything inside a container image on this computer
set -euo pipefail
cd "$(dirname "$0")"

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

case "${1:-}" in
  packages)
    scan=(osv-scanner scan source --format json -r /repo)
    ;;
  image)
    docker save "${2:?name an image}" -o "$work/image.tar"
    chmod -R a+rX "$work"
    scan=(-v "$work:/scan:ro" osv-scanner
      scan image --format json --config /repo/scanners/images.toml --archive /scan/image.tar)
    ;;
  *)
    echo "Usage: scanners/weekly.sh packages, or scanners/weekly.sh image <name>" >&2
    exit 2
    ;;
esac

# It answers 0 for nothing found and 1 for something found. Docker answers 1 too when it can't start
# the scanner, so only a whole report counts as a scan that worked.
status=0
docker compose run --rm -T "${scan[@]}" > "$work/report.json" 2> "$work/log" || status=$?
if [ "$status" -gt 1 ] || grep -q "Error running vulnmatch" "$work/log" ||
  ! jq -e '.results | type == "array"' "$work/report.json" > /dev/null; then
  cat "$work/log" >&2
  echo "The scan did not work." >&2
  exit 2
fi

fixable=$(jq -r -f fixable.jq "$work/report.json")
if [ -n "$fixable" ]; then
  echo "$fixable"
  echo "docs/updates.md says what to do."
  exit 1
fi
echo "Nothing known that has a fix. Weaknesses known without one: $(jq '[.results[]?.packages[].vulnerabilities[].id] | unique | length' "$work/report.json")"
