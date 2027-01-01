"""The tables that no archive has: the terms of a balance, and the expressions that a tile shows.

specsolve evaluates each at the solution of a run, once, and the rows are kept
beside the runs, under ``.computed-1/``, which can be deleted at any time.
"""

from __future__ import annotations

import hashlib
import threading
from functools import lru_cache
from pathlib import Path
from typing import Any

import specsolve as sps
from mathspec.errors import MathSpecError

from workbench import terms
from workbench.model import Model
from workbench.nature import EVALUATE
from workbench.project import ProjectError, whole
from workbench.runs import stamp

#: The schemas of these tables.
SCHEMAS = (terms.TERMS, EVALUATE)
#: Where the rows are kept, below the runs. The number changes with what is in the files.
FOLDER = '.computed-1'
#: Held while specsolve evaluates something, because an answer builds its model once for all who ask.
_EVALUATING = threading.Lock()


def read(runs: Path, run: str, table: str, model: Model) -> Path | None:
    """The file with the rows of *table* in *run*, which *model* solved, written now if it is not there.

    Another archive in the place of an old one has another file. A run without
    a solution has none.

    Raises:
        ProjectError: What specsolve refuses, as the price of a constraint in a model that has none.
    """
    archive, (schema, _, name) = runs / run, table.partition('.')
    if not (archive / 'answer' / 'primal').is_dir():
        return None
    at = stamp(archive)
    file = runs / FOLDER / run / f'{hashlib.sha256(table.encode()).hexdigest()[:16]}-{at:x}.parquet'
    if not file.is_file():
        try:
            with _EVALUATING:
                answer = _answer(archive, at)
                rows = terms.rows(answer, model, name, archive) if schema == terms.TERMS else answer.evaluate(name)
        except MathSpecError as error:
            raise ProjectError(f"'{name}' cannot be evaluated: {error}") from error
        file.parent.mkdir(parents=True, exist_ok=True)
        with whole(file) as part:
            rows.write_parquet(part)
    return file


@lru_cache(maxsize=4)
def _answer(archive: Path, _stamp: int) -> Any:
    """The answer in *archive*. That of one solve builds its model at the first expression and keeps it for the next."""
    return sps.scan_archive(archive)
