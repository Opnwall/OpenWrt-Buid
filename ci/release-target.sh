#!/usr/bin/env bash
# A later commit can change another workflow while this build is running.
# Only tag the new main tip if all inputs of this build are identical.
set -euo pipefail
project=${1:?project}
workflow=${2:?workflow}
notes=${3:?release notes}
test -s "$notes"
target=${GITHUB_SHA:?}
if [[ ${GITHUB_REF:?} == refs/heads/main ]]; then
  git -c credential.helper= -c 'credential.helper=!gh auth git-credential' \
    fetch --no-tags --depth=1 origin refs/heads/main
  target=$(git rev-parse --verify 'FETCH_HEAD^{commit}')
  if [[ $target != "$GITHUB_SHA" ]]; then
    if ! git diff --quiet "$GITHUB_SHA" "$target" -- \
      "projects/$project" ci ".github/workflows/build-$workflow.yml"; then
      echo "::error::Build inputs changed on main. Kept artifacts without publishing stale firmware."
      exit 1
    fi
  fi
fi
printf '\n\n构建配置提交 [%s](%s/%s/commit/%s) · [Actions #%s](%s/%s/actions/runs/%s)\n' \
  "$GITHUB_SHA" "$GITHUB_SERVER_URL" "$GITHUB_REPOSITORY" "$GITHUB_SHA" \
  "$GITHUB_RUN_ID" "$GITHUB_SERVER_URL" "$GITHUB_REPOSITORY" "$GITHUB_RUN_ID" >> "$notes"
echo "Release target $target (built from $GITHUB_SHA)"
echo "target=$target" >> "$GITHUB_OUTPUT"
