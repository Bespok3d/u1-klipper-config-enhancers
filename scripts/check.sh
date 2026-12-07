#!/usr/bin/env bash
# SPDX-FileCopyrightText: Copyright (C) 2026 unlucio and the Bespok3d contributors
# SPDX-License-Identifier: GPL-3.0-only
# This plugin's own gate: it must pass from this repo's root, with no sibling repo cloned
# (the shared tooling comes from npm). This repo ships config and shell, gated by the shared detectors, and one Klipper
# extra (purge-line-back), gated by its tests, ruff and mypy.
set -uo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# The shared gate helpers and the detectors that enforce a workspace-wide rule come from the
# @bespok3d/tooling dev dependency pinned in package.json. This is the only line that knows where they are.
B3D_TOOLING="${B3D_TOOLING:-$(cd "$REPO_ROOT" && npx --no-install b3d-tooling-path 2> /dev/null)}"
if [ ! -f "$B3D_TOOLING/gate-lib.sh" ]; then
    echo "The shared gate helpers are missing: @bespok3d/tooling is not installed." >&2
    echo "Run this once from the repo root, then try again:" >&2
    echo "  npm ci" >&2
    echo "See CONTRIBUTING.md for the full environment setup." >&2
    exit 1
fi

# shellcheck source=/dev/null
. "$B3D_TOOLING/gate-lib.sh"

cd "$REPO_ROOT" || exit 1

PURGE_DIR="$REPO_ROOT/purge-line-back"

echo ""
echo "u1-klipper-config-enhancers gate"

b3d_python_tools

run_check "pytest (purge-line-back)" pytest_in_dir "$PURGE_DIR" tests
run_check "ruff (purge-line-back)"   ruff_in_dir "$PURGE_DIR" files tests
run_check "mypy (purge-line-back)"   mypy_in_dir "$PURGE_DIR" files/klipper/klippy/extras/purge_line_back.py

release_trigger_check "$REPO_ROOT"
manifest_origin_check "$REPO_ROOT"
workflow_pinning_check "$REPO_ROOT"
em_dash_check "$REPO_ROOT"
shellcheck_repo "$REPO_ROOT"

gate_summary || exit 1
