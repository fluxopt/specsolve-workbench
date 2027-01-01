"""What a run is solved by: a spec, and the axis it is solved along, with what follows from the two."""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property, lru_cache
from pathlib import Path
from typing import Any

import mathspec
import yaml
from mathspec import program
from mathspec.errors import MathSpecError
from mathspec.spec import Spec

from workbench import nature
from workbench.project import Project, ProjectError


@dataclass(frozen=True, eq=False)
class Model:
    """A spec and the axis it is solved along.

    Attributes:
        yaml: The spec, as YAML.
        axis: How the sources split into slices, as specsolve writes it, or ``None`` for one solve.
    """

    yaml: str
    axis: Mapping[str, Any] | None = None

    @classmethod
    def of_archive(cls, archive: Path) -> Model:
        """What *archive* was solved by."""
        axis = archive / 'axis.json'
        text = (archive / 'spec.yaml').read_text(encoding='utf-8')
        return _shared(text, axis.read_text(encoding='utf-8') if axis.is_file() else 'null')

    @classmethod
    def of_project(cls, project: Project) -> Model:
        """What *project* is solved by now.

        Raises:
            ProjectError: ``spec.yaml`` or ``solve.yaml`` does not load.
        """
        return cls(project.spec.to_yaml(), project.solving.over)

    @cached_property
    def spec(self) -> Spec:
        """The spec, loaded."""
        return mathspec.to_spec(yaml.safe_load(self.yaml))

    @cached_property
    def nature(self) -> nature.Nature:
        """What the math of the spec says of its entries."""
        return nature.of(self.spec)

    @cached_property
    def carry(self) -> Mapping[str, str]:
        """The parameters that only the first slice has the data of, each with the variable that the next ones take it from."""
        return (self.axis or {}).get('carry') or {}

    def nature_of(self, table: str) -> nature.Nature:
        """:attr:`nature`, with what it says of *table* too where that is an expression of a tile.

        Raises:
            ProjectError: What mathspec refuses.
        """
        schema, _, text = table.partition('.')
        return _extended_nature(self, text) if schema == nature.EVALUATE else self.nature

    def usual(self, table: str, dim: str) -> nature.Usual | None:
        """How *table* is aggregated over *dim*, or ``None`` where the math does not say."""
        schema, _, name = table.partition('.')
        if schema == 'primal' and name in self.carry.values() and dim == self.axis['dim']:
            return nature.stock(dim)
        return self.nature_of(table).usual(table, dim)

    def body(self, table: str) -> program.Expression | None:
        """The math of *table* where it is an expression, an entry or a tile's.

        Raises:
            ProjectError: What mathspec refuses, or a carried parameter, which no run stores.
        """
        schema, _, name = table.partition('.')
        if schema != nature.EVALUATE:
            named = self.spec.program.expressions if schema == 'expression' else {}
            return named[name].expression if name in named else None
        body = self.extended(name).program.expressions[nature.TYPED].expression
        if why := self.unstored(body):
            raise ProjectError(f"'{name}' {why}")
        return body

    def is_counted(self, table: str, dim: str) -> bool:
        """Whether *table* is multiplied already by what the model counts each label of *dim* by.

        Raises:
            ProjectError: As :meth:`body`.
        """
        body = self.body(table)
        return body is not None and self.nature.counted.get(dim) in nature.factored(body)

    def unstored(self, math: Any) -> str | None:
        """Why no run stores all that *math* reads: a parameter that is carried is in the first slice alone."""
        lost = sorted(nature.names(math, program.ParameterReference) & self.carry.keys())
        if not lost:
            return None
        return f"reads '{lost[0]}', which each {self.axis['dim']} takes from the one before it, and a run does not store that"

    def extended(self, text: str) -> Spec:
        """The spec with the expression *text* among its named ones, as :data:`workbench.nature.TYPED`.

        Raises:
            ProjectError: What mathspec refuses.
        """
        return _extended(self, text)


@lru_cache(maxsize=64)
def _shared(text: str, axis: str) -> Model:
    """One model for all archives that say the same, so that each spec is loaded once."""
    return Model(text, json.loads(axis))


@lru_cache(maxsize=512)
def _extended(model: Model, text: str) -> Spec:
    spec = model.spec.to_dict()
    named = {**(spec.get('expressions') or {}), nature.TYPED: {'expression': text}}
    try:
        return mathspec.to_spec(spec | {'expressions': named})
    except MathSpecError as error:
        lines = str(error).removeprefix(f"Named expression '{nature.TYPED}': ").splitlines()
        raise ProjectError(' '.join(line.strip() for line in lines)) from error


@lru_cache(maxsize=512)
def _extended_nature(model: Model, text: str) -> nature.Nature:
    return nature.of(_extended(model, text), text)
