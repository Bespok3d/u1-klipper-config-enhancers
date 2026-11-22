# SPDX-FileCopyrightText: Copyright (C) 2026 unlucio and the Bespok3d contributors
# SPDX-License-Identifier: GPL-3.0-only
"""Swaps the stock front purge line for the back purge lines while a print file is read.

The print file on disk is never changed: the swap happens on the lines virtual_sdcard hands to
G-code, so a file without the stock block, or one this module cannot read with certainty, prints
exactly as the slicer wrote it.
"""

import itertools
import logging
import re
from dataclasses import dataclass
from typing import Any

# The stock start G-code of Orca and Snorca for the U1 places this marker within the first 50 KB.
HEAD_BYTES = 256 * 1024
# The slicer settings the swap reads sit within the last 40 KB; the rest is margin.
TAIL_BYTES = 256 * 1024
STOCK_BLOCK_MARKER = ";===== 画起始线 ================="
EXECUTABLE_BLOCK_START = "; EXECUTABLE_BLOCK_START"
PURGE_TEMPERATURE_PREFIX = "M109 S"
STOCK_PURGE_TEMPERATURE_LINE = PURGE_TEMPERATURE_PREFIX + r"\d+"
# Every command line of the stock block, in order, before its closing line. Only the purge
# position and temperature change from one slicer profile to the next.
STOCK_BLOCK_COMMANDS = tuple(re.compile(command) for command in (
    r"G90", r"G1 Z1\.5", r"G0 X\d+ Y\d+ Z2 F18000", STOCK_PURGE_TEMPERATURE_LINE, r"G1 Z0\.2",
    r"M83", r"G1 X\d+ E15 F360", r"G1 Z1\.5", r"G90"))
STOCK_BLOCK_CLOSING_LINE = "M106 S0"
PURGE_TEMPERATURE_COMMAND_INDEX = [command.pattern for command in STOCK_BLOCK_COMMANDS].index(
    STOCK_PURGE_TEMPERATURE_LINE)
# The stock block spans 12 lines; the slicer may add progress lines (M73) inside it.
STOCK_BLOCK_MAX_LINES = 20
PROGRESS_COMMAND = "M73"
# The tools the purge-line template draws a line for when they are not the first tool.
TEMPLATE_TOOLS = range(4)
# A waiting tool idles this far below its print temperature, as in the purge-line template.
IDLE_TEMPERATURE_DROP = 90
# The stock start G-code preheats the first tool (M104 T<n> S140) right after PRINT_START, then
# selects it (T<n>).
FIRST_TOOL_COMMAND = re.compile(r"(?:M104 T(\d+)\b.*|T(\d+))")
USED_FILAMENT_KEY = "filament used [mm]"
PRINT_TEMPERATURE_KEY = "nozzle_temperature"
FIRST_LAYER_TEMPERATURE_KEY = "nozzle_temperature_initial_layer"
LOG_PREFIX = "purge_line_back"
# A start G-code that calls any purge-line macro itself is the user's own setup: the swap must not
# draw the purge lines a second time.
OWN_PURGE_COMMAND = re.compile(
    r"(?:SM_PRINT_START_LINE(?:_EXTRUDER_\d+)?|DK_PRINT_START_LINE)", re.IGNORECASE)


class SwapSkippedError(Exception):
    """The file prints as the slicer wrote it; the message says why."""


@dataclass(frozen=True)
class FileLine:
    """One line of the print file, stripped, with the byte offset virtual_sdcard reads it at."""

    offset: int
    text: str


@dataclass(frozen=True)
class Substitution:
    """What virtual_sdcard runs instead of the line it reads at an offset."""

    original_text: str
    replacement: str


@dataclass(frozen=True)
class SlicerSettings:
    used_tools: list[int]
    print_temperatures: list[int]
    first_layer_temperatures: list[int]


def head_lines(head: bytes) -> list[FileLine]:
    """The complete lines of the file's first bytes; the last, cut-off piece is dropped."""
    raw_lines = head.split(b"\n")[:-1]
    line_offsets = itertools.accumulate((len(raw_line) + 1 for raw_line in raw_lines), initial=0)
    return [FileLine(line_offset, raw_line.decode("utf-8", "replace").strip())
            for line_offset, raw_line in zip(line_offsets, raw_lines)]


def tail_lines(tail: bytes, starts_mid_file: bool) -> list[str]:
    """The lines of the file's last bytes; a first line cut by the read is dropped."""
    lines = tail.decode("utf-8", "replace").split("\n")
    complete_lines = lines[1:] if starts_mid_file else lines
    return [line.strip() for line in complete_lines]


def slicer_setting(config_lines: list[str], key: str) -> str:
    """The value of a `; key = value` line; the last one wins, as the config block comes last."""
    prefix = f"; {key} = "
    values = [line.removeprefix(prefix) for line in config_lines if line.startswith(prefix)]
    if not values:
        raise SwapSkippedError(f"the file has no '{key}' setting")
    return values[-1]


