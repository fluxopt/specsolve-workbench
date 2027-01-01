"""What follows from the project's files alone, remembered by what is in them.

Resolving the sources takes a second and drawing a dashboard half of one, and
the page asks for both on every visit.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

#: The files and folders that make a question. Any other one changes what is drawn, and no answer.
QUESTION = ('spec.yaml', 'data', 'sources', 'solve.yaml')
#: And with those that say what is drawn.
DRAWING = (*QUESTION, 'units.yaml', 'colors.yaml', 'places', 'views', 'dashboards')


class _Slot:
    """One result, locked while somebody works it out."""

    def __init__(self) -> None:
        self.lock, self.is_known, self.result = threading.Lock(), False, None


class Memory:
    """Results by the content of the files they follow from, each computed once however many ask at the same time.

    Args:
        most: How many are kept, the oldest going first.
    """

    def __init__(self, most: int) -> None:
        self._most, self._slots, self._lock = most, {}, threading.Lock()

    def recall(self, root: Path, parts: tuple[str, ...], about: Any, work: Callable[[], Any]) -> Any:
        """What *work* returns, or what it did for the same files.

        Args:
            root: The project folder.
            parts: The files and folders in it that the result follows from.
            about: What else tells one result from another.
            work: What finds it. It is remembered only where no file has
                changed meanwhile, so it is never that of other files.
        """
        now = contents(root, parts)
        with self._lock:
            slot = self._slots.setdefault((now, about), _Slot())
            if len(self._slots) > self._most:
                del self._slots[next(iter(self._slots))]
        with slot.lock:
            if slot.is_known:
                return slot.result
            result = work()
            if now == contents(root, parts):
                slot.result, slot.is_known = result, True
            return result


def contents(root: Path, parts: tuple[str, ...]) -> str:
    """A digest of the files at *parts* of a folder, their names included."""
    found = hashlib.sha256()
    for part in parts:
        for file in [root / part, *sorted((root / part).rglob('*'))]:
            if file.is_file() and file.suffix != '.pyc':
                now = file.stat()
                found.update(f'{file.relative_to(root)}\0{_digest(file, now.st_size, now.st_mtime_ns)}\0'.encode())
    return found.hexdigest()


@lru_cache(maxsize=10_000)
def _digest(file: Path, _size: int, _changed: int) -> str:
    """The digest of a file, read again once its size or its time says that it is another."""
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()
