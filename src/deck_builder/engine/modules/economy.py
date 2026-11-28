"""Swappable Economy rule modules (play-whole-hand vs. energy-gated)."""

from __future__ import annotations

from typing import Any, Protocol

from deck_builder.engine.state import GameState, PlayerState
from deck_builder.schemas.cards import CardDef, CardType


class EconomyModule(Protocol):
    name: str

    def on_turn_start(
        self, state: GameState, player: PlayerState, params: dict[str, Any]
    ) -> None: ...

    def can_play_card(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> bool: ...

    def on_card_played(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> None: ...


class PlayWholeHandEconomy:
    """Play-whole-hand economy: all non-clutter cards in hand can be played freely."""

    name = "play_whole_hand"

    def on_turn_start(self, state: GameState, player: PlayerState, params: dict[str, Any]) -> None:
        player.energy = 0

    def can_play_card(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> bool:
        return card_def.card_type != CardType.CLUTTER

    def on_card_played(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> None:
        return None


class EnergyGatedEconomy:
    """Energy-gated economy: fixed Energy per turn, cards spend play_cost when played."""

    name = "energy_gated"

    def on_turn_start(self, state: GameState, player: PlayerState, params: dict[str, Any]) -> None:
        player.energy = int(params.get("energy_per_turn", 3))

    def can_play_card(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> bool:
        if card_def.card_type == CardType.CLUTTER:
            return False
        return player.energy >= card_def.play_cost

    def on_card_played(
        self, state: GameState, player: PlayerState, card_def: CardDef, params: dict[str, Any]
    ) -> None:
        player.energy -= card_def.play_cost
