# DothanTech Printer Commands Reference

All byte values are hex. DT20/DP20 printers use 8 dots per mm resolution (one byte = 8 horizontal dots).

## Commands

- **`1B 40` — Initialize parameters**

  - Reset printer settings to defaults; send at the start of each label.

- **`1F 27 01 n 88` — Set print width**

  - `n` = (print dots + 7) / 8, which equals the label width in millimeters because the device prints 8 dots per mm.
  - Maximum effective width for DT20/DP20 models: 48 mm. Choose `n` accordingly.

- **`1B 4A n` — Feed blank lines**

  - Move the paper by `n` empty lines (`0–255`).

- **`1F 2A nL nH …` — Print one line (bitmap)**

  - `n = nL + 256*nH` is the number of dots in the line; data payload length is `(n + 7) / 8` bytes.
  - Bits are sent left-to-right; the high bit of each byte is the leftmost dot. `1` = print, `0` = leave blank.
  - Extra dots beyond label width are dropped; missing dots are treated as `0` (blank).

- **`1F 2B m n …` — Print one line with leading blanks**

  - `m` = count of leading zero-bytes (`0–191`), i.e., `m*8` blank dots before printing.
  - `n` = byte count of print data (`0–191`); payload follows the same bit semantics as `1F 2A`.
  - Use when a line begins with many blank dots; compresses data compared with `1F 2A`.

- **`1F 2E N` — Repeat previous line**

  - Reprints the previous line `N+1` times. `N` must be `< 192` (repeat up to 192 lines at once).
  - For larger repeats, split into multiple commands (e.g., 256 lines: `1F 2E BF` then `1F 2E 3F`).

- **`0C` — Next label boundary**
  - Advance to the next label gap; ends the current label.
