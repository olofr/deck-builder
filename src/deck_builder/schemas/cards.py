"""Card, faction, and composable effect schemas."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class Faction(StrEnum):
    """Literal mechanical and scenario specialty factions for same-faction synergy triggers."""

    NEUTRAL = "neutral"
    OFFENSE = "offense"
    ECONOMY = "economy"
    UTILITY = "utility"
    DEFENSE = "defense"
    CREW = "crew"
    TECH = "tech"
    INSIDER = "insider"
    ESCAPE = "escape"


class CardType(StrEnum):
    """Card structural category."""

    ACTION = "action"
    BASE = "base"
    OUTPOST = "outpost"
    CLUTTER = "clutter"


class EffectKind(StrEnum):
    """Atomic, composable effect primitives."""

    GAIN_TRADE = "gain_trade"
    GAIN_COMBAT = "gain_combat"
    GAIN_SHIELD = "gain_shield"
    HEAL_TEAM = "heal_team"
    DRAW = "draw"
    ALLY_DRAW = "ally_draw"
    ALLY_TRADE = "ally_trade"
    ALLY_COMBAT = "ally_combat"
    SCRAP_HAND_OR_DISCARD = "scrap_hand_or_discard"
    CONTRIBUTE_TRADE_POOL = "contribute_trade_pool"
    CONTRIBUTE_COMBAT_POOL = "contribute_combat_pool"
    REDUCE_THREAT = "reduce_threat"
    GAIN_ENERGY = "gain_energy"


EffectTarget = Literal["self", "ally", "all_allies", "team", "adversary"]


class EffectDef(BaseModel):
    """A single declarative effect primitive attached to a card."""

    kind: EffectKind
    amount: int = Field(ge=1)
    target: EffectTarget = "self"


class CardDef(BaseModel):
    """Data-driven definition of a playable or persistent card."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    faction: Faction = Faction.NEUTRAL
    card_type: CardType = CardType.ACTION
    cost: int = Field(default=0, ge=0)
    play_cost: int = Field(default=1, ge=0)
    defense: int = Field(default=0, ge=0)
    copies_in_market: int = Field(default=0, ge=0)
    tags: list[str] = Field(default_factory=list)
    primary_effects: list[EffectDef] = Field(default_factory=list)
    phase_effects: dict[str, list[EffectDef]] = Field(default_factory=dict)
    ally_effects: list[EffectDef] = Field(default_factory=list)
    scrap_effects: list[EffectDef] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_card_type_constraints(self) -> CardDef:
        if self.card_type in (CardType.BASE, CardType.OUTPOST) and self.defense <= 0:
            raise ValueError(f"{self.id}: BASE/OUTPOST cards must have defense > 0")
        if self.card_type in (CardType.ACTION, CardType.CLUTTER) and self.defense != 0:
            raise ValueError(f"{self.id}: ACTION/CLUTTER cards must have defense == 0")
        return self

    def summary_text(self) -> str:
        """Compact one-line mechanical summary for CLI display."""
        parts: list[str] = []
        if self.primary_effects:
            parts.append(", ".join(_fmt_effect(e) for e in self.primary_effects))
        for phase_id, effs in self.phase_effects.items():
            if effs:
                eff_str = ", ".join(_fmt_effect(e) for e in effs)
                parts.append(f"[{phase_id.title()}]: {eff_str}")
        if self.ally_effects:
            ally_str = ", ".join(_fmt_effect(e) for e in self.ally_effects)
            parts.append(f"Ally({self.faction.value}): {ally_str}")
        if self.scrap_effects:
            scrap_str = ", ".join(_fmt_effect(e) for e in self.scrap_effects)
            parts.append(f"Scrap: {scrap_str}")
        if self.defense > 0:
            kind = "Outpost" if self.card_type == CardType.OUTPOST else "Base"
            parts.insert(0, f"{kind} Def {self.defense}")
        return " | ".join(parts) if parts else "No effect"


def _fmt_effect(effect: EffectDef) -> str:
    labels = {
        EffectKind.GAIN_TRADE: f"+{effect.amount} Trade",
        EffectKind.GAIN_COMBAT: f"+{effect.amount} Combat",
        EffectKind.GAIN_SHIELD: f"+{effect.amount} Shield",
        EffectKind.HEAL_TEAM: f"+{effect.amount} TeamHP",
        EffectKind.DRAW: f"Draw {effect.amount}",
        EffectKind.ALLY_DRAW: f"Ally Draw {effect.amount}",
        EffectKind.ALLY_TRADE: f"Ally +{effect.amount} Trade",
        EffectKind.ALLY_COMBAT: f"Ally +{effect.amount} Combat",
        EffectKind.SCRAP_HAND_OR_DISCARD: f"Scrap {effect.amount} Card",
        EffectKind.CONTRIBUTE_TRADE_POOL: f"+{effect.amount} PoolTrade",
        EffectKind.CONTRIBUTE_COMBAT_POOL: f"+{effect.amount} PoolCombat",
        EffectKind.REDUCE_THREAT: f"-{effect.amount} Threat",
        EffectKind.GAIN_ENERGY: f"+{effect.amount} Energy",
    }
    return labels[effect.kind]


class CardSetDef(BaseModel):
    """A complete card pool including starter deck and market definitions."""

    name: str
    version: str = "0.1.0"
    starter_deck: dict[str, int]
    always_available_card_id: str | None = None
    cards: list[CardDef]

    @model_validator(mode="after")
    def validate_references(self) -> CardSetDef:
        ids = [c.id for c in self.cards]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate card IDs found in CardSetDef")
        id_set = set(ids)
        for cid, count in self.starter_deck.items():
            if cid not in id_set:
                raise ValueError(f"starter_deck references unknown card_id: {cid}")
            if count <= 0:
                raise ValueError(f"starter_deck count for {cid} must be > 0")
        if self.always_available_card_id and self.always_available_card_id not in id_set:
            raise ValueError(
                f"always_available_card_id references unknown card_id: "
                f"{self.always_available_card_id}"
            )
        return self

    def by_id(self) -> dict[str, CardDef]:
        return {c.id: c for c in self.cards}
