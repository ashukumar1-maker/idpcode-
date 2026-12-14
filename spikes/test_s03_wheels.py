import pytest
from s03_wheels import download_wheel

PINS = [("pypdfium2", "5.15.2"), ("zxing-cpp", "3.2.0.post1"), ("opencv-python-headless", "5.1.0.95")]
PLATFORMS = {"win_amd64": ["win_amd64"],
             "linux_x86_64": ["manylinux2014_x86_64", "manylinux_2_17_x86_64", "manylinux_2_28_x86_64"]}

@pytest.mark.parametrize("name,version", PINS)
@pytest.mark.parametrize("plat", sorted(PLATFORMS))
def test_binary_wheel_exists(name, version, plat, tmp_path):
    files = download_wheel(name, version, PLATFORMS[plat], tmp_path)
    assert files, f"no cp312 wheel for {plat}"
