# SPDX-FileCopyrightText: Copyright (C) 2026 unlucio and the Bespok3d contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Just enough of Klipper to load purge_line_back, matched to Snapmaker's u1-klipper."""

import pathlib


class FakeConfig:
    def __init__(self, printer):
        self.printer = printer

    def get_printer(self):
        return self.printer


class FakePrinter:
    def __init__(self):
        self.objects = {}
        self.event_handlers = {}

    def config(self):
        return FakeConfig(self)

    def lookup_object(self, name):
        return self.objects[name]

    def register_event_handler(self, event, callback):
        self.event_handlers.setdefault(event, []).append(callback)

    def send_event(self, event):
        for callback in self.event_handlers.get(event, []):
            callback()


class FakePrintFile:
    """What virtual_sdcard keeps as current_file: each loaded file is a new object."""

    def __init__(self, name):
        self.name = name


class FakeVirtualSdcard:
    """virtual_sdcard's per-line hook and the state work_handler sets before calling it."""

    def __init__(self):
        self.current_file = None
        self.file_position = 0
        self.stock_hook_lines = []

    def process_gcode_line(self, line):
        self.stock_hook_lines.append(line)
        return line

    def load_file(self, print_path):
        self.current_file = FakePrintFile(str(print_path))
        self.file_position = 0

    def print_lines(self, print_path):
        """Every line work_handler hands to G-code: split on newlines, offset by bytes."""
        self.load_file(print_path)
        file_lines = pathlib.Path(print_path).read_bytes().decode("utf-8").split("\n")
        gcode_scripts = []
        for file_line in file_lines:
            gcode_scripts.append(self.process_gcode_line(file_line))
            self.file_position += len(file_line.encode()) + 1
        return gcode_scripts
