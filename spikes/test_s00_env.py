import importlib.metadata as md, shutil, sys
import pytest

PINS = {"pypdfium2": "5.15.2", "zxing-cpp": "3.2.0.post1", "opencv-python-headless": "5.1.0.95"}

def test_python_is_312():
    assert sys.version_info[:2] == (3, 12)

@pytest.mark.parametrize("name,version", sorted(PINS.items()))
def test_pinned_distribution_installed(name, version):
    assert md.version(name) == version

def test_native_modules_import():
    import cv2, numpy, pypdfium2, zxingcpp  # noqa: F401

def test_optional_tools_recorded(record_property):
    for tool in ("node", "func", "git"):
        record_property(tool, bool(shutil.which(tool)))
