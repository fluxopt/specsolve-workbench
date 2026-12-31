"""An expression in mathspec's language, which a tile may show in place of an entry: ``sum(weight * p, over=day)``.

specsolve works it out at the solution of a run, so the numbers are the ones
that the solver had, and nothing is solved again. That is done once for each
run and kept beside the runs, under ``.maths-1/``, which can be deleted at any
time.
"""

from __future__ import annotations

import hashlib
import threading
from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Any

import mathspec
import polars as pl
import specsolve as sps
from mathspec import program
from mathspec.spec import Spec
from specsolve.errors import SpecsolveError

from workbench import nature
from workbench.project import ProjectError, whole
from workbench.runs import stamp

#: The schema of the expressions, each a table by its text.
MATHS = 'evaluate'
#: Where the numbers are kept, below the runs. The number changes with what is in the files.
KEPT = '.maths-1'
#: What an expression is called among the named ones of a spec while it is read.
CALLED = 'this_expression'
#: Held while specsolve works something out, because an answer builds its model once for all who ask.
_WORKING = threading.Lock()


def read(written: str, text: str, sweep: Mapping[str, Any] | None = None) -> program.Expression:
    """What the expression *text* is over the entries of a spec.

    Args:
        written: The spec, as YAML.
        text: The expression.
        sweep: How the spec is solved slice by slice, if it is.

    Raises:
        ProjectError: What mathspec refuses, or a parameter that the sweep hands on, which no run stores.
    """
    node = within(written, text).program.expressions[CALLED].expression
    handed = nature.started(sweep)
    lost = sorted(one for one in nature.names(node, program.ParameterReference) if f'source.{one}' in handed)
    if lost:
        raise ProjectError(
            f"'{text}' reads '{lost[0]}', which each {sweep['dim']} takes from the one before it. A run does not store that"
        )
    return node


def body(written: str, table: str, sweep: Mapping[str, Any] | None = None) -> program.Expression | None:
    """The maths of *table* in the spec that is *written*, where it is an expression, named or not.

    Raises:
        ProjectError: As :func:`read`.
    """
    schema, _, name = table.partition('.')
    if schema == MATHS:
        return read(written, name, sweep)
    named = nature.loaded(written).program.expressions if schema == 'expression' else {}
    return named[name].expression if name in named else None


@lru_cache(maxsize=512)
def within(written: str, text: str) -> Spec:
    """The spec that is *written*, with the expression *text* among its named ones as ``CALLED``.

    Raises:
        ProjectError: What mathspec refuses.
    """
    spec = nature.loaded(written).to_dict()
    named = {**(spec.get('expressions') or {}), CALLED: {'expression': text}}
    try:
        return mathspec.to_spec(spec | {'expressions': named})
    except SpecsolveError as error:
        told = str(error).removeprefix(f"Named expression '{CALLED}': ").splitlines()
        raise ProjectError(' '.join(line.strip() for line in told)) from error


@lru_cache(maxsize=512)
def written(spec: str, text: str) -> nature.Nature:
    """What the maths of a *spec* says of its entries, and of the expression *text* as ``evaluate.<text>``.

    Raises:
        ProjectError: As :func:`within`.
    """
    found, entry = nature.of(within(spec, text)), f'expression.{CALLED}'

    def named(some: Mapping[str, Any]) -> dict[str, Any]:
        return {f'{MATHS}.{text}' if table == entry else table: says for table, says in some.items()}

    return replace(
        found,
        rates=named(found.rates),
        stocks=named(found.stocks),
        uses=named(found.uses),
        picked=named(found.picked),
        sparse=frozenset(named(dict.fromkeys(found.sparse))),
    )


def counting(table: str, sums: Mapping[str, str], means: Mapping[str, str]) -> str | None:
    """The expression that has each label of an entry count as often as the model counts it.

    Args:
        table: The entry, as ``primal.p``. The terms of a balance have no such expression.
        sums: The dimensions to add up afterwards, each with the parameter to count its labels by. They are still there.
        means: The same for those to average, which the expression does itself.
    """
    schema, _, name = table.partition('.')
    if schema == 'terms':
        return None
    if schema == 'dual':
        text = by = ' / '.join([f'dual({name})', *sums.values()])
    else:
        shown = f'({name})' if schema == MATHS else name
        text, by = _product([*sums.values(), shown]), _product([*means.values(), *sums.values(), shown])
    return f'{summed(by, means)} / {summed(_product(means.values()), means)}' if means else text


def summed(text: str, dims: Iterable[str]) -> str:
    """The expression that adds *text* up over *dims*."""
    named = ', '.join(dims)
    return f'sum({text}, over={f"[{named}]" if "," in named else named})'


def _product(some: Iterable[str]) -> str:
    return ' * '.join(some)


def kept(runs: Path, run: str, text: str) -> Path | None:
    """The file with what *text* comes to in a run, worked out now if it never was; ``None`` for a run without a solution.

    Raises:
        ProjectError: What specsolve refuses, as the price of a rule in a model that has none.
    """
    name = hashlib.sha256(text.encode()).hexdigest()[:16]
    try:
        return once(runs / KEPT, runs / run, name, lambda answer: answer.evaluate(text))
    except SpecsolveError as error:
        raise ProjectError(f"'{text}' cannot be worked out: {error}") from error


def once(folder: Path, archive: Path, name: str, work: Callable[[Any], pl.DataFrame]) -> Path | None:
    """What *work* makes of the answer in *archive*, in a file by *name* below *folder* that is written now if it is not there.

    The file is another one once the archive is, as somebody may put a new
    one in the place of an old one. There is none where nothing was solved.
    """
    if not (archive / 'answer' / 'primal').is_dir():
        return None
    at = stamp(archive)
    file = folder / archive.name / f'{name}-{at:x}.parquet'
    if not file.is_file():
        with _WORKING:
            rows = work(_opened(archive, at))
        file.parent.mkdir(parents=True, exist_ok=True)
        with whole(file) as part:
            rows.write_parquet(part)
    return file


@lru_cache(maxsize=4)
def _opened(archive: Path, _written: int) -> Any:
    """The answer in *archive*. That of one solve builds its model at the first expression and keeps it for the next."""
    return sps.scan_archive(archive)
