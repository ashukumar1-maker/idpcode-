import importlib.metadata as md, pathlib
from s05_licences import DENY, bundled_native_libs

DR = pathlib.Path(__file__).resolve().parents[1] / "docs" / "decisions"
PINNED = ["pypdfium2", "zxing-cpp", "opencv-python-headless"]

def test_denylist_absent():
    installed = {d.metadata["Name"].lower() for d in md.distributions()}
    assert not (installed & DENY)

def test_every_pin_has_a_licence_line():
    text = next(DR.glob("DR-003-*.md")).read_text(encoding="utf-8").lower()
    assert all(p in text for p in PINNED)

def test_bundled_libraries_are_listed():
    text = next(DR.glob("DR-003-*.md")).read_text(encoding="utf-8").lower()
    for lib in bundled_native_libs("opencv-python-headless"):
        assert lib.lower() in text


# --- characterisation added by the spike: the *.libs-only rule misses FFmpeg in the Windows wheel ---
import io, zipfile
from s05_licences import native_files_in_wheel_zip

def test_installed_opencv_wheel_reports_its_ffmpeg_library():
    assert any("ffmpeg" in n.lower() for n in bundled_native_libs("opencv-python-headless")), bundled_native_libs("opencv-python-headless")

def test_wheel_zip_listing_finds_libs_dir_and_loose_shared_objects():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in ("opencv_python_headless.libs/libavcodec-a1b2c3d4.so.63.1.102", "cv2/cv2.abi3.so",
                  "pkg/opencv_videoio_ffmpeg510_64.dll", "pkg/readme.txt"):
            z.writestr(n, b"x")
    buf.seek(0)
    got = native_files_in_wheel_zip(buf)
    assert "libavcodec" in got and "opencv_videoio_ffmpeg510_64" in got and "readme" not in " ".join(got)
