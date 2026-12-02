from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Cell = Annotated[int, Field(ge=0, le=11)]
Light = Annotated[float, Field(ge=0, le=10000)]
Arc = Annotated[list[Light], Field(min_length=12, max_length=12)]
Key = Annotated[str, Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9._:-]+$")]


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


class SegmentReading(Body):
    client_key: Key
    monitor_window: Cell
    cells: list[Cell] = Field(min_length=1, max_length=12)
    observed: list[Light] = Field(min_length=1, max_length=12)
    measured_at: list[AwareDatetime] = Field(min_length=1, max_length=12)
    window_start: float = Field(gt=0, le=10000)
    window_start_at: AwareDatetime
    window_end: float = Field(gt=0, le=10000)
    window_end_at: AwareDatetime
    supersedes: Key | None = None

    @model_validator(mode="after")
    def well_formed_segment(self):
        if not len(self.cells) == len(self.observed) == len(self.measured_at):
            raise ValueError("Every measured cell needs one reading and one measurement time")
        if len(set(self.cells)) != len(self.cells):
            raise ValueError("A segment cannot measure the same cell twice")
        if not self.window_start_at < self.window_end_at:
            raise ValueError("The monitor window must be read again after the segment starts")
        if any(not self.window_start_at <= stamp <= self.window_end_at for stamp in self.measured_at):
            raise ValueError("Cells are measured between the two monitor window readings")
        if self.supersedes == self.client_key:
            raise ValueError("A segment cannot replace itself")
        return self


class Signoff(Body):
    segments: list[Key] = Field(min_length=1, max_length=12)

    @model_validator(mode="after")
    def each_segment_once(self):
        if len(set(self.segments)) != len(self.segments):
            raise ValueError("List each signed segment once")
        return self
