# Companion: Stack and dependency status

Elaborates CON-1 to CON-3 and SCN-4. "Pinned (architecture)" values come from the approved architecture's Stack table. "Candidate" values have NOT been verified: they are chosen and verified in plan milestone M0 (tasks M0-T03 to M0-T06) and recorded in `docs/decisions/DR-001..DR-004`. Nothing here is installed by this spec.

| Name | Version | Status | Verified by |
| --- | --- | --- | --- |
| Python | 3.12 (Linux target, Windows development) | Pinned (architecture) | M0-T01 |
| Azure Functions runtime / Python model | v4 / v2 (decorator) | Pinned (architecture) | M0-T13 |
| pypdfium2 | 5.15.2 | Pinned (architecture) | M0-T03, M0-T04 |
| zxing-cpp | 3.2.0.post1 (3.2.2 unverified) | Pinned (architecture) | M0-T03, M0-T07 |
| opencv-python-headless | 5.1.0.95 | Pinned (architecture); wheel parity and CVEs to confirm | M0-T03, M0-T04 |
| numpy | candidate: match the sibling 2.5.4 if compatible with OpenCV 5.1.0.95 | Candidate | M0-T06 |
| azure-functions (Python library) | candidate: latest stable verified in M0 | Candidate | M0-T06 |
| jsonschema (Draft 2020-12 validator) | candidate | Candidate; MIT expected, unverified | M0-T06 |
| pytest | candidate: sibling 9.2.0 | Candidate | M0-T06 |
| Lock tool | candidates: pip-tools, uv | Decision pending | M0-T06 |
| Secret-scan tool | candidates: detect-secrets, gitleaks, own pattern test | Decision pending | M0-T06 |
| Synthetic PDF generator | candidates: stdlib minimal writer with module matrices from the zxing-cpp writer; reportlab; reportlab plus zxing-cpp writer | Decision pending (licence check) | M0-T08 |
| Azure Functions Core Tools | version as installed by the operator | Verified at M0-T13 | M0-T13 |
| Node.js (UI unit tests only, built-in `node --test`, no npm packages) | whatever is installed | Optional; presence checked at M0-T01 | M0-T01 |

Dependency rules: no AGPL (PyMuPDF excluded), no commercial SDK, no package that calls the network at import or run time, no Pillow in the caller-bytes path (rasters stay numpy). Every added package needs a wheel check for `win_amd64` and `manylinux x86_64` (cp312), a CVE lookup and a licence line before it enters `requirements.lock`. pylibdmtx is not a dependency unless spike M0-T09 shows zxing-cpp misses the known small DataMatrix at the chosen DPI.
