"""The cases of the prompt audit of 11/11 as the code would send them after a change of material,
not of prompt text: variant B of `loompa prompts compare --b-from <folder>` reads them by id.

- `audit-noquality-<factory>`: the Worker's system block without the constitution's Code quality
  section, which its prompt already quotes (C2.1);
- `audit-constitution-<factory>`: the Inspector's message with the constitution's rules (the
  sections before the lessons, without Code quality), which its ARCH rule asks about (C3.2);
- `audit-helperslist-<factory>`: the SIMPLE plan's system block with the test helpers named instead
  of whole (decision 4 of the audit, the material of section 4).

    uv run python docs/bench/audit_cases.py tamagotchi-retro
"""

from __future__ import annotations

import dataclasses
import re
import sys
from pathlib import Path

from loompa.bench import cases
from loompa.config import ConfigStore
from loompa.quality import without_quality_section

HELPERS = "## Test helpers (whole files, current)"
LESSONS = "## 7. Lições incorporadas"


def constitution_rules(root: Path) -> str:
    text = (root / ".loompa" / "constitution.md").read_text(encoding="utf-8")
    return without_quality_section(text.split(LESSONS, 1)[0]).strip()


def no_quality(case: cases.Case) -> cases.Case:
    msgs = [dict(m) for m in case.messages]
    msgs[0]["content"] = without_quality_section(str(msgs[0]["content"]))
    return dataclasses.replace(case, messages=msgs)


def with_constitution(case: cases.Case, rules: str) -> cases.Case:
    msgs = [dict(m) for m in case.messages]
    user = str(msgs[1]["content"])
    block = f"## Constitution rules (the stack, the libraries and the rules this product keeps)\n{rules}\n\n"
    at = next(
        (
            user.find(h)
            for h in ("## Automated checks", "## Paths the plan allows", "## Diff")
            if h in user
        ),
        -1,
    )
    msgs[1]["content"] = user[:at] + block + user[at:] if at >= 0 else user + "\n\n" + block
    return dataclasses.replace(case, messages=msgs)


def helpers_listed(case: cases.Case) -> cases.Case | None:
    system = str(case.messages[0]["content"])
    start = system.find(HELPERS)
    if start < 0:
        return None
    end = system.find("\n## ", start + len(HELPERS))
    end = len(system) if end < 0 else end
    paths = re.findall(r"^### (\S+)$", system[start:end], re.M)
    listed = (
        "## Test helpers (shared by the tests; read one with `read_file` when the plan needs it)\n"
        + "\n".join(f"- {p}" for p in paths)
        + "\n"
    )
    msgs = [dict(m) for m in case.messages]
    msgs[0]["content"] = system[:start] + listed + system[end:]
    return dataclasses.replace(case, messages=msgs)


def main(slug: str) -> None:
    root = ConfigStore().resolve(slug)
    rules = constitution_rules(root)
    worker = [no_quality(c) for c in cases.load("worker.SYSTEM", factories=[slug])]
    judge = [
        with_constitution(c, rules) for c in cases.load("inspector.JUDGE_SYSTEM", factories=[slug])
    ]
    simple = [
        b
        for c in cases.load("architect.SIMPLE_SYSTEM", factories=[slug])
        if (b := helpers_listed(c))
    ]
    for name, items in (("noquality", worker), ("constitution", judge), ("helperslist", simple)):
        counts = cases.save(items, f"audit-{name}-{slug}")
        print(f"audit-{name}-{slug}: {counts}")
    print(f"constitution rules: {len(rules)} characters")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "tamagotchi-retro")
