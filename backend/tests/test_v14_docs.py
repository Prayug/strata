"""V14: the documents point at things that exist. Every relative link in the README and in docs/ leads to a file (and to a heading of it, when
it names one), every path the developer map names is there, and links to sections the README used to hold still land."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]
FORMERLY = ("quick-start what-v13-changes what-v121-changes what-v12-changes what-v11-changes what-v10-changes what-v9-adds what-v8-adds what-v7-adds what-v6-adds what-v5-adds what-v4-adds "
            "what-v3-adds four-research-modes ai-strategy-lab market-data rules-and-the-expression-language engine-assumptions-read-this optimisation--overfitting-controls "
            "rest-api-cli--python-strategies testing--validation project-layout known-limitations where-the-data-stands what-is-still-out-of-reach").split()


def _lines(page: Path) -> list[str]:
    out, code = [], False
    for line in page.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith("```"):
            code = not code
        elif not code:
            out.append(line)
    return out


def anchors(page: Path) -> set[str]:
    """The names a link can jump to: headings as GitHub writes them, and marks set by hand."""
    out: set[str] = set()
    for line in _lines(page):
        out |= set(re.findall(r'<a id="([^"]+)"', line))
        if m := re.match(r"#{1,6}\s+(.*)", line):
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m.group(1)).strip().lower().replace("`", "")
            name = base = re.sub(r"[^\w\- ]", "", text).replace(" ", "-")
            n = 0
            while name in out:
                n += 1
                name = f"{base}-{n}"
            out.add(name)
    return out


def links(page: Path) -> list[str]:
    text = re.sub(r"`[^`]*`", "", "\n".join(_lines(page)))
    return [t.strip() for t in re.findall(r"\]\(([^)\s]+)\)", text) if not re.match(r"[a-z]+:", t)]


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_link_leads_somewhere(page):
    wrong = []
    for t in links(page):
        path, _, mark = t.partition("#")
        to = (page.parent / path).resolve() if path else page
        if not to.exists():
            wrong.append(t)
        elif mark and to.suffix == ".md" and mark not in anchors(to):
            wrong.append(t)
    assert not wrong


def test_the_developer_map_names_only_what_is_there():
    text = (ROOT / "docs/DEVELOPER.md").read_text(encoding="utf-8")
    named = {p for p in re.findall(r"`((?:backend|frontend|macos|docs|scripts)/[^`\s<>]+)`", text)} - {"backend/.venv/bin/python"}
    assert len(named) > 40 and [p for p in sorted(named) if not (ROOT / p).exists()] == []


def test_a_link_to_a_section_the_readme_used_to_hold_still_lands():
    assert [a for a in FORMERLY if a not in anchors(ROOT / "README.md")] == []


def test_the_owner_reads_no_command_before_the_part_for_developers():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    owner = text[: text.index("## Working on the code")]
    assert "```" not in owner and "Terminal" not in owner and len(owner.splitlines()) < 45
