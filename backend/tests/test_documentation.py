"""The written documentation is complete and its links lead somewhere."""

import re
from pathlib import Path

import pytest

from backend.app.services.documentation import _ORDER, list_documents

ROOT = Path(__file__).resolve().parents[2]
PAGES = [ROOT / "README.md", *sorted((ROOT / "documentation").glob("*.md")),
         *sorted((ROOT / "research").rglob("*.md"))]


def test_every_page_is_listed_in_reading_order():
    assert [item["slug"] for item in list_documents(ROOT / "documentation")] == list(_ORDER)


@pytest.mark.parametrize("path", PAGES, ids=lambda path: str(path.relative_to(ROOT)))
def test_links_and_formulas(path):
    text = path.read_text(encoding="utf-8")
    for target in re.findall(r"\]\((?!https?:)([^)#]+)", text):
        assert (path.parent / target).is_file(), target
    prose = re.sub(r"```.*?```|`[^`]*`", "", text, flags=re.S)
    # The renderer shows a formula as a block only if the fences stand on lines of their own.
    fences = [line for line in prose.splitlines() if "$$" in line]
    assert all(line == "$$" for line in fences)
    assert len(fences) % 2 == 0
    assert prose.replace("$$", "").count("$") % 2 == 0
