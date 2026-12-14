# DR-004 PII text layer: separators, index alignment, character boxes, crop/rotate, gate meaning, hidden text, cost

## Question

What does pypdfium2 5.15.2 actually return for the text layer (separators, index alignment, character boxes, `/CropBox`, `/Rotate`, hidden text, the usability boundary), so that `TextLayer` (AD-20) and the synthetic corpus (AD-30) can be built on observations instead of assumptions? Does any observation contradict AD-20, AD-22 or AD-25?

## Method

PII-M0-T06 to T09 and T12, executed 2026-12-11 on Windows, Python 3.12.10, pypdfium2 5.15.2, with synthetic generated PDFs only (spike-local writer `spikes/s10_pdf_variants.py`; no real or Sample Set document). Spikes: `spikes/s08_pii_textlayer.py` (S1), `s09_pii_boxes.py` (S2), `s10_pdf_variants.py` (S3), `s11_pii_hidden_text.py` (S7), `s13_pii_cost.py`; tests `spikes/test_s08..s13_*.py`; observations in `spikes/out/s08.json`, `s09.json`, `s10.json`, `s11.json`, `s13.json`. Helvetica advances come from the public Adobe Core-14 AFM (ASCII 32 to 126).

## Result

**S1 index and separators (`get_text_range`, `get_charbox`).**

| Observation | Result |
| --- | --- |
| Line separator | pdfium emits `\r\n` (two characters, zero-width boxes) between text lines, also for `T*`. Both are counted by `count_chars` |
| Index alignment, ASCII / BMP text | `count_chars() == len(get_text_range(0, n))`; character index equals string index |
| Non-BMP character (surrogate pair, e.g. U+1F600 via ToUnicode) | **`count_chars()` counts UTF-16 units; the Python string counts code points, so `count == len(text) + 1` and every later index is shifted.** The two units each have a degenerate box (height < 0.05 pt) |
| Ligature U+FB01 | extracted as two characters `f`, `i` with two boxes: aligned |
| Soft hyphen U+00AD | kept in the text, degenerate box (height < 0.05 pt) |
| NBSP | kept as U+00A0 (the engine's length-preserving fold maps it to a space) |
| Space | has a box of the glyph advance width but height of about 0.01 pt: "non-blank" cannot rely on the box width |
| Wide gap between two text objects on one line | pdfium inserts a generated space |

**S2 boxes versus Helvetica metrics.** pdfium boxes are glyph **ink** boxes: heights follow cap height, x-height and descenders per glyph, not the font ascent/descent; widths follow the AFM advance within about 2% (first-glyph left bearing). Sizes 8, 10, 12, 18 and five samples (card number, email, phone, "Account 123456789", street): expected box = `x0` to `x0 + sum(advances) * size / 1000`; top = baseline + 0.718 * size; bottom = baseline, or baseline - 0.207 * size when the string contains a descender glyph (`g j p q y , ; _ ( ) [ ] { } | @ / \`). Minimum IoU with the pdfium union box: **0.957** with the descender-aware convention, **0.757** with a cap-height-only box. Width ratio 0.996 to 1.021, height ratio 0.97 to 1.0 (aware).

**S3 crop box and `/Rotate`.** For rotate 0/90/180/270, with and without a crop box (page 300 x 400, crop `[20 30 260 380]`): `get_charbox` values are in unrotated user space and independent of crop and rotation; `page.get_size()` equals the visible frame (swapped for 90/270, crop size when cropped); `geometry.user_to_frame` matches the analytic top-left corner mapping within 0.058 pt (quantisation 1/8 pt). The analytic mapping (u = x - cx0, v = y - cy0, W, H = crop size): 0: `(u, H - v)`; 90: `(v, u)`; 180: `(W - u, v)`; 270: `(H - v, W - u)`.

**S7 hidden text and the gate.** Render mode 3 (invisible) and white-fill text are counted and returned (OD-7 confirmed). An image-only page and a blank page give 0 characters. An image with invisible text gives its characters (17 in the probe). `count_chars` counts **all** characters, whitespace and the generated `\r\n` included: 20 characters pass `text_layer_min_chars = 20` even when only 19 are non-space; two lines of 9 and 8 characters give 19 (the gate fails); a run of 20 spaces collapses to 1 character.

**Cost (indicative, Windows).** Pages of 5,008 / 50,098 / 200,398 characters: `count_chars` < 0.1 ms, `get_text_range` 5.2 / 0.4 / 1.4 ms, 100 `get_charbox` calls 0.4 / 0.2 / 0.2 ms; `find_other_lines` on the same pages 0.09 / 1.0 / 4.1 s. Text extraction for PII is therefore a small fraction of the existing other-lines loop; Linux (Flex) timing is unmeasured (AD-29, SM-C5).

**Contradiction check (AD-20, AD-22, AD-25).** Nothing contradicts them. One implementation constraint follows from S1: `PdfiumTextLayer` must map string indices to pdfium character indices when the text contains non-BMP characters (a cheap `max(text) > "\uffff"` test; otherwise indices are identical). This is internal to `PdfiumTextLayer`; the port (`usable`, `text`, `lines`, `polygon`) is unchanged.

## Decision

1. `lines` split at `\r\n`, lone `\r` or lone `\n` (the `\r\n` pair is one separator); empty lines are skipped.
2. A character is **blank** for `polygon()` when it is whitespace or its box height is 0.05 pt or less; a span of blanks gives `None`. Boxes are fetched only for non-blank characters inside matched spans.
3. `PdfiumTextLayer` translates string indices to pdfium indices when non-BMP characters are present (two pdfium units per such code point).
4. The shared gate is `count >= text_layer_min_chars` on pdfium's character count (whitespace and generated separators included); the docstring says so. `usable` means exactly that, not "has non-space text".
5. Test generator expected boxes use the descender-aware convention above (`tests/pii_metrics.py`, M1-T26); geometry reuse of `geometry.user_to_frame` stands (AD-2); no change to AD-20/22/25.
6. Hidden and white text is reported (OD-7, AD-22 (10)); no ink check.

## Affects

AD-20, AD-22 (10), AD-29, AD-30; PII-M1-T25 (crop and hidden text in `pdfgen`), T26 (metrics), T31 to T33 (`textlayer.py`); SM-11, SM-13.

## Status

Status: proposed
