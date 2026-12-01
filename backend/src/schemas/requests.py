from pydantic import BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints
from typing import Annotated

from src.constants.workflow import Decision
from src.business.profiles import FEATURES

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Identifier = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
RunId = Annotated[str, StringConstraints(min_length=36, max_length=36)]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Request):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class Import(Request):
    name: Name
    csv: Annotated[str, StringConstraints(min_length=1, max_length=1_000_000)]


class Remeasurement(Request):
    sample_id: Identifier
    thickness: FiniteFloat = Field(ge=0.1, le=3)
    channel: FiniteFloat = Field(ge=0.2, le=8)
    depth: FiniteFloat = Field(ge=0.05, le=2)
    rebound: FiniteFloat = Field(ge=1, le=65)
    offset: FiniteFloat = Field(ge=0, le=2)

    def as_values(self):
        return {"sample_id": self.sample_id, **{key: float(getattr(self, key)) for key in FEATURES}}


class RunRequest(Request):
    dataset_id: RunId
    label: Name
    parameter: FiniteFloat
    base_run_id: RunId | None = None
    remeasurement: Annotated[list[Remeasurement], Field(max_length=60)] = Field(default_factory=list)


class PressOpen(Request):
    sample_id: Identifier
    dataset_id: RunId | None = None
    parameter: FiniteFloat | None = None
    remeasurement: Annotated[list[Remeasurement], Field(max_length=60)] = Field(default_factory=list)


class ReviewRequest(Request):
    decision: Decision
    samples: Annotated[list[Annotated[str, StringConstraints(min_length=1, max_length=120)]], Field(max_length=500)]
    note: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=1000)]
