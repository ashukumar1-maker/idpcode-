import hashlib, pathlib, subprocess, sys, tempfile

def download_wheel(name, version, platforms, outdir):
    cmd = [sys.executable, "-m", "pip", "download", "--no-deps", "--only-binary=:all:",
           "--python-version", "3.12", "--implementation", "cp", "--abi", "cp312", "-d", str(outdir),
           f"{name}=={version}"]
    for p in platforms:
        cmd += ["--platform", p]
    done = subprocess.run(cmd, capture_output=True, text=True)
    return [] if done.returncode else sorted(p.name for p in outdir.glob("*.whl"))

def sha256_of(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()

if __name__ == "__main__":
    PINS = [("pypdfium2", "5.15.2"), ("zxing-cpp", "3.2.0.post1"), ("opencv-python-headless", "5.1.0.95")]
    PLATS = {"win_amd64": ["win_amd64"],
             "linux_x86_64": ["manylinux2014_x86_64", "manylinux_2_17_x86_64", "manylinux_2_28_x86_64"]}
    for name, ver in PINS:
        for plat, tags in PLATS.items():
            with tempfile.TemporaryDirectory() as d:
                out = pathlib.Path(d)
                files = download_wheel(name, ver, tags, out)
                for f in files:
                    print(f"{name}|{ver}|{plat}|{f}|{sha256_of(out / f)}")
                if not files:
                    print(f"{name}|{ver}|{plat}|NONE|")
