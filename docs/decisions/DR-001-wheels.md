# DR-001 Wheel availability for win_amd64 and manylinux x86_64 (cp312)

## Question

Does each architecture pin (pypdfium2 5.15.2, zxing-cpp 3.2.0.post1, opencv-python-headless 5.1.0.95) have a binary wheel usable by CPython 3.12 on Windows (development) and on Linux x86_64 (target), so that no source build is needed and AD-15 holds?

## Method

Task M0-T03, executed 2026-12-10 in the project-local venv (pip 25.0.1, Python 3.12.10). For each pin and platform: `python -m pip download --no-deps --only-binary=:all: --python-version 3.12 --implementation cp --abi cp312 --platform <tags> -d <scratch> name==version`, with platform tags `win_amd64`, or `manylinux2014_x86_64`, `manylinux_2_17_x86_64`, `manylinux_2_28_x86_64`. Source: public PyPI over HTTPS; no project or document data was sent. SHA-256 computed locally over the downloaded files (`spikes/s03_wheels.py`, `spikes/test_s03_wheels.py`; 6 parametrised cases). Wheels were downloaded into temporary directories and discarded.

## Result

All 6 cases passed (6 passed in 47.56 s). Every pin has a wheel for both platforms.

| package | version | win_amd64 file | linux file | sha256 (win / linux) | note |
| --- | --- | --- | --- | --- | --- |
| pypdfium2 | 5.15.2 | pypdfium2-5.15.2-py3-none-win_amd64.whl | pypdfium2-5.15.2-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl | 74d1bace34fb01c660d0b64344d5a4b7d276942b7c6623c88ab59ea21c5acfbd / dc31aea5b0fb9fefc9b537a65f4113980b2c40798445736a7e6565bc85161e37 | py3-none platform wheels (ctypes binding to bundled PDFium); not tied to cp312 |
| zxing-cpp | 3.2.0.post1 | zxing_cpp-3.2.0.post1-cp312-abi3-win_amd64.whl | zxing_cpp-3.2.0.post1-cp312-abi3-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl | b516f8d8c585e8494e9e86a20fd7ed50465f2440147be2d13361857e2db7d403 / 580c019d79399edf7f5f066aa9b87624d83e08bf110a098d39fd270dc762a753 | cp312-abi3; the Linux wheel needs glibc 2.28 or newer |
| opencv-python-headless | 5.1.0.95 | opencv_python_headless-5.1.0.95-cp37-abi3-win_amd64.whl | opencv_python_headless-5.1.0.95-cp37-abi3-manylinux2014_x86_64.manylinux_2_17_x86_64.whl | 2fd11ce2e88feb28869ad5762a31546ce0062e7c55c130c425ccd3918a19e4fa / 93cc83677f07791a9d3284bb6b9bbf7c2ffcca05aabcee239e68ca4abaf50aa1 | cp37-abi3 (stable ABI); usable on 3.12 |

Limits of this evidence: the hashes identify the file pip selected for the tag set above. The Linux wheels were downloaded but not executed (no Linux host here), so Linux runtime behaviour is unverified until the Linux target environment exists (plan risk, parity check M8). Other files on the same release pages (for example the PyPI hash list) are not enumerated here; the lock (M1-T01) will carry hashes for the files it selects.

## Decision

Keep all three architecture pins unchanged. No alternative pin is proposed. The glibc 2.28 floor for the zxing-cpp Linux wheel is a requirement on the Linux target image (the owner chooses the image; any current Debian or Ubuntu LTS satisfies it, unverified for the unchosen image).

## Affects

AD-15 (wheel parity confirmed for the three pins, no change); CON-2. No architecture change request needed.

## Status

Status: proposed
