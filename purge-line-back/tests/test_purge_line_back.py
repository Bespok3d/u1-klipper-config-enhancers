# SPDX-FileCopyrightText: Copyright (C) 2026 unlucio and the Bespok3d contributors
# SPDX-License-Identifier: GPL-3.0-only
"""The stock front purge block of Orca and Snorca files is swapped for the back purge lines."""

import logging
import pathlib

import pytest
from extras import purge_line_back
from klipper_fakes import FakePrinter, FakeVirtualSdcard

FIXTURES_DIR = pathlib.Path(__file__).resolve().parent / "fixtures"
ORCA_STOCK = FIXTURES_DIR / "orca-stock-one-tool.gcode"
ORCA_CUSTOM = FIXTURES_DIR / "orca-custom-start-gcode.gcode"
SNORCA_STOCK_TOOL3_FIRST = FIXTURES_DIR / "snorca-stock-tool3-first.gcode"
SNORCA_STOCK_SIX_FILAMENTS = FIXTURES_DIR / "snorca-stock-six-filaments.gcode"
SNORCA_CUSTOM = FIXTURES_DIR / "snorca-custom-start-gcode.gcode"

ORCA_STOCK_SCRIPT = "\n".join([
    "SM_PRINT_START_LINE INDEX=0 TARGET_TEMP=280",
    "M109 S280 T0",
    "",
    "M106 S0",
])
SNORCA_TOOL3_FIRST_SCRIPT = "\n".join([
    "SM_PRINT_START_LINE INDEX=1 TARGET_TEMP=230",
    "M83",
    "M104 S140",
    "SM_PRINT_START_LINE INDEX=2 TARGET_TEMP=220",
    "M83",
    "M104 S130",
    "SM_PRINT_START_LINE INDEX=3 TARGET_TEMP=263",
    "M109 S263 T3",
    "",
    "M106 S0",
])
SNORCA_SIX_FILAMENTS_SCRIPT = "\n".join([
    "SM_PRINT_START_LINE INDEX=1 TARGET_TEMP=220",
    "M83",
    "M104 S125",
    "SM_PRINT_START_LINE INDEX=2 TARGET_TEMP=220",
    "M83",
    "M104 S125",
    "SM_PRINT_START_LINE INDEX=3 TARGET_TEMP=220",
    "M83",
    "M104 S125",
    "SM_PRINT_START_LINE INDEX=0 TARGET_TEMP=220",
    "M109 S220 T0",
    "",
    "M106 S0",
])


def planned_scripts(print_path: pathlib.Path) -> list[str]:
    """The replacement for each swapped line, in file order."""
    swap_plan = purge_line_back.print_file_swap_plan(str(print_path))
    return [swap_plan[offset].replacement for offset in sorted(swap_plan)]


def edited_copy(print_path: pathlib.Path, tmp_path: pathlib.Path, stock_text: str,
                edited_text: str) -> pathlib.Path:
    original = print_path.read_text(encoding="utf-8")
    assert stock_text in original
    edited_path = tmp_path / print_path.name
    edited_path.write_text(original.replace(stock_text, edited_text), encoding="utf-8")
    return edited_path


def lines_after_marker(gcode_scripts: list[str], line_count: int) -> list[str]:
    marker_at = gcode_scripts.index(purge_line_back.STOCK_BLOCK_MARKER)
    return gcode_scripts[marker_at + 1:marker_at + 1 + line_count]


def connected_sdcard() -> FakeVirtualSdcard:
    printer = FakePrinter()
    sdcard = FakeVirtualSdcard()
    printer.objects["virtual_sdcard"] = sdcard
    purge_line_back.load_config(printer.config())
    printer.send_event("klippy:connect")
    return sdcard


@pytest.mark.parametrize(("print_path", "expected_script"), [
    (ORCA_STOCK, ORCA_STOCK_SCRIPT),
    (SNORCA_STOCK_TOOL3_FIRST, SNORCA_TOOL3_FIRST_SCRIPT),
    (SNORCA_STOCK_SIX_FILAMENTS, SNORCA_SIX_FILAMENTS_SCRIPT),
])
def test_stock_block_becomes_the_back_purge_template(print_path, expected_script):
    scripts = planned_scripts(print_path)

    assert scripts[0] == expected_script
    assert scripts[1:] == [""] * len(purge_line_back.STOCK_BLOCK_COMMANDS)