def temperatures(setting_value: str, key: str) -> list[int]:
    try:
        return [int(temperature) for temperature in setting_value.split(",")]
    except ValueError as error:
        raise SwapSkippedError(f"'{key}' is not a list of whole temperatures") from error


def used_tools(setting_value: str) -> list[int]:
    """The tools whose filament the print uses, from the per-filament lengths."""
    try:
        filament_lengths = [float(length) for length in setting_value.split(",")]
    except ValueError as error:
        raise SwapSkippedError(f"'{USED_FILAMENT_KEY}' is not a list of lengths") from error
    return [tool for tool, length in enumerate(filament_lengths) if length > 0]


def slicer_settings(config_lines: list[str]) -> SlicerSettings:
    return SlicerSettings(
        used_tools(slicer_setting(config_lines, USED_FILAMENT_KEY)),
        temperatures(slicer_setting(config_lines, PRINT_TEMPERATURE_KEY), PRINT_TEMPERATURE_KEY),
        temperatures(slicer_setting(config_lines, FIRST_LAYER_TEMPERATURE_KEY),
                     FIRST_LAYER_TEMPERATURE_KEY))


def marker_index(lines: list[FileLine]) -> int:
    marker_indexes = [index for index, line in enumerate(lines) if line.text == STOCK_BLOCK_MARKER]
    if not marker_indexes:
        raise SwapSkippedError(
            f"the file's first {HEAD_BYTES // 1024} KB hold no stock purge line block")
    return marker_indexes[0]


def is_own_purge_call(line: FileLine) -> bool:
    command_word = line.text.split(maxsplit=1)[:1]
    return bool(command_word) and OWN_PURGE_COMMAND.fullmatch(command_word[0]) is not None


def check_no_own_purge(lines: list[FileLine]) -> None:
    """A start G-code that already calls a purge-line macro keeps its own purge lines."""
    own_purge_calls = [line.text for line in lines if is_own_purge_call(line)]
    if own_purge_calls:
        raise SwapSkippedError(f"the start G-code already calls '{own_purge_calls[0]}'")


def first_tool(start_lines: list[FileLine]) -> int:
    """The tool the print starts with, from the stock start G-code before the purge block."""
    executable_indexes = [index for index, line in enumerate(start_lines)
                          if line.text == EXECUTABLE_BLOCK_START]
    executable_lines = start_lines[executable_indexes[0]:] if executable_indexes else []
    tool_matches = [FIRST_TOOL_COMMAND.fullmatch(line.text) for line in executable_lines]
    found_tools = [int(match.group(1) or match.group(2)) for match in tool_matches if match]
    if not found_tools:
        raise SwapSkippedError("the start G-code never names the first tool")
    return found_tools[0]


def is_block_command(line: FileLine) -> bool:
    """A line that belongs to the block's commands: not blank and not a progress update."""
    return bool(line.text) and line.text.split()[0] != PROGRESS_COMMAND


def stock_block_lines(lines_after_marker: list[FileLine]) -> list[FileLine]:
    """The block's command lines, closing line included; checked to be the stock block."""
    block_window = lines_after_marker[:STOCK_BLOCK_MAX_LINES]
    command_lines = [line for line in block_window if is_block_command(line)]
    block_lines = command_lines[:len(STOCK_BLOCK_COMMANDS) + 1]
    command_lines_match = len(block_lines) == len(STOCK_BLOCK_COMMANDS) + 1 and all(
        stock_command.fullmatch(line.text)
        for stock_command, line in zip(STOCK_BLOCK_COMMANDS, block_lines))
    if not command_lines_match or block_lines[-1].text != STOCK_BLOCK_CLOSING_LINE:
        raise SwapSkippedError("the purge line block is not the stock one")
    return block_lines


def stock_purge_temperature(block_lines: list[FileLine]) -> int:
    """The M109 temperature of a block stock_block_lines already checked."""
    purge_temperature_line = block_lines[PURGE_TEMPERATURE_COMMAND_INDEX].text
    return int(purge_temperature_line.removeprefix(PURGE_TEMPERATURE_PREFIX))


def check_settings(settings: SlicerSettings, start_tool: int, purge_temperature: int) -> None:
    """Every value the template reads exists and agrees with the stock block."""
    needed_tools = [tool for tool in settings.used_tools if tool in TEMPLATE_TOOLS] + [start_tool]
    shortest_list = min(len(settings.print_temperatures), len(settings.first_layer_temperatures))
    if start_tool not in settings.used_tools:
        raise SwapSkippedError(f"the first tool T{start_tool} uses no filament")
    if max(needed_tools) >= shortest_list:
        raise SwapSkippedError("the temperature lists are shorter than the tools used")
    if settings.first_layer_temperatures[start_tool] != purge_temperature:
        raise SwapSkippedError(
            f"the stock purge temperature {purge_temperature} is not the first tool's first layer"
            f" temperature {settings.first_layer_temperatures[start_tool]}")


