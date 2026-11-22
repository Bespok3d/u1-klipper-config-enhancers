# SPDX-FileCopyrightText: Copyright (C) 2026 unlucio and the Bespok3d contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Puts klippy/ on the import path, so the plugin module imports as Klipper loads it."""

import pathlib
import sys

KLIPPY_DIR = pathlib.Path(__file__).resolve().parent.parent / "files" / "klipper" / "klippy"
sys.path.insert(0, str(KLIPPY_DIR))
