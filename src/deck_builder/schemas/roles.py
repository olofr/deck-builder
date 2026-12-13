"""Asymmetric player role definitions and passive trigger schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from deck_builder.schemas.cards import EffectDef, Faction, _fmt_effect


class RoleTrigger(StrEnum):
    """Supported passive ability trigger points for asymmetric player roles."""

    ON_TURN_START = "on_turn_start"
    ON_FIRST_FACTION_PLAY = "on_first_faction_play"


class RoleDef(BaseModel):
    """Data-driven definition of an asymmetric cooperative player role."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    description: str = ""
    preferred_faction: Faction
    starter_deck: dict[str, int] = Field(min_length=1)
    passive_trigger: RoleTrigger = RoleTrigger.ON_TURN_START
    passive_faction: Faction | None = None
    passive_effects: list[EffectDef] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_role_constraints(self) -> RoleDef:
        for cid, count in self.starter_deck.items():
            if count <= 0:
                raise ValueError(f"Role '{self.id}' starter_deck count for '{cid}' must be > 0")
        if (
            self.passive_trigger == RoleTrigger.ON_FIRST_FACTION_PLAY
            and self.passive_faction is None
        ):
            raise ValueError(
                f"Role '{self.id}' with trigger 'on_first_faction_play' requires passive_faction"
            )
        return self

    def passive_summary(self) -> str:
        """Compact mechanical description of this role's passive ability."""
        if not self.passive_effects:
            return "No passive ability"
        eff_str = ", ".join(_fmt_effect(e) for e in self.passive_effects)
        if self.passive_trigger == RoleTrigger.ON_TURN_START:
            return f"Turn start: {eff_str}"
        if self.passive_trigger == RoleTrigger.ON_FIRST_FACTION_PLAY and self.passive_faction:
            return f"First {self.passive_faction.value} card each turn: {eff_str}"
        return eff_str


class RoleSetDef(BaseModel):
    """Collection of playable asymmetric roles loaded from a YAML content file."""

    name: str
    version: str = "0.1.0"
    roles: list[RoleDef] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> RoleSetDef:
        ids = [r.id for r in self.roles]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate role IDs found in RoleSetDef")
        return self

    def by_id(self) -> dict[str, RoleDef]:
        return {r.id: r for r in self.roles}
