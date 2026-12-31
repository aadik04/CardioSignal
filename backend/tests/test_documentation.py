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


def anchors(path):
    """Anchors of the headings, by the rule that code hosts and the interface use."""
    text = re.sub(r"```.*?```", "", path.read_text(encoding="utf-8"), flags=re.S)
    titles = re.findall(r"^#{1,6} +(.+)$", text, flags=re.M)
    return {re.sub(r"[^\w\s-]", "", title.replace("`", "")).strip().lower().replace(" ", "-")
            for title in titles}


@pytest.mark.parametrize("path", PAGES, ids=lambda path: str(path.relative_to(ROOT)))
def test_links_to_sections(path):
    for page, section in re.findall(r"\]\((?!https?:)([^)#]*)#([^)]+)\)", path.read_text("utf-8")):
        assert section in anchors(path.parent / page if page else path), f"{page}#{section}"


def test_the_script_in_the_documentation_works(capsys):
    text = (ROOT / "documentation" / "example_workflows.md").read_text(encoding="utf-8")
    code = re.search(r"```python\n(.*?)```", text, flags=re.S)
    exec(compile(code.group(1), "example_workflows.md", "exec"), {})
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 6
    assert all(float(line.rsplit(" ", 1)[1]) == 0 for line in lines if "No processing" in line)
