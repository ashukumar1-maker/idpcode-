import re
SECTIONS = ("## Question", "## Method", "## Result", "## Decision", "## Affects", "## Status")

def check_record(text: str) -> list[str]:
    headings = {ln.strip() for ln in text.splitlines()}      # whole-line match: "## Results" != "## Result"
    problems = [f"missing section {s}" for s in SECTIONS if s not in headings]
    if "TBD" in text:
        problems.append("contains TBD")
    if not re.search(r"^Status: (proposed|accepted)\s*$", text, re.M):
        problems.append("missing Status: line")
    return problems
