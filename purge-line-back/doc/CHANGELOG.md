# Changelog

## 0.2.0

- New: works with the stock start g-code of Orca and Snorca. The plugin swaps the stock front
  purge line for the back purge lines when the print starts, so you no longer need to change
  your start g-code. The print file itself is never changed.
- If you already changed your start g-code, it keeps working as before; you just do not need
  it any more.
- If the plugin cannot read the file with certainty, the file prints as the slicer wrote it,
  and `klippy.log` says why.

## 0.1.1

- Publishing from bundled to online official registry.

## 0.1.0

- First release. Moves the print-start purge line to the back of the bed.
