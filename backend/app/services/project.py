"""The editable description of the research project."""

from __future__ import annotations

from typing import Any

from ..database.store import Store

INITIAL_TEXT = {
    "name": "CardioSignal",
    "description": "A research environment for studying how signal processing affects the "
                   "reliability of ECG recordings under controlled noise.",
    "research_question": "How can signal-processing algorithms improve ECG signal quality while "
                         "preserving important physiological waveform characteristics under "
                         "varying noise conditions?",
    "hypothesis": "A signal-quality-aware adaptive ECG denoising framework may improve the "
                  "trade-off between noise reduction and preservation of important ECG waveform "
                  "characteristics under varying noise conditions.",
    "notes": "",
}


class ProjectService:
    """Every edit adds a revision, so the history of the hypothesis stays visible."""

    def __init__(self, store: Store) -> None:
        self._store = store
        if not store.revisions():
            store.add_revision(INITIAL_TEXT)

    def current(self) -> dict[str, Any]:
        return self._store.revisions()[0]

    def history(self) -> list[dict[str, Any]]:
        return self._store.revisions()

    def update(self, text: dict[str, Any]) -> dict[str, Any]:
        latest = self.current()
        if any(latest.get(name) != value for name, value in text.items()):
            self._store.add_revision(text)
        return self.current()
