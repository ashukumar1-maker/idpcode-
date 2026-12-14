# DR-007 PII rule constants, validator tables and tuning record (ruleset r1)

## Question

Which constants and public-rule tables does ruleset `r1` use, which of them are verified, and what did the first tuning measure?

## Method

PII-M1-T06 (tables) and T35 (tuning), executed 2026-12-11 on synthetic data only (`tests/pii_fakes.py`, `tests/pii_corpus.py`, `tests/pii_lookalikes.py`). **No web access was used in this run**: the ITIN, EIN and IBAN tables were written from the public rules from memory and checked only against published example values.

## Result

| Item | Value | Verification |
| --- | --- | --- |
| Confidence arithmetic | base 0.40, keyword +0.25, checksum +0.30 (checksum + keyword 0.95, checksum 0.70, keyword 0.65, pattern only 0.40); email base 0.85, keyword +0.10; street address base 0.55; pre-masked factor 0.8; emit floor 0.5 | provisional (OQ-8 relative score) |
| Keyword window | 40 characters between the keyword's end and the value; 30 date of birth; 25 driver's licence and passport; 8 ZIP; 3 person name | provisional |
| Luhn | length 13 to 19 | public rule |
| ABA routing | weights 3-7-1, sum divisible by 10, not all zeros | public rule |
| IBAN | ISO 13616 length table (77 countries), mod 97 equals 1; 16 published example IBANs pass in `tests/test_pii_validators.py` | length table **unverified** against the SWIFT registry; examples verified |
| SSN | area not 000, 666, 900-999; group not 00; serial not 0000 | public SSA rule, **not re-checked** in this run |
| ITIN | leading 9, middle two digits 50-65, 70-88, 90-92, 94-99 | **unverified** against the IRS publication |
| EIN | prefix in the IRS campus list (01-06, 10-16, 20-27, 30-48, 50-68, 71-77, 80-88, 90-95, 98-99) | **unverified** against the IRS list |
| NANP phone | area and exchange first digit 2-9; 10 digits, optional leading 1 or +1 | public rule |
| Date of birth | calendar-valid, 1900 to 2099, no clock comparison | rule choice |
| Fake values | cards use the 411111 test prefix, phones the fictional 555-01XX range, emails `example.test` | by construction |

First measurement (engine level, 25 seeds x 14 types): recall 25/25 for every type on the synthetic corpus lines (this is the corpus the rules were written against, so it is a consistency check, not an accuracy claim). Look-alike set (42 lines on 3 pages, 38 PII-free lines plus 4 structurally valid look-alikes): 4 false matches, all from the 4 `HARD_LOOKALIKES` that no checksum or structure rule can reject (a 9-digit string passing the ABA check, an SSN-shaped part number, a phone-shaped part number, an EIN-shaped code): 1.33 per page. The ceiling in `tests/test_pii_engine_corpus.py` is 4 and may only be lowered. Box IoU against generator positions: minimum 0.936 over 14 types on 5 documents (rotated 90/180/270 and cropped).

## Decision

Keep ruleset `r1` as measured. A `routing_number` or `ssn_tax_id` shape is reported without a keyword when its structure is valid (confidence 0.70): the spec requires a valid 9-digit value to be reported as routing even when only an account keyword is near. Precision on real documents is unmeasured. `/` and `\` are **not** treated as descender glyphs in the test metrics (`tests/pii_metrics.py`): measured with pdfium, their ink box descends 0.01 em only, which differs from the DR-004 list.

## Affects

AD-21, AD-22, SM-8, SM-9, SM-C4; OQ-8, OQ-16.

## Status

Status: proposed
