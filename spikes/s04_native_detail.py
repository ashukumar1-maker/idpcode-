"""Fetch NVD records for a CPE and report, per CVE, the version bounds NVD attaches to the matching vendor/product (public data)."""
import json, sys, urllib.parse, urllib.request, time

def fetch(cpe):
    url = "https://services.nvd.nist.gov/rest/json/cves/2.0?" + urllib.parse.urlencode({"cpeName": cpe, "resultsPerPage": 2000})
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "dependency-audit"}), timeout=90) as r:
        return json.load(r)

def bounds(cve, product):
    out = []
    for cfg in cve.get("configurations", []):
        for node in cfg.get("nodes", []):
            for m in node.get("cpeMatch", []):
                if product in m["criteria"] and m.get("vulnerable"):
                    out.append((m["criteria"].split(":")[5], {k: v for k, v in m.items() if k.startswith("version")}))
    return out

if __name__ == "__main__":
    cpe, product = sys.argv[1], sys.argv[2]
    d = fetch(cpe)
    print("total", d["totalResults"])
    unbounded, bounded = [], []
    for v in d["vulnerabilities"]:
        c = v["cve"]; b = bounds(c, product)
        desc = next((x["value"] for x in c["descriptions"] if x["lang"] == "en"), "")[:140]
        (bounded if any(x[1] for x in b) else unbounded).append((c["id"], b[:2], desc))
    print("bounded (version range includes the queried version):", len(bounded))
    for x in bounded: print("  B", x)
    print("without version bounds (blanket/all-version or exact match):", len(unbounded))
    for x in unbounded[:int(sys.argv[3]) if len(sys.argv) > 3 else 20]: print("  U", x)
