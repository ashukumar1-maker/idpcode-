# PII baseline manifest (pre-change, SHA-256)

Captured 2026-12-11 by PII-M0-T05, after the M0 baseline tests were added and **before any production file was changed**. Excludes `local.settings.json`, `.venv`, `Sample data\`, `ground-truth\`, `__pycache__` and the new M0 test files (`tests/pii_baseline_cases.py`, `tests/test_pii_baseline.py`, `tests/golden/*`). A hash list cannot restore code; it shows which file changed after this point.

**D-P3 (local baseline commit):** not authorised in this run. The implementing agent was instructed not to commit or push (the git root is a parent folder with many untracked projects, and this repository has no commit). The owner decides whether to make a baseline commit or an out-of-tree copy of the files below. Until then the golden JSON (`tests/golden/baseline_1_0.json`) and this manifest are the only pre-change record, so a regression outside the golden cases cannot be recovered by diff.

| File | SHA-256 |
| --- | --- |
| `function_app.py` | 0547205dc492b212c330426d840c82db35cf668c57af9e32de817fd927736a65 |
| `host.json` | eaff7c3edf062e071730c6537575abad2f064689e4532484b33c080a8d1ce04d |
| `.funcignore` | 8daede2f47cce49215d79dc40497d4fcab38cb6f1fdcf7d7323bfcd3221e8898 |
| `requirements.txt` | 647d83e268591dd64b5e73ccdb9814697275412512623db70c261592c71e3690 |
| `pyproject.toml` | 9cdceecfb313e8965aff53f4136088e5e493d65c077d7de5621271aee69e0c93 |
| `DEPLOYMENT.md` | b7072ff0939685b545fc5eea17a6785641ce7e8f0f5e9aa1936d0b34ea5dc77a |
| `src\barcode_detector\benchmark.py` | 493c662c6e03f3fa61a322dd31cf11c0d5b1bbdd1ab3eb0f412e7c8b3bc0fd39 |
| `src\barcode_detector\config.py` | 6da390d964189690858597865396995326c444f40db38a015c59133f19f19bdb |
| `src\barcode_detector\fusion.py` | 5b7519565632399ee7dfb552d30374ac3f9306c8463025ff8c8ee3d5a26ed714 |
| `src\barcode_detector\geometry.py` | 200700591016696f7300a5f65fa1f5d1d09b7f3ee6bc9bb193c142f51e53e03f |
| `src\barcode_detector\groundtruth.py` | f2e3f498585e00c466fd832d73c4a0607512443f27b10c4f2327bbf139674be6 |
| `src\barcode_detector\isolation.py` | 3f6e6584c9d22cea370110d493ee6bde15d71bad1e7fe6ed032ed176f0c52483 |
| `src\barcode_detector\other_lines.py` | a9529db12643b13e7d9f66b84fb8253416c30bd8d953d549731d7fac642be8e5 |
| `src\barcode_detector\passes.py` | 24f7dc6d05d281b0d5de9c265398e2b58f3e2825569ef9f7299af4bb04fd5429 |
| `src\barcode_detector\pipeline.py` | d44d094e4cb725bd55525829e60f54dec3aa6bd444d9f5b66a318485135a9777 |
| `src\barcode_detector\render.py` | cc723cb49b8cb3d800294902a019ec05bf5da2aef9bdf764c40d73cad4fa1930 |
| `src\barcode_detector\__init__.py` | e26d6933d590c6c5bfca6c0505362df26865a5a44ddaaf990c8fbb7cc53d0fb3 |
| `src\barcode_detector\adapters\handler.py` | d9f4ddc37e4930797400f5ea67839dd0ca2c5f8bfac46b989d21f88f5366bb64 |
| `src\barcode_detector\adapters\ui_app.py` | 4f125e8313aaf7dedfb3d6a733201486b89cf610195868dfe6120b51e08e1f24 |
| `src\barcode_detector\adapters\ui_server.py` | a701487ae757cf874f64bc172e73951997f6e16fc9609164e7817326aa7649d4 |
| `src\barcode_detector\adapters\__init__.py` | e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855 |
| `qa_ui\qa.css` | 64d575a07f003933605d5db217e8ac4bc3e0d1afd3908773e5a1dcae062bb58d |
| `qa_ui\qa.html` | edc0aae82e211d48f58ccfb5b9289cd44bfae935f4495de9371c53d0a39db4fe |
| `qa_ui\qa.js` | 540696c6f05b8ce7784857ffa1cf61de1a131662b27c99e32f0fcc1ff89ddd54 |
| `tests\conftest.py` | 5ef4cee3c7e09240325bbe1fc0ec4308a8c72f7e62d534dc9571c0dae0392d63 |
| `tests\pdfgen.py` | 2495d20531800eef9678eaa399223dd11fc478515764e682ebf30e00b390dd03 |
| `tests\test_api.py` | 8b82be2318d40cdc1e0acbba04fc2843fc6375576f86973c3715c77a286617fd |
| `tests\test_detection.py` | d38a13c38f6046afafefaafc57386ea3ac9aef89a06b3a55ffe58eb7ff813601 |
| `tests\test_groundtruth_benchmark.py` | aa2f317752d77cbbeb7f5189dd2c956fd4522387a7f9c27c96c198939a8a671b |
| `tests\test_hardening.py` | 584518bc1d870634bccd955714f957ed79b40ed5f9352c6f24652a68398a09c6 |
| `tests\test_other_lines.py` | 30cdc0f641303114fd78206cada4931184315923d7c4c5c131457f88a77cee72 |
| `tests\test_ui_server.py` | 2c097a824ad7f802c19a2fe4047f44f8d62d80f179040abd4b9b9bcd0ace17b6 |
| `scripts\package_check.py` | f3130c1a47e0078e5799eaa9a5ef3432e073b3899b7dbb2503d2445ba4d68593 |
| `scripts\smoke_test.py` | 979af37265153ea64ed78e6f1990eb14eec352ef89f43341b3679645b681766a |