def waiting_tool_purge(tool: int, settings: SlicerSettings) -> list[str]:
    return [
        f"SM_PRINT_START_LINE INDEX={tool} TARGET_TEMP={settings.first_layer_temperatures[tool]}",
        "M83",
        f"M104 S{settings.print_temperatures[tool] - IDLE_TEMPERATURE_DROP}",
    ]


def replacement_script(settings: SlicerSettings, start_tool: int) -> str:
    """The purge-line template: every other used tool first, then the first tool, then heat."""
    waiting_tools = [tool for tool in settings.used_tools
                     if tool in TEMPLATE_TOOLS and tool != start_tool]
    waiting_purges = [line for tool in waiting_tools for line in waiting_tool_purge(tool, settings)]
    start_temperature = settings.first_layer_temperatures[start_tool]
    return "\n".join([
        *waiting_purges,
        f"SM_PRINT_START_LINE INDEX={start_tool} TARGET_TEMP={start_temperature}",
        f"M109 S{start_temperature} T{start_tool}",
        "",
        STOCK_BLOCK_CLOSING_LINE,
    ])


def swap_plan(lines: list[FileLine], config_lines: list[str]) -> dict[int, Substitution]:
    """By byte offset: the first block line runs the template, the other block lines run nothing."""
    marker_at = marker_index(lines)
    check_no_own_purge(lines)
    block_lines = stock_block_lines(lines[marker_at + 1:])
    start_tool = first_tool(lines[:marker_at])
    settings = slicer_settings(config_lines)
    check_settings(settings, start_tool, stock_purge_temperature(block_lines))
    replacements = [replacement_script(settings, start_tool)] + [""] * (len(block_lines) - 1)
    return {line.offset: Substitution(line.text, replacement)
            for line, replacement in zip(block_lines, replacements)}


def read_head_and_tail(print_path: str) -> tuple[bytes, bytes, bool]:
    """The file's first and last bytes, and whether the last bytes start mid-file."""
    with open(print_path, "rb") as print_file:
        head = print_file.read(HEAD_BYTES)
        tail_offset = max(print_file.seek(0, 2) - TAIL_BYTES, 0)
        print_file.seek(tail_offset)
        return head, print_file.read(), tail_offset > 0


def print_file_swap_plan(print_path: str) -> dict[int, Substitution]:
    head, tail, tail_starts_mid_file = read_head_and_tail(print_path)
    return swap_plan(head_lines(head), tail_lines(tail, tail_starts_mid_file))


class PurgeLineBack:
    """Wraps virtual_sdcard's per-line hook and swaps the stock purge block's lines."""

    def __init__(self, config: Any) -> None:
        self.printer = config.get_printer()
        self.sdcard: Any = None
        self.stock_process_gcode_line: Any = None
        self.planned_file: Any = None
        self.substitutions: dict[int, Substitution] = {}
        self.printer.register_event_handler("klippy:connect", self._handle_connect)

    def _handle_connect(self) -> None:
        self.sdcard = self.printer.lookup_object("virtual_sdcard")
        self.stock_process_gcode_line = getattr(self.sdcard, "process_gcode_line", None)
        if self.stock_process_gcode_line is None:
            logging.warning("%s: virtual_sdcard has no process_gcode_line to wrap, so every file"
                            " prints unchanged", LOG_PREFIX)
            return
        # work_handler calls self.process_gcode_line on every line it reads, so an instance
        # attribute takes the stock method's place without touching virtual_sdcard.py.
        self.sdcard.process_gcode_line = self.process_gcode_line

    def process_gcode_line(self, line: str) -> str:
        # The stock hook runs on the line as written, so power-loss recovery keeps its records.
        stock_line: str = self.stock_process_gcode_line(line)
        if self.sdcard.current_file is not self.planned_file:
            self._plan_swap(self.sdcard.current_file)
        substitution = self.substitutions.get(self.sdcard.file_position)
        if substitution is None or substitution.original_text != line.strip():
            return stock_line
        return substitution.replacement

    def _plan_swap(self, print_file: Any) -> None:
        self.planned_file = print_file
        self.substitutions = {}
        # Whatever goes wrong while reading or checking the file, the print goes on unchanged.
        try:
            self.substitutions = print_file_swap_plan(print_file.name)
        except SwapSkippedError as skipped:
            logging.info("%s: %s prints unchanged: %s", LOG_PREFIX, print_file.name, skipped)
        except Exception:
            logging.exception("%s: %s prints unchanged: reading it failed", LOG_PREFIX,
                              print_file.name)
        else:
            logging.info("%s: %s draws its purge lines at the back", LOG_PREFIX, print_file.name)


def load_config(config: Any) -> PurgeLineBack:
    return PurgeLineBack(config)
