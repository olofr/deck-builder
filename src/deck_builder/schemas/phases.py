"""Multi-phase scenario progression schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class PhaseTransitionKind(StrEnum):
    """Condition that advances a scenario from one phase to the next."""

    FIXED_ROUNDS = "fixed_rounds"
    PROGRESS_TARGET = "progress_target"


class PhaseDef(BaseModel):
    """One act/stage in a multi-phase cooperative scenario."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    description: str = ""
    transition_kind: PhaseTransitionKind
    duration_rounds: int | None = Field(default=None, ge=1)
    target_progress_base: int = Field(default=0, ge=0)
    target_progress_per_player: int = Field(default=0, ge=0)
    allow_market_buy: bool = True
    carryover_progress_divisor: int = Field(default=0, ge=0)
    carryover_progress_cap: int = Field(default=0, ge=0)
    improvise_cover_cost: int = Field(default=2, ge=0)
    improvise_cover_amount: int = Field(default=2, ge=0)
    cool_threat_cost: int = Field(default=3, ge=0)
    cool_threat_amount: int = Field(default=1, ge=0)

    @model_validator(mode="after")
    def validate_transition_fields(self) -> PhaseDef:
        if self.transition_kind == PhaseTransitionKind.FIXED_ROUNDS:
            if self.duration_rounds is None or self.duration_rounds <= 0:
                raise ValueError(f"Phase '{self.id}' with FIXED_ROUNDS requires duration_rounds")
        elif self.transition_kind == PhaseTransitionKind.PROGRESS_TARGET:
            if self.target_progress_base + self.target_progress_per_player <= 0:
                raise ValueError(
                    f"Phase '{self.id}' with PROGRESS_TARGET requires positive target progress"
                )
        return self

    def target_progress(self, num_players: int) -> int:
        if self.transition_kind != PhaseTransitionKind.PROGRESS_TARGET:
            return 0
        return self.target_progress_base + self.target_progress_per_player * num_players


class PhaseSetDef(BaseModel):
    """Ordered sequence of phases defining a multi-act scenario."""

    name: str
    version: str = "0.1.0"
    phases: list[PhaseDef] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> PhaseSetDef:
        ids = [p.id for p in self.phases]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate phase IDs found in PhaseSetDef")
        return self

    def by_id(self) -> dict[str, PhaseDef]:
        return {p.id: p for p in self.phases}
