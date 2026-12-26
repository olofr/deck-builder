"""Modular ruleset configuration schema."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class RulesetConfig(BaseModel):
    """Selects and parameterizes swappable game mechanic modules."""

    name: str
    description: str = ""
    num_players: int = Field(default=2, ge=1, le=4)
    starting_team_hp: int = Field(default=30, ge=1)
    team_hp_per_player: int = Field(default=10, ge=0)
    max_team_hp: int = Field(default=60, ge=1)
    hand_size: int = Field(default=5, ge=1, le=10)
    max_rounds: int = Field(default=25, ge=1)
    max_actions_per_turn: int = Field(default=60, ge=5)
    max_threat: int = Field(default=12, ge=1)

    # Swappable subsystem modules
    economy_module: Literal["play_whole_hand", "energy_gated"] = "play_whole_hand"
    economy_params: dict[str, Any] = Field(default_factory=dict)

    market_module: Literal["trade_row", "fixed_supply"] = "trade_row"
    market_params: dict[str, Any] = Field(default_factory=lambda: {"row_size": 5})

    cycling_module: Literal["standard_reshuffle", "no_shuffle_stack"] = "standard_reshuffle"

    turn_order_module: Literal["sequential", "turn_order_deck"] = "sequential"

    coop_module: Literal["direct_assist", "shared_pool", "card_gifting"] = "direct_assist"
    coop_params: dict[str, Any] = Field(
        default_factory=lambda: {"cross_player_faction_synergy": True}
    )

    identity_module: Literal["symmetric", "asymmetric_roles"] = "symmetric"
    identity_params: dict[str, Any] = Field(default_factory=dict)

    phase_module: Literal["single_stage", "multi_phase"] = "single_stage"
    phase_params: dict[str, Any] = Field(default_factory=dict)

    # Optional scenario content pack overrides (defaults to core_* files when None)
    cards_file: str | None = None
    adversaries_file: str | None = None
    default_adversary_id: str | None = None
    roles_file: str | None = None
    phases_file: str | None = None
    theme_id: str = "abstract"

    def initial_team_hp(self) -> int:
        return min(
            self.max_team_hp, self.starting_team_hp + self.team_hp_per_player * self.num_players
        )
