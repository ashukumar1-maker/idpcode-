# Companion: Failure modes

Elaborates CAP-1, CAP-7 and CAP-9. Each row is covered by at least one plan task (column "Plan task"). Statuses refer to `response-contract.md`.

| # | Failure | Where it surfaces | Behaviour | Plan task |
| --- | --- | --- | --- | --- |
| F-1 | Body over 25 MB (declared or actual) | adapter | 413 `payload_too_large`, nothing processed | M4-T10 |
| F-2 | Wrong content type | adapter | 415 `unsupported_media_type` | M4-T09 |
| F-3 | Body has no `%PDF-` header | adapter | 422 `not_a_pdf` | M4-T09 |
| F-4 | Corrupt or unparsable PDF | worker open | 422 `invalid_pdf` | M4-T11 |
| F-5 | Encrypted PDF needing a password | worker open | 422 `encrypted_pdf` | M4-T11 |
| F-6 | Worker crash or timeout while opening | parent | 422 `invalid_pdf` (assumption A-3, owner to confirm) | M5-T08 |
| F-7 | More than 20 pages | after open | 422 `page_limit_exceeded` | M4-T12 |
| F-8 | Page raster over the pixel cap | before render | page `status=error`, code `page_too_large`, other pages continue | M2-T03 |
| F-9 | Derived pixels, tile or candidate cap exceeded | pass | pass stops early, page continues with results so far; counter emitted | M2-T11, M2-T16, M5-T14 |
| F-10 | Page hangs past the per-page budget | parent | worker killed and respawned, page `error` `page_timeout`, later pages continue | M5-T06 |
| F-11 | Worker crash on a page (native fault) | parent | page `error` `page_crashed` | M5-T07 |
| F-12 | Worker exceeds memory ceiling | worker or OS | page `error` `page_memory_exceeded` (Linux `RLIMIT_AS`; Windows Job Object) | M5-T09, M5-T10 |
| F-13 | Request deadline reached | parent between pages and passes | remaining pages `not_processed`, `complete=false`, HTTP 200 | M5-T12, M5-T13 |
| F-14 | Unexpected exception anywhere | each handler edge | stable code `internal_error` (500) or page `page_failed`; raw exception text never emitted | M4-T13, M5-T18, M5-T19 |
| F-15 | Exception text contains decoded content | any | not emitted (canary fault injection) | M5-T18, M5-T19, M5-T20 |
| F-16 | Scanned page, no text layer | line source | barcodes still detected; `other_lines=not_available` | M3-T09 |
| F-17 | Located region fails decode in every pass | fusion | emitted `decoded=false` only if shape, contrast and edge-mark rules pass | M2-T16 |
| F-18 | Coordinate outside frame after transform | geometry | clamped to the frame and counted in telemetry (never silent) | M1-T09, M3-T11 |
| F-19 | Anonymous call outside local-dev mode | adapter | 401 `unauthorized` | M4-T14, M4-T15 |
| F-20 | UI request with wrong Host, Origin or token | UI server | 403 fixed body | M7-T01 |
| F-21 | Ground Truth write with text field, bad id or bad schema | UI server | 400 fixed body, nothing written | M7-T10, M7-T11 |
| F-22 | Proxy target not loopback | UI server startup | refuses to start | M7-T08 |
| F-23 | Real-data suite absent | pytest | tests skip; the run summary prints the skip count | M1-T21, M6-T16 |
| F-24 | Non-`ok` page during a benchmark | benchmark | run fails; deadline guard disabled | M6-T14 |
| F-25 | Windows memory ceiling unavailable | worker on Windows | see plan risk R-6; Windows is development only | M5-T10 |
