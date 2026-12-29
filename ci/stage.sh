#!/usr/bin/env bash
# Keep the original root-relative paths for scripts, actions/cache and upload-artifact.
set -euo pipefail
cd "${GITHUB_WORKSPACE:?}"
case "${1:-}" in
  Gemtek-Build|ZWRT-Build|Tyfza1-Build|BE6500-Build|AN7581-Build) ;;
  *) echo 'Unknown project' >&2; exit 2 ;;
esac
for path in "projects/$1/"*; do
  [[ -d "$path" ]] || continue
  dest=${path##*/}
  [[ ! -e "$dest" ]] || { echo "Path conflict: $dest" >&2; exit 1; }
  cp -a "$path" "$dest"
done
test -d scripts
