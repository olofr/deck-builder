"""Adversary / Boss and intent schemas."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator


class IntentEffectKind(StrEnum):
    """Atomic adversary action primitives."""

    ATTACK_TEAM = "attack_team"
    DESTROY_BASE = "destroy_base"
    ADD_CLUTTER = "add_clutter"
    RAISE_THREAT = "raise_threat"
    HEAL_SELF = "heal_self"
    WIPE_MARKET = "wipe_market"


class AdversaryEffectDef(BaseModel):
    """One effect resolved during an adversary intent."""

    kind: IntentEffectKind
    amount: int = Field(ge=1)


class AdversaryIntentDef(BaseModel):
    """A named adversary intent card/action, optionally scoped to specific scenario phases."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    phases: list[str] = Field(default_factory=list)
    effects: list[AdversaryEffectDef] = Field(min_length=1)

    def summary_text(self) -> str:
        labels = {
            IntentEffectKind.ATTACK_TEAM: "Attack",
            IntentEffectKind.DESTROY_BASE: "Siege",
            IntentEffectKind.ADD_CLUTTER: "Clutter",
            IntentEffectKind.RAISE_THREAT: "+Threat",
            IntentEffectKind.HEAL_SELF: "Heal",
            IntentEffectKind.WIPE_MARKET: "WipeMarket",
        }
        return ", ".join(f"{labels[e.kind]} {e.amount}" for e in self.effects)


class AdversaryDef(BaseModel):
    """Boss / encounter adversary definition."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    base_hp: int = Field(ge=1)
    hp_per_player: int = Field(default=15, ge=0)
    escalation_interval: int = Field(default=3, ge=1)
    escalation_damage: int = Field(default=1, ge=0)
    clutter_card_id: str | None = None
    intents: list[AdversaryIntentDef] = Field(min_length=1)

    def total_hp(self, num_players: int) -> int:
        return self.base_hp + self.hp_per_player * num_players


class AdversarySetDef(BaseModel):
    """Collection of adversaries loaded from a content file."""

    name: str
    version: str = "0.1.0"
    adversaries: list[AdversaryDef] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_unique_ids(self) -> AdversarySetDef:
        ids = [a.id for a in self.adversaries]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate adversary IDs found")
        return self

    def by_id(self) -> dict[str, AdversaryDef]:
        return {a.id: a for a in self.adversaries}
