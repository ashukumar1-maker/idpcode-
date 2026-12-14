"""Public NVD lookup for natively bundled components by CPE name and version (public names only).
Prints: label | cpe | totalResults | up to 5 CVE ids with CVSS base score. Rate-limited, so sleeps between calls."""
import json, sys, time, urllib.parse, urllib.request, urllib.error

TARGETS = [  # label, cpe 2.3 name (versions as reported by the installed wheels)
    ("libpng 1.6.57", "cpe:2.3:a:libpng:libpng:1.6.57:*:*:*:*:*:*:*"),
    ("libtiff 4.7.2", "cpe:2.3:a:libtiff:libtiff:4.7.2:*:*:*:*:*:*:*"),
    ("libjpeg-turbo 3.1.2", "cpe:2.3:a:libjpeg-turbo:libjpeg-turbo:3.1.2:*:*:*:*:*:*:*"),
    ("openjpeg 2.5.4", "cpe:2.3:a:uclouvain:openjpeg:2.5.4:*:*:*:*:*:*:*"),
    ("zlib 1.3.2", "cpe:2.3:a:zlib:zlib:1.3.2:*:*:*:*:*:*:*"),
    ("protobuf 3.19.1", "cpe:2.3:a:google:protobuf:3.19.1:*:*:*:*:*:*:*"),
    ("ffmpeg 8.1 (inferred from libavcodec 63.1.x)", "cpe:2.3:a:ffmpeg:ffmpeg:8.1:*:*:*:*:*:*:*"),
    ("pdfium via chrome 159.0.8149.0", "cpe:2.3:a:google:chrome:159.0.8149.0:*:*:*:*:*:*:*"),
    ("zxing-cpp 3.2.0", "cpe:2.3:a:zxing-cpp_project:zxing-cpp:3.2.0:*:*:*:*:*:*:*"),
]

def query(cpe):
    url = "https://services.nvd.nist.gov/rest/json/cves/2.0?" + urllib.parse.urlencode(
        {"cpeName": cpe, "isVulnerable": ""}) 
    req = urllib.request.Request(url, headers={"User-Agent": "dependency-audit"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}"}
    except Exception as e:  # network spike: report class only
        return {"error": type(e).__name__}

if __name__ == "__main__":
    for label, cpe in TARGETS:
        d = query(cpe)
        if "error" in d:
            print(f"{label} | {cpe} | ERROR {d['error']}")
        else:
            ids = []
            for v in d.get("vulnerabilities", [])[:5]:
                c = v["cve"]
                m = c.get("metrics", {})
                score = None
                for k in ("cvssMetricV31", "cvssMetricV40", "cvssMetricV30", "cvssMetricV2"):
                    if m.get(k):
                        score = m[k][0]["cvssData"]["baseScore"]; break
                ids.append(f"{c['id']}({score})")
            print(f"{label} | {cpe} | total={d.get('totalResults')} | {', '.join(ids)}")
        sys.stdout.flush()
        time.sleep(7)
