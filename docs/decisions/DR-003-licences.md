# DR-003 Licence facts for the pins and the native libraries bundled in their wheels

## Question

Is any installed distribution on the commercial or AGPL denylist, what licence does each pinned package declare, and which copyleft or LGPL components are bundled in the wheels and must go to Legal (CON-1, CON-3, AD-12)?

## Method

Task M0-T05, executed 2026-12-10. This record states facts only; Legal makes every ruling (spec SQ-3). Sources: wheel `METADATA` (`License`, `License-Expression`, classifiers), the licence files inside the installed wheels (`cv2/LICENSE-3RD-PARTY.txt`, `pypdfium2 ... BUILD_LICENSES/`), strings in `opencv_videoio_ffmpeg510_64.dll`, and the file lists of the Windows wheels (installed) and of the three Linux wheels (downloaded to a scratch folder outside the repository). Helper and tests: `spikes/s05_licences.py`, `spikes/test_s05_licences.py` (denylist absent; every pin named here; every bundled library named here).

Spike finding on the draft helper: the plan's `*.libs`-only rule returns an empty list for the Windows OpenCV wheel because FFmpeg ships there as `cv2/opencv_videoio_ffmpeg510_64.dll`, outside a `*.libs` folder. A test that the helper must report FFmpeg failed (RED) and the helper was extended to count loose `.dll` and `.so` files that are not Python extension modules.

## Result

Denylist (pymupdf, fitz, dynamsoft-barcode-reader-bundle, dynamsoft-capture-vision-bundle, barcode-qr-code-sdk): none installed in the spike environment.

| package | version | licence declared in wheel metadata | bundled native libraries (Windows wheel) | bundled native libraries (Linux wheel) | source of data |
| --- | --- | --- | --- | --- | --- |
| pypdfium2 | 5.15.2 | `BSD-3-Clause, Apache-2.0, dependency licenses` (licence files for PDFium, abseil, freetype, ICU, lcms, libjpeg-turbo, libopenjp2, libpng, libtiff, zlib and others under `BUILD_LICENSES/`) | pdfium (`pypdfium2_raw/pdfium.dll`) | libpdfium | `METADATA`, wheel file lists |
| zxing-cpp | 3.2.0.post1 | `Apache-2.0` (`License-Expression`) | msvcp140 (Microsoft C++ runtime, redistributed by the wheel) | none beyond the extension module | `METADATA`, wheel file lists |
| opencv-python-headless | 5.1.0.95 | `Apache 2.0` in `METADATA`; `cv2/LICENSE.txt` is the MIT licence of the packaging; `cv2/LICENSE-3RD-PARTY.txt` carries third-party licences | opencv_videoio_ffmpeg510_64 (FFmpeg, static inside the DLL) | libaom, libavcodec, libavformat, libavif, libavutil, libcrypto, libdav1d, libdrm, libgfortran, libopenblasp-r0, libpng16, libquadmath, libssl, libswresample, libswscale, libvpx | `METADATA`, licence files, wheel file lists |

**Components for Legal (copyleft, LGPL or notable terms), recorded as found, not as a ruling:**

| component | where | licence evidence | fact that bears on the ruling |
| --- | --- | --- | --- |
| FFmpeg (libavcodec, libavformat, libavutil, libswscale, libswresample) | both platforms | `cv2/LICENSE-3RD-PARTY.txt` states "FFmpeg is redistributed within all opencv-python packages" and reproduces the GNU Lesser General Public License v2.1; the Windows DLL prints "libswscale license: LGPL version 2.1 or later" | Windows build configure line (read from the DLL) has no `--enable-gpl`, `--enable-version3` or `--enable-nonfree`; it is built `--enable-static` into one DLL that is a separate file next to `cv2.pyd`, with `--enable-libopenh264 --enable-libvpx --enable-libaom --disable-filters --disable-bsfs --disable-programs`. Linux libraries are shared objects in `opencv_python_headless.libs`. The H.264 encoder library OpenH264 is statically included in the Windows DLL and carries its own terms and patent considerations (not assessed) |
| libquadmath, libgfortran | Linux OpenCV wheel | not named in `LICENSE-3RD-PARTY.txt`; upstream GCC runtime libraries are generally published under LGPL-2.1+ (libquadmath) and GPL-3.0 with the GCC Runtime Library Exception (libgfortran); unverified here | present as shared objects, unmodified as far as can be told (not checked) |
| Qt 5 | not in the headless wheels | `LICENSE-3RD-PARTY.txt` says Qt 5 ships only in non-headless Linux and macOS wheels | confirms the headless choice avoids Qt; the headless wheels were not inspected for Qt files and none appeared in the listings |
| OpenSSL 1.1.1w (libcrypto, libssl) | Linux OpenCV wheel | `LICENSE-3RD-PARTY.txt` includes an "OpenSSL License" section | OpenSSL/SSLeay-style licence, not Apache-2.0; also the end-of-life version noted in DR-002 |
| libpng, libjpeg-turbo, libwebp, libvpx, libdav1d, libavif, libaom, protobuf, bzip2, zlib | OpenCV wheels | named in `LICENSE-3RD-PARTY.txt` except libaom (not named there) | permissive or BSD-style according to the licence text reproduced in the file; libaom, libopenblas and libdrm are not named in the file, so their licences are unverified here |
| PDFium and its build dependencies | pypdfium2 | dependency licence files under `BUILD_LICENSES/` | the `v8_xfa` licence files are shipped for builds that include V8/XFA; whether this wheel's PDFium includes XFA was not checked. AD-3 requires that form-filling and JavaScript are never initialised |

No AGPL component and no commercial SDK appears in the lists. CON-1 reads "no copyleft-restricted component"; the LGPL FFmpeg components above are the open question for Legal.

## Decision

Keep the three pins from the licence standpoint. Hand the FFmpeg, OpenSSL, libgfortran/libquadmath, OpenH264 and PDFium-XFA items to Legal for a CON-1 ruling before release, and reproduce the wheels' licence files in the delivered licence manifest (M8-T03). If Legal rules that bundled LGPL FFmpeg breaches CON-1, the options are an OpenCV build without FFmpeg or a different OpenCV source; that would be an architecture change request on AD-15, not a spike decision. M0 raises no change request.

## Affects

CON-1, CON-3, AD-12 (licence manifest must list these components), AD-15; no architecture text change.

## Status

Status: proposed
