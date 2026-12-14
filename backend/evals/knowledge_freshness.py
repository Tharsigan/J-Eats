"""Which of Joe's help files may be out of date?

Each file in assistant/knowledge/ lists the source files it describes and the day it was last checked
(`last_verified`). This lists every knowledge file whose sources changed in git after that day, with
the commits, so whoever changes a feature knows which help text to re-read.

    cd backend
    python evals/knowledge_freshness.py            # report; exit code 1 when something is stale
    python evals/knowledge_freshness.py --all      # also list the files that are up to date

Update the text, then set last_verified to today. Missing source files are reported too (the test
suite also fails on those).
"""
from __future__ import annotations

import subprocess
import sys
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
sys.path.insert(0, str(HERE.parent))

from assistant import knowledge  # noqa: E402


def _meta(path: Path) -> dict:
    text = path.read_text(encoding="utf-8").split("---")[1]
    return {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in text.splitlines()) if k.strip()}


def _commits_after(source: str, day: str) -> list[str]:
    out = subprocess.run(["git", "log", f"--since={day} 23:59:59", "--format=%cs %h %s", "--", source],
                         cwd=REPO, capture_output=True, text=True, check=False).stdout
    return [line for line in out.splitlines() if line.strip()]


def main(argv: list[str]) -> int:
    stale = 0
    for path in sorted(knowledge.FOLDER.glob("*.md")):
        meta = _meta(path)
        day = meta.get("last_verified", "2000-01-01")
        date.fromisoformat(day)
        problems = []
        for src in [s.strip() for s in meta.get("source_files", "").split(",") if s.strip()]:
            if not (REPO / src).exists():
                problems.append(f"  missing source: {src}")
                continue
            for c in _commits_after(src, day)[:5]:
                problems.append(f"  {src}: {c}")
        if problems:
            stale += 1
            print(f"{path.name} (verified {day}) may be out of date:")
            print("\n".join(problems))
        elif "--all" in argv:
            print(f"{path.name} (verified {day}) is up to date")
    print(f"\n{stale} knowledge file(s) to review." if stale else "All knowledge files are up to date.")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
