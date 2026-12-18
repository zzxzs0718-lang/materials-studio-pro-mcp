"""Typed inputs for the MCP tools.

Relative paths are resolved against the workspace root when the model is built, so a
tool can never be handed a path that silently depends on the process cwd.
"""
from __future__ import annotations

from enum import Enum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from . import discovery


class ResponseFormat(str, Enum):
    JSON = "json"
    MARKDOWN = "markdown"


class ForciteQuality(str, Enum):
    COARSE = "Coarse"
    MEDIUM = "Medium"
    FINE = "Fine"
    ULTRA_FINE = "Ultra-fine"


class CastepTask(str, Enum):
    ENERGY = "Energy"
    GEOMETRY_OPTIMIZATION = "GeometryOptimization"
    BAND_STRUCTURE = "BandStructure"


class CastepQuality(str, Enum):
    COARSE = "Coarse"
    MEDIUM = "Medium"
    FINE = "Fine"
    ULTRA_FINE = "Ultra-fine"


class BondType(str, Enum):
    SINGLE = "Single"
    DOUBLE = "Double"
    TRIPLE = "Triple"
    AROMATIC = "Aromatic"
    PARTIAL_DOUBLE = "Partial double"


def _resolve(value: str | None) -> str | None:
    if value is None:
        return None
    path = Path(value)
    if path.is_absolute():
        return str(path)
    return str((discovery.workspace_root() / path).resolve())


class _Paths(BaseModel):
    """Base model that turns relative filesystem fields into absolute paths."""

    model_config = ConfigDict(extra="forbid")

    @staticmethod
    def _abs(value: str | None) -> str | None:
        return _resolve(value)

    @model_validator(mode="after")
    def _resolve_working_dir(self):
        # working_dir is optional and only some models define it; the docstring of
        # this module promises every relative path lands in the workspace.
        if getattr(self, "working_dir", None):
            object.__setattr__(self, "working_dir", _resolve(self.working_dir))
        return self


class ImportExportInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    output_file: str = Field(..., min_length=1, max_length=500)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class StructureSummaryInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class ListAtomsInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    max_atoms: int = Field(default=200, ge=1, le=100_000)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class BuildMoleculeAtom(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(..., min_length=1, max_length=50)
    element: str = Field(..., min_length=1, max_length=3)
    x: float
    y: float
    z: float
    formal_charge: int = 0


class BuildMoleculeBond(BaseModel):
    model_config = ConfigDict(extra="forbid")
    atom1: str = Field(..., min_length=1, max_length=50)
    atom2: str = Field(..., min_length=1, max_length=50)
    type: BondType = BondType.SINGLE


class BuildMoleculeInput(_Paths):
    output_file: str = Field(..., min_length=1, max_length=500)
    name: str = "molecule"
    template: str | None = None
    atoms: list[BuildMoleculeAtom] | None = None
    bonds: list[BuildMoleculeBond] | None = None
    optimize: bool = False
    forcefield: str | None = None
    quality: ForciteQuality | None = None
    max_iterations: int = 200
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class BuildCrystalAtom(BaseModel):
    model_config = ConfigDict(extra="forbid")
    element: str = Field(..., min_length=1, max_length=3)
    u: float
    v: float
    w: float


class BuildCrystalInput(_Paths):
    output_file: str = Field(..., min_length=1, max_length=500)
    name: str = "crystal"
    a: float = Field(..., gt=0.1, le=500.0)
    b: float = Field(..., gt=0.1, le=500.0)
    c: float = Field(..., gt=0.1, le=500.0)
    alpha: float = 90.0
    beta: float = 90.0
    gamma: float = 90.0
    space_group: str | None = None
    fractional_atoms: list[BuildCrystalAtom] | None = None
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class BuildSupercellInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    output_file: str = Field(..., min_length=1, max_length=500)
    u: int = Field(default=2, ge=1, le=20)
    v: int = Field(default=2, ge=1, le=20)
    w: int = Field(default=2, ge=1, le=20)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class BuildSurfaceSlabInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    output_file: str = Field(..., min_length=1, max_length=500)
    h: int = Field(..., ge=-20, le=20)
    k: int = Field(..., ge=-20, le=20)
    l: int = Field(..., ge=-20, le=20)
    thickness_angstrom: float = Field(default=10.0, gt=0.1, le=500.0)
    vacuum_angstrom: float = Field(default=15.0, ge=0.0, le=500.0)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class ForciteOptimizeInput(_Paths):
    input_file: str = Field(..., min_length=1, max_length=500)
    output_file: str | None = Field(default=None, max_length=500)
    forcefield: str = "COMPASS"
    quality: ForciteQuality = ForciteQuality.MEDIUM
    charge_assignment: str = "Forcefield assigned"
    max_iterations: int = Field(default=200, ge=1, le=100_000)
    num_cores: int | None = None
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("input_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str | None) -> str | None:
        return _resolve(value)


class ForciteDynamicsInput(_Paths):
    input_file: str = Field(..., min_length=1, max_length=500)
    output_file: str | None = Field(default=None, max_length=500)
    forcefield: str = "COMPASS"
    quality: ForciteQuality = ForciteQuality.MEDIUM
    num_cores: int | None = None
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("input_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str | None) -> str | None:
        return _resolve(value)


class CastepCalculateInput(_Paths):
    input_file: str = Field(..., min_length=1, max_length=500)
    task: CastepTask = CastepTask.ENERGY
    quality: CastepQuality = CastepQuality.MEDIUM
    functional: str = "PBE"
    cutoff_energy_ev: int | None = Field(default=None, ge=1, le=100_000)
    kpoint_separation: float | None = Field(default=None, gt=0.0, le=10.0)
    max_iterations: int = Field(default=50, ge=1, le=2000)
    num_cores: int | None = None
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("input_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class CastepEnergyInput(_Paths):
    input_file: str = Field(..., min_length=1, max_length=500)
    quality: CastepQuality = CastepQuality.MEDIUM
    task: CastepTask = CastepTask.ENERGY
    functional: str = "PBE"
    cutoff_energy_ev: int | None = Field(default=None, ge=1, le=100_000)
    kpoint_separation: float | None = Field(default=None, gt=0.0, le=10.0)
    working_dir: str | None = None
    dry_run: bool = False

    @field_validator("input_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str) -> str:
        return _resolve(value)  # type: ignore[return-value]


class ReflexInput(_Paths):
    source_file: str = Field(..., min_length=1, max_length=500)
    output_file: str | None = Field(default=None, max_length=500)
    two_theta_min: float = Field(default=5.0, ge=0.0, lt=180.0)
    two_theta_max: float = Field(default=60.0, gt=0.0, le=180.0)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("source_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str | None) -> str | None:
        return _resolve(value)


class DMol3Input(_Paths):
    input_file: str = Field(..., min_length=1, max_length=500)
    output_file: str | None = Field(default=None, max_length=500)
    quality: str = "Medium"
    max_iterations: int = Field(default=50, ge=0, le=10_000)
    working_dir: str | None = None
    timeout_seconds: int | None = None
    dry_run: bool = False

    @field_validator("input_file", "output_file", mode="after")
    @classmethod
    def _abs_path(cls, value: str | None) -> str | None:
        return _resolve(value)


class RunScriptInput(_Paths):
    script: str = Field(..., min_length=1, max_length=500_000)
    args: list[str] | None = None
    working_dir: str | None = None
    timeout_seconds: int | None = None
    num_cores: int | None = None
    project_mode: bool = False
    job_prefix: str = "custom"
    dry_run: bool = False


class WorkspaceReadInput(_Paths):
    relative_path: str = Field(..., min_length=1, max_length=500)
    start_line: int = Field(default=1, ge=1)
    max_lines: int = Field(default=500, ge=1, le=20_000)
    max_bytes: int = Field(default=200_000, ge=1024, le=20_000_000)
