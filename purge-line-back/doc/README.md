# Purge Line at the Back

Moves the print-start purge line to the back of the bed, out of the way of your part and
your view, instead of running it across the front.

## What it does

- Overrides the stock print-start purge-line macros so the priming line is drawn at the
  back of the bed.
- Adds a `DK_PRINT_START_LINE` macro that draws the relocated line.

- New in 0.2.0: works with the stock start g-code of Orca and Snorca. When a print starts,
  it finds the stock front purge line in the file and draws the back purge lines instead,
  for each of the first four filaments (T0 to T3) the print uses. The file itself is never changed.

## Using it

Install the plugin and print as usual. You do not need to change your start g-code any
more.

If you already changed your start g-code to call `SM_PRINT_START_LINE`, you do not need to
touch it: the plugin sees those calls, leaves the file alone, and it keeps working as before.
You just no longer need it; you can go back to the stock start g-code whenever you like.

If the plugin cannot read the file with certainty (no stock front purge line, an edited one,
or settings that do not match it), the file prints exactly as the slicer wrote it.
`klippy.log` says why, on a line that contains `purge_line_back:`.

## Credit

The macro is DocKuro's, first posted in the Snapmaker Discord. Bespok3d packages it so it installs
on stock firmware.

## Notes

- Klipper restarts when this plugin is installed or removed.
- Snapmaker U1 only (it overrides the stock U1 print-start macros).
