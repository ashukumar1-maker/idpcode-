import json, pathlib, subprocess, sys
REQ = pathlib.Path(__file__).parent / "requirements-spike.txt"

def audit_ids() -> list[str]:
    done = subprocess.run([sys.executable, "-m", "pip_audit", "-r", str(REQ), "--format", "json"],
                          capture_output=True, text=True)
    data = json.loads(done.stdout or "{}")
    return sorted({v["id"] for d in data.get("dependencies", []) for v in d.get("vulns", [])})

if __name__ == "__main__":
    done = subprocess.run([sys.executable, "-m", "pip_audit", "-r", str(REQ), "--format", "json"],
                          capture_output=True, text=True)
    print("returncode", done.returncode)
    print(done.stdout)
    print("STDERR:", done.stderr[-1500:])
