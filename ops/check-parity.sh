#!/usr/bin/env bash
#
# Does CI run the same stack the developer runs?
#
# The point of CI here is to prove something about the stack that ships. That
# only holds while the two agree, and they are written in two places that
# nothing keeps in step: compose.dev.yml and .github/workflows/backend.yml. A
# digest bumped in one and not the other is invisible - both files stay valid,
# both stacks come up, and CI quietly starts testing a different PostgreSQL.
#
# So this compares them, and fails loudly when they drift. It runs in CI as a
# step of its own, and locally:
#
#   ./ops/check-parity.sh
#
# What it checks, and why each one:
#
#   * container images - byte-identical, digest included. This is the one that
#     actually drifts, and a version *tag* is not enough: `postgres:18-alpine`
#     is a moving target, which is why compose.dev.yml pins digests.
#   * the Python version - taken from api/.python-version in both places, so
#     neither can name a version of its own.
#   * the lock file - every dependency version CI installs comes from
#     api/uv.lock via `uv sync --locked`, so agreement there is checked by
#     uv itself rather than duplicated here.
#
# It does not check port numbers: CI maps the service containers onto the
# default ports while compose.dev.yml publishes them on 554xx/563xx, and the
# workflow's env block compensates. Those are deliberately different, and
# asserting they match would be asserting something untrue.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMPOSE="$REPO_ROOT/compose.dev.yml"
WORKFLOW="$REPO_ROOT/.github/workflows/backend.yml"
PYTHON_PIN="$REPO_ROOT/api/.python-version"

fail=0
note() { printf '  %s\n' "$1"; }
bad() { printf '  FAIL: %s\n' "$1" >&2; fail=1; }

echo "Image digests"

# Both files spell an image the same way, `<name>:<tag>@sha256:<digest>`, so the
# comparison is exact string equality rather than a parsed version - a weaker
# check here would let a retagged image through.
compose_images="$(grep -oE '^\s+image: \S+' "$COMPOSE" | awk '{print $2}' | sort -u)"
# Every `image:` in the workflow is a service container - it builds nothing and
# runs no other container - so the whole file is the range. Scoping this to the
# `services:` block would mean delimiting it by the next `env:` key, and the
# first one of those is *inside* the PostgreSQL service, which silently drops
# the two services after it.
workflow_images="$(grep -oE '^\s+image: \S+' "$WORKFLOW" | awk '{print $2}' | sort -u)"

if [ -z "$compose_images" ] || [ -z "$workflow_images" ]; then
  bad "found no images to compare (did the file layout change?)"
fi

while IFS= read -r image; do
  [ -n "$image" ] || continue
  case "$image" in
    *@sha256:*) ;;
    *) bad "compose.dev.yml: $image is not digest-pinned" ;;
  esac
  if grep -qxF "$image" <<<"$workflow_images"; then
    note "ok   $image"
  else
    bad "backend.yml does not use $image (compose.dev.yml does)"
  fi
done <<<"$compose_images"

while IFS= read -r image; do
  [ -n "$image" ] || continue
  if ! grep -qxF "$image" <<<"$compose_images"; then
    bad "backend.yml uses $image, which compose.dev.yml does not"
  fi
done <<<"$workflow_images"

echo
echo "Python version"

if ! grep -q 'python-version-file: *"api/\.python-version"' "$WORKFLOW"; then
  bad "backend.yml does not read the interpreter version from api/.python-version"
else
  note "ok   backend.yml reads api/.python-version ($(cat "$PYTHON_PIN"))"
fi

# The workflow must not name a version of its own; two sources is how the two
# environments end up on different patch releases.
if grep -qE '^\s+python-version:' "$WORKFLOW"; then
  bad "backend.yml hard-codes a python-version instead of using the shared file"
fi

echo
if [ "$fail" -ne 0 ]; then
  echo "CI and the local stack have drifted apart. Fix the file that is wrong," >&2
  echo "do not relax this check." >&2
  exit 1
fi
echo "CI runs the same stack as compose.dev.yml."
