# DR-002 Vulnerability lookup for the pins and the native libraries bundled in their wheels

## Question

Do the pinned Python distributions, or the native libraries bundled inside their wheels (PDFium, OpenCV third-party libraries and FFmpeg, zxing-cpp core), have known vulnerabilities that the owner must disposition before the lock is frozen (AD-15)?

## Method

Task M0-T04, executed 2026-12-10. Only public package names and versions were sent; no project or document data.

1. Python distributions: `pip-audit 2.10.1` (pip 25.0.1) with `-r spikes/requirements-spike.txt --format json` against the PyPI advisory service (`spikes/s04_audit.py`, `spikes/test_s04_audit.py`).
2. Native components: enumerated locally from the installed Windows wheels (`cv2.getBuildInformation()`, `pypdfium2.PDFIUM_INFO`, wheel file lists, strings in `opencv_videoio_ffmpeg510_64.dll`) and from the downloaded Linux OpenCV wheel (file list and strings in the bundled `.so` files). Each was queried in the public NVD API 2.0 by CPE name and version (`spikes/s04_native_lookup.py`, `spikes/s04_native_detail.py`). NVD matching is coarse: where NVD records no version range for a product, any version "matches", so counts are upper bounds and every hit needs human triage. Where the bundled version could not be read from the binary it is marked inferred.

## Result

**Python distributions.** No vulnerabilities reported by pip-audit for any of the 9 resolved packages (pypdfium2 5.15.2, zxing-cpp 3.2.0.post1, opencv-python-headless 5.1.0.95, numpy 2.5.4, pytest 9.2.0, pluggy 1.7.0, colorama 0.4.6, iniconfig 2.3.1, pygments 2.21.0); exit code 0, "No known vulnerabilities found". pip-audit sees only Python packages, not the native code inside the wheels.

**Native components.**

| native component | version found | where | lookup source | finding | disposition proposed |
| --- | --- | --- | --- | --- | --- |
| PDFium (pypdfium2 5.15.2) | 159.0.8149.0 (source build) | both platforms (same pypdfium2 version file) | NVD, `cpe:...:google:chrome:159.0.8149.0` (NVD tracks PDFium CVEs under Chrome) | 6 hits; none is a PDFium issue. CVE-2026-148093 (ANGLE), CVE-2026-148124 (WebRTC), CVE-2026-148125 (V8) match because the build precedes 159.0.8154.58; 3 others are 2012 protocol CVEs with no version bound | No PDFium-specific CVE found. Re-run at lock time; PDFium is the one component that parses hostile caller bytes, so keep pypdfium2 current |
| FFmpeg libs (libavcodec 63.1.102, libavformat 63.1.102, libavutil 61.1.102, libswscale 10.1.102) | FFmpeg release not printed in the binary; inferred 8.1.x from the libavcodec 63 line | Windows: static inside `cv2/opencv_videoio_ffmpeg510_64.dll`; Linux: shared `libav*.so` in `opencv_python_headless.libs` | NVD, `cpe:...:ffmpeg:ffmpeg:8.1` | 211 hits, 203 with an explicit range that includes 8.1 (for example CVE-2026-64830, CVE-2026-65703, CVE-2026-70628, CVE-2026-107695), mostly in demuxers, decoders, filters and network protocols. The Windows build is configured `--disable-filters --disable-bsfs --disable-programs`, which removes the filter-class entries from that binary; the Linux build was not shown to be configured that way | Not reachable by design: the pipeline never calls `cv2.VideoCapture`, `imread` or `imdecode` (AD-3) and the core does no network I/O (AD-12). Present in the image, so image scanners will flag it. Owner and Security to accept or choose a mitigation (see Decision) |
| OpenSSL libcrypto/libssl | 1.1.1w (11 Sep 2023, end of life) | Linux wheel only (`libcrypto-*.so.1.1`, `libssl-*.so.1.1`); FFmpeg is built `--enable-openssl` | NVD, `cpe:...:openssl:openssl:1.1.1w` | 37 hits, 32 with ranges including 1.1.1w, for example CVE-2024-5535, CVE-2024-13176, CVE-2025-9230, CVE-2025-68160; the fixes exist only in extended-support releases 1.1.1x to 1.1.1ze | Reachable only through FFmpeg network protocols, which are unused. Same disposition as FFmpeg; highest-visibility item for a Linux image scan |
| protobuf (C++, in cv2) | 3.19.1 | `cv2.pyd` (Windows build info); Linux build not itemised | NVD, `cpe:...:google:protobuf:3.19.1` | CVE-2024-7254 (nested-group parse DoS, fixed 3.25.5) matches; CVE-2026-0994 concerns the Python `json_format` module, not the C++ library bundled here | Used by `cv2.dnn` model import, which the project does not call. Not reachable from caller bytes |
| libpng | 1.6.57 (Windows build info); 1.6.59 (Linux `libpng16.so.16.59.0`, soname-derived) | OpenCV wheel | NVD | 0 hits for both | none |
| libtiff 4.7.2, libjpeg-turbo 3.1.2, OpenJPEG 2.5.4, zlib 1.3.2 | as shown | Windows `cv2.pyd` build info | NVD | 0 hits each | none |
| libvpx 1.15.2, dav1d (version not printed), libaom (string `v0.6.1`, soname 3.15.3, unclear), libavif 1.4.2 (inferred) | as shown | Linux wheel; libvpx and libaom also in the Windows FFmpeg DLL | NVD (libvpx, dav1d queried) | 0 hits for libvpx 1.15.2 and dav1d 1.5.0 (dav1d version is an assumption); libaom and libavif not queried because the version was not reliable | Unverified. Same non-reachability argument |
| zxing-cpp core | 3.2.0 (wheel version 3.2.0.post1; the module prints no core version) | both | NVD, `cpe:...:zxing-cpp_project:zxing-cpp:3.2.0` | 0 hits | none |
| Microsoft C++ runtime `msvcp140` | not read | Windows zxing-cpp wheel (`zxing_cpp.libs`) | not queried | Windows development only; the Linux target does not ship it | none |
| libopenblas, libgfortran, libquadmath, libdrm | not read | Linux OpenCV wheel | not queried | Not on the caller-bytes path | Listed in DR-003; no lookup done |

Lookup limits: NVD identifiers were taken as returned on 2026-12-10 and were not cross-checked against upstream advisories; versions marked inferred or not read are unverified.

## Decision

1. Keep the three pins. pip-audit shows nothing to fix in the Python packages.
2. The bundled FFmpeg and, on Linux only, OpenSSL 1.1.1w and the other media libraries carry known CVEs in code the product never calls. Proposed mitigation (to accept or replace): enforce by test that `cv2.VideoCapture`, `cv2.imread`, `cv2.imdecode` and every `cv2` image or video IO function are never called (extends the AD-3 import-boundary test); keep the AD-12 no-network test; the worker has no network. The owner and Security decide whether this residual risk is acceptable or whether a build of OpenCV without FFmpeg, or a different OpenCV source, is required. That choice is out of M0's authority and is not an architecture change request.
3. Repeat `pip-audit` and the native lookup immediately before the lock is frozen (M1-T01) and again at M8.

## Affects

AD-15 (the CVE lookup before the lock is done; findings above need owner disposition; no change to the pins); AD-3 (reinforces the ban on caller bytes reaching image or video decoders); AD-12. No architecture text change is proposed.

## Status

Status: proposed
