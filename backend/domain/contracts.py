from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

Cell = Annotated[int, Field(ge=0, le=11)]
Light = Annotated[float, Field(ge=0, le=10000)]
Arc = Annotated[list[Light], Field(min_length=12, max_length=12)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)


class SceneInput(Body):
    code: str = Field(pattern=r"^[A-Z0-9-]{3,30}$")
    baseline: Arc
    target: Arc
    bright_windows: list[Cell] = Field(min_length=1, max_length=11)

    @model_validator(mode="after")
    def physically_valid(self):
        if len(set(self.bright_windows)) != len(self.bright_windows):
            raise ValueError("Declare each protected window once")
        if any(b <= 0 or not 0 <= t <= b for b, t in zip(self.baseline, self.target, strict=True)):
            raise ValueError("Paper attenuation cannot make a target brighter than the baseline")
        if any(self.target[i] < 0.92 * self.baseline[i] for i in self.bright_windows):
            raise ValueError("A protected bright window must retain at least 92 percent of its baseline")
        return self


class Placement(Body):
    paper_id: int = Field(ge=1)
    anchor: Cell


class ArrangementInput(Body):
    placements: list[Placement] = Field(min_length=1, max_length=8)


class Readback(Body):
    observed: Arc
