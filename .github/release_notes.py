"""The title and notes of a release, from CHANGELOG.md.

    python3 .github/release_notes.py 1.3.0

Prints the title on the first line and the notes below it. Fails if the version has no entry.
"""

import re
import sys
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def entry(version: str) -> tuple[str, str]:
    """(title, notes) of the section "## <version>: <what>"."""
    for section in re.split(r"^## ", CHANGELOG.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]:
        title, _, notes = section.partition("\n")
        if title.partition(":")[0].strip() == version and notes.strip():
            return title.strip(), notes.strip()
    raise SystemExit(f"CHANGELOG.md has no entry for {version}")


if __name__ == "__main__":
    print("\n".join(entry(sys.argv[1])))
