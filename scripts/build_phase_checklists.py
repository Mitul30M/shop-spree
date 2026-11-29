#!/usr/bin/env python3
"""Generate verbatim per-phase checklists from the canonical plan.

Reads ``docs/plan/plan.MD`` and writes ``docs/checklist/phase-N.MD`` for every
``## PHASE N:`` section. The section wording is copied verbatim; checkbox state is
normalised to unchecked so progress lives only in ``PLAN.md``. Only an HTML comment
with provenance is prepended.

Usage::

    python scripts/build_phase_checklists.py          # regenerate
    python scripts/build_phase_checklists.py --check  # verify, exit 1 on drift

See docs/decisions/ADR-002-working-conventions.md.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "docs" / "plan" / "plan.MD"
OUT_DIR = ROOT / "docs" / "checklist"

HEADER = (
    '<!-- Verbatim copy of the "PHASE {n}" section of PLAN.md '
    "(source: docs/plan/plan.MD).\n"
    "     Do not edit wording. Tick items in PLAN.md, not here.\n"
    "     Path mapping: docs/decisions/ADR-001-repository-layout.md -->\n\n"
)


def split_phases(text: str) -> dict[int, str]:
    """Return {phase_number: verbatim_section_body} for every PHASE heading."""
    lines = text.splitlines()
    starts = [
        (int(m.group(1)), i)
        for i, line in enumerate(lines)
        if (m := re.match(r"^## PHASE (\d+):", line))
    ]
    if [n for n, _ in starts] != list(range(len(starts))):
        raise ValueError(f"Phase headings are not 0..N: {[n for n, _ in starts]}")

    bodies: dict[int, str] = {}
    for idx, (num, start) in enumerate(starts):
        if idx + 1 < len(starts):
            end = starts[idx + 1][1]
        else:
            end = next(
                (j for j in range(start, len(lines)) if lines[j].startswith("## Appendix")),
                len(lines),
            )
        block = lines[start:end]
        while block and block[-1].strip() in ("", "---"):
            block.pop()
        bodies[num] = "\n".join(block).rstrip() + "\n"
    return bodies


def normalise_ticks(text: str) -> str:
    """Render every checklist box as unchecked, so ticks live only in PLAN.md."""
    return re.sub(r"^- \[[xX]\]", "- [ ]", text, flags=re.MULTILINE)


def render(num: int, body: str) -> str:
    return HEADER.format(n=num) + normalise_ticks(body)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify without writing")
    args = parser.parse_args()

    if not PLAN.exists():
        print(f"ERROR: plan not found at {PLAN}", file=sys.stderr)
        return 2

    bodies = split_phases(PLAN.read_text(encoding="utf-8"))
    if not bodies:
        print("ERROR: no PHASE sections found", file=sys.stderr)
        return 2

    drift: list[Path] = []
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for num, body in sorted(bodies.items()):
        target = OUT_DIR / f"phase-{num}.MD"
        expected = render(num, body)
        if args.check:
            actual = target.read_text(encoding="utf-8") if target.exists() else ""
            if normalise_ticks(actual) != normalise_ticks(expected):
                drift.append(target)
        else:
            target.write_text(expected, encoding="utf-8")
            print(f"wrote {target.relative_to(ROOT)} ({body.count('- [ ]')} items)")

    if args.check:
        if drift:
            print("DRIFT detected in:", ", ".join(str(p) for p in drift), file=sys.stderr)
            return 1
        print(f"OK: {len(bodies)} phase checklists match PLAN.md verbatim")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
