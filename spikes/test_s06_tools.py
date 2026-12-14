import pathlib, re, subprocess, sys

def test_lock_tool_generates_hashes(tmp_path):
    req = tmp_path / "requirements.in"
    req.write_text("pypdfium2==5.15.2\nzxing-cpp==3.2.0.post1\n", encoding="utf-8")
    out = tmp_path / "lock.txt"
    done = subprocess.run([sys.executable, "-m", "piptools", "compile", "--generate-hashes",
                           "--quiet", "-o", str(out), str(req)], capture_output=True, text=True)
    assert done.returncode == 0, "pip-tools failed"
    assert len(re.findall(r"--hash=sha256:[0-9a-f]{64}", out.read_text())) >= 2

def test_jsonschema_draft_2020_12_checks_a_schema():
    import jsonschema
    jsonschema.Draft202012Validator.check_schema({"type": "object"})

def test_azure_functions_library_imports():
    import azure.functions as func
    assert hasattr(func, "FunctionApp") and hasattr(func, "AuthLevel")

def test_secret_scanner_finds_planted_secret_and_passes_clean_tree(tmp_path):
    bad = tmp_path / "bad"; bad.mkdir()
    (bad / "x.py").write_text('aws_key = "AKIAIOSFODNN7EXAMPLE"\nsecret = "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY"\n')
    good = tmp_path / "good"; good.mkdir()
    (good / "x.py").write_text("x = 1\n")
    def findings(d):
        # An absolute path argument yields zero results on Windows (detect-secrets 1.5.0), so scan "." from inside d.
        done = subprocess.run([sys.executable, "-m", "detect_secrets", "scan", "--all-files", "."],
                              capture_output=True, text=True, cwd=d)
        import json
        return sum(len(v) for v in json.loads(done.stdout)["results"].values())
    assert findings(bad) >= 1 and findings(good) == 0
