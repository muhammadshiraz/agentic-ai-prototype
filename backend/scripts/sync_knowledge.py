"""Rebuild backend/knowledge from the public READMEs it is based on.

Run from backend/:  python scripts/sync_knowledge.py
The output is committed, so the app never fetches anything at runtime.
"""
import re
from pathlib import Path
from urllib.request import urlopen

OWNER = "muhammadshiraz"
SOURCES = {
    "book-that-boat": ("book-that-boat-case-study", "Book That Boat case study"),
    "folionomics": ("folionomics-web3-dashboard-case-study", "Folionomics case study"),
    "pasban-fleet": ("fleet-telematics-platform-case-study", "Pasban fleet and telematics case study"),
    "clip-sae": ("clip-sae-seed-stability", "CLIP sparse autoencoder seed stability"),
    "oxhain": ("react-oxhain-app", "Oxhain React frontend"),
    "profile": ("muhammadshiraz", "Muhammad Shiraz profile"),
}
# Contact details, redaction checklists and setup steps are noise for search.
DROP_SECTIONS = re.compile(
    r"^(contact|let's connect|privacy & redaction|safe public code samples|developer|"
    r"rerun everything|run locally|public repository structure|built to demonstrate.*|case study highlights)$",
    re.I,
)
# The profile still describes the old version of this very demo.
DROP_LINES = re.compile(r"agentic-ai-prototype|<img|^\s*</?div|^!\[|shields\.io|[├└│]|^[|\s:-]+$", re.I)


def clean(markdown: str) -> str:
    out, skip_level, section = [], 0, ""
    for line in markdown.splitlines():
        heading = re.match(r"^(#{1,4})\s+(.*)", line)
        if heading:
            level, text = len(heading[1]), heading[2].strip()
            if skip_level and level <= skip_level:
                skip_level = 0
            if not skip_level and DROP_SECTIONS.match(text):
                skip_level = level
        if heading:
            section = text if len(heading[1]) <= 2 else section
        if skip_level or (line.strip() and DROP_LINES.search(line)):
            continue
        # The walkthrough's tables only laid out screenshots.
        if section == "Product Walkthrough" and line.startswith("|"):
            continue
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def main() -> None:
    target = Path(__file__).parent.parent / "knowledge"
    target.mkdir(exist_ok=True)
    for doc_id, (repo, title) in SOURCES.items():
        url = f"https://raw.githubusercontent.com/{OWNER}/{repo}/HEAD/README.md"
        with urlopen(url, timeout=20) as response:
            body = clean(response.read().decode("utf-8"))
        header = f"---\ntitle: {title}\nurl: https://github.com/{OWNER}/{repo}\n---\n"
        (target / f"{doc_id}.md").write_text(header + body, encoding="utf-8", newline="\n")
        print(f"{doc_id}: {len(body.split())} words")


if __name__ == "__main__":
    main()