@pytest.mark.parametrize("print_path", [ORCA_CUSTOM, SNORCA_CUSTOM])
def test_customized_start_gcode_is_left_alone(print_path):
    with pytest.raises(purge_line_back.SwapSkippedError,
                       match="already calls 'SM_PRINT_START_LINE"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_file_without_marker_is_left_alone(tmp_path):
    print_path = edited_copy(ORCA_STOCK, tmp_path, purge_line_back.STOCK_BLOCK_MARKER, "; moved")

    with pytest.raises(purge_line_back.SwapSkippedError, match="no stock purge line block"):
        purge_line_back.print_file_swap_plan(str(print_path))


@pytest.mark.parametrize("own_purge_call", [
    "SM_PRINT_START_LINE INDEX=0 TARGET_TEMP=280",
    "SM_PRINT_START_LINE_EXTRUDER_0 TARGET_TEMP=280",
    "DK_PRINT_START_LINE TARGET_TEMP=280",
    "sm_print_start_line index=0 target_temp=280",
])
def test_start_gcode_that_calls_a_purge_macro_itself_is_left_alone(tmp_path, own_purge_call):
    print_path = edited_copy(ORCA_STOCK, tmp_path, "M106 S0\n", f"M106 S0\n{own_purge_call}\n")

    with pytest.raises(purge_line_back.SwapSkippedError, match=f"already calls '{own_purge_call}'"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_missing_setting_is_left_alone(tmp_path):
    print_path = edited_copy(
        ORCA_STOCK, tmp_path, "; nozzle_temperature = ", "; nozzle_temp = ")

    with pytest.raises(purge_line_back.SwapSkippedError, match="no 'nozzle_temperature' setting"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_unreadable_temperature_is_left_alone(tmp_path):
    print_path = edited_copy(
        SNORCA_STOCK_TOOL3_FIRST, tmp_path, "; nozzle_temperature = 220,230,220,260",
        "; nozzle_temperature = 220,hot,220,260")

    with pytest.raises(purge_line_back.SwapSkippedError, match="not a list of whole temperatures"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_unreadable_filament_length_is_left_alone(tmp_path):
    print_path = edited_copy(
        SNORCA_STOCK_TOOL3_FIRST, tmp_path, "; filament used [mm] = 0.00,",
        "; filament used [mm] = none,")

    with pytest.raises(purge_line_back.SwapSkippedError, match="not a list of lengths"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_short_temperature_list_is_left_alone(tmp_path):
    print_path = edited_copy(
        SNORCA_STOCK_TOOL3_FIRST, tmp_path, "; nozzle_temperature = 220,230,220,260",
        "; nozzle_temperature = 220,230,220")

    with pytest.raises(purge_line_back.SwapSkippedError, match="shorter than the tools used"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_purge_temperature_that_disagrees_is_left_alone(tmp_path):
    print_path = edited_copy(SNORCA_STOCK_TOOL3_FIRST, tmp_path, "M109 S263\n", "M109 S250\n")

    with pytest.raises(purge_line_back.SwapSkippedError, match="purge temperature 250"):
        purge_line_back.print_file_swap_plan(str(print_path))


@pytest.mark.parametrize(("stock_line", "edited_line"), [
    ("M109 S263\n", "M109 S263 T3\n"),
    ("G1 Z0.2\n", "G1 Z0.3\n"),
    ("G1 X110 E15 F360\n", "G1 X110 E25 F360\n"),
])
def test_hand_edited_block_is_left_alone(tmp_path, stock_line, edited_line):
    print_path = edited_copy(SNORCA_STOCK_TOOL3_FIRST, tmp_path, stock_line, edited_line)

    with pytest.raises(purge_line_back.SwapSkippedError, match="not the stock one"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_first_tool_without_filament_is_left_alone(tmp_path):
    print_path = edited_copy(
        SNORCA_STOCK_TOOL3_FIRST, tmp_path, "752.66, 47484.29", "752.66, 0.00")

    with pytest.raises(purge_line_back.SwapSkippedError, match="T3 uses no filament"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_unnamed_first_tool_is_left_alone(tmp_path):
    print_path = edited_copy(
        ORCA_STOCK, tmp_path, purge_line_back.EXECUTABLE_BLOCK_START, "; executable")

    with pytest.raises(purge_line_back.SwapSkippedError, match="never names the first tool"):
        purge_line_back.print_file_swap_plan(str(print_path))


def test_settings_read_from_a_tail_that_starts_mid_line(monkeypatch):
    settings_bytes = SNORCA_STOCK_TOOL3_FIRST.read_bytes().split(b"; (trimmed")[1]
    monkeypatch.setattr(purge_line_back, "TAIL_BYTES", len(settings_bytes))

    assert planned_scripts(SNORCA_STOCK_TOOL3_FIRST)[0] == SNORCA_TOOL3_FIRST_SCRIPT


def test_printing_runs_the_template_and_keeps_progress_lines():
    sdcard = connected_sdcard()

    gcode_scripts = sdcard.print_lines(SNORCA_STOCK_TOOL3_FIRST)

    assert lines_after_marker(gcode_scripts, 13) == [
        SNORCA_TOOL3_FIRST_SCRIPT, "", "", "", "", "", "", "", "M73 P0 R256", "", "", "", "G90"]


def test_stock_hook_still_sees_every_line_as_written():
    sdcard = connected_sdcard()

    sdcard.print_lines(SNORCA_STOCK_TOOL3_FIRST)

    file_lines = SNORCA_STOCK_TOOL3_FIRST.read_text(encoding="utf-8").split("\n")
    assert sdcard.stock_hook_lines == file_lines


def test_only_the_block_lines_change():
    sdcard = connected_sdcard()

    gcode_scripts = sdcard.print_lines(ORCA_STOCK)

    file_lines = ORCA_STOCK.read_text(encoding="utf-8").split("\n")
    changed_lines = [file_line for file_line, gcode_script in zip(file_lines, gcode_scripts)
                     if file_line != gcode_script]
    assert changed_lines == ["G90", "G1 Z1.5", "G0 X85 Y1 Z2 F18000", "M109 S280", "G1 Z0.2",
                             "M83", "G1 X185 E15 F360", "G1 Z1.5", "G90", "M106 S0"]


@pytest.mark.parametrize("print_path", [ORCA_CUSTOM, SNORCA_CUSTOM])
def test_customized_file_prints_as_written(print_path, caplog):
    caplog.set_level(logging.INFO)
    sdcard = connected_sdcard()

    gcode_scripts = sdcard.print_lines(print_path)

    assert gcode_scripts == print_path.read_text(encoding="utf-8").split("\n")
    assert "prints unchanged: the start G-code already calls 'SM_PRINT_START_LINE" in caplog.text


def test_next_file_gets_its_own_plan(caplog):
    caplog.set_level(logging.INFO)
    sdcard = connected_sdcard()
    sdcard.print_lines(ORCA_STOCK)

    gcode_scripts = sdcard.print_lines(ORCA_CUSTOM)

    assert gcode_scripts == ORCA_CUSTOM.read_text(encoding="utf-8").split("\n")
    assert "draws its purge lines at the back" in caplog.text
    assert f"{ORCA_CUSTOM} prints unchanged: the start G-code already calls 'SM_PRINT_START_LINE" \
        in caplog.text


def test_unreadable_file_prints_as_written(tmp_path, caplog):
    sdcard = connected_sdcard()
    sdcard.load_file(tmp_path / "gone.gcode")

    assert sdcard.process_gcode_line("G90") == "G90"
    assert "prints unchanged: reading it failed" in caplog.text


def test_virtual_sdcard_without_the_hook_keeps_klipper_running(caplog):
    printer = FakePrinter()
    printer.objects["virtual_sdcard"] = object()
    purge_line_back.load_config(printer.config())

    printer.send_event("klippy:connect")

    assert "no process_gcode_line to wrap, so every file prints unchanged" in caplog.text
