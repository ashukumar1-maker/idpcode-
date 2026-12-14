# Companion: Compliance references

Elaborates SCN-1, CAP-7, CAP-8 and CON-1. This file records rules and routes items to owners. It states no legal conclusion; Legal and Compliance decide the open items. The tool produces no consumer-facing content, but it processes consumer credit-card statements (PII).

## Rules that bind the work (from organisation policy and the approved PRD/architecture)

| Rule | Source | How the plan honours it |
| --- | --- | --- |
| US-only data residency; no offshore processing | Organisation data policy; PRD A3 | No network in core (AD-12); no hosted service; no deployment (CON-5) |
| No PII outside an approved environment | Organisation data policy; PRD A3 | Automated tests use synthetic PDFs only; no agent opens a Sample Set PDF; operator runs are local with coordinates-only output |
| No credentials or keys in the repo | PRD FR-11; AD-11 | No secrets exist in v1; secret scan in acceptance; `local.settings.json`, `.env`, key files git-ignored |
| Decoded text and filenames never in logs, telemetry, errors, test artefacts | PRD FR-9; AD-10 | `Sensitive` type, telemetry allow-list, canary tests, content-hash ids |
| No retention of uploads or renderings | PRD FR-12; AD-9 | In-memory only, stateless test, crash dumps disabled |
| Ground Truth and samples are not committed or shared before Compliance sign-off | PRD FR-14, OQ-5 | `.gitignore`, staged-file guard, ground-truth schema with no text field |

## Items routed to owners (not decided here)

| Item | Owner | Blocks |
| --- | --- | --- |
| Whether the OneDrive for Business location of the Sample data meets residency and approved-environment rules; whether past agent viewing of 7 sample pages was within policy | Compliance | Operator runs on the current location (the plan lets the operator point to a non-synced encrypted path through the data-location environment variables) |
| Whether Ground Truth labels (coordinates only) may be committed or shared; retention of benchmark outputs and temp files | Compliance / Data owner | Committing labels |
| Licence rulings for ZXing-C++, OpenCV (bundled LGPL FFmpeg), pypdfium2 dependency licences, and every later dependency; CON-1 wording against bundled LGPL components | Legal | Release |
| Endpoint authentication scheme; telemetry sink; whether Application Insights may be used without capturing content | Security | Deployment gate |
| Accepted residual risks: platform request buffering, Windows pagefile, hidden OCR layer on scans defeating font-name detection | Compliance (acknowledge) | none; recorded |

## Disclosures

- The spec and plan were written without running any tool; no `_provana/` files and no memlog scripts were created because they are not set up for this project.
- No Sample Set PDF was opened or read in producing these documents.
