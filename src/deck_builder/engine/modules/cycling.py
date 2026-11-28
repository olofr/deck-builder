"""Swappable Deck Cycling modules (Standard Reshuffle vs. No-Shuffle Stack)."""

from __future__ import annotations

from typing import Protocol

from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import CardInstance, GameState, PlayerState


class CyclingModule(Protocol):
    name: str

    def draw_cards(
        self, state: GameState, player: PlayerState, count: int, rng: DeterministicRNG
    ) -> list[CardInstance]: ...


class StandardReshuffleCycling:
    """Standard cycling: shuffle the discard pile whenever the draw pile runs dry."""

    name = "standard_reshuffle"

    def draw_cards(
        self, state: GameState, player: PlayerState, count: int, rng: DeterministicRNG
    ) -> list[CardInstance]:
        drawn: list[CardInstance] = []
        for _ in range(count):
            if not player.draw_pile:
                if not player.discard_pile:
                    break
                player.draw_pile = player.discard_pile
                player.discard_pile = []
                rng.shuffle(player.draw_pile)
            card = player.draw_pile.pop()
            card.ally_triggered = False
            player.hand.append(card)
            state.telemetry.inc(state.telemetry.card_drawn, card.card_id)
            drawn.append(card)
        return drawn


class NoShuffleStackCycling:
    """No-shuffle cycling: flip discard pile onto draw pile preserving discard order."""

    name = "no_shuffle_stack"

    def draw_cards(
        self, state: GameState, player: PlayerState, count: int, rng: DeterministicRNG
    ) -> list[CardInstance]:
        drawn: list[CardInstance] = []
        for _ in range(count):
            if not player.draw_pile:
                if not player.discard_pile:
                    break
                # First-discarded card becomes top of draw pile (last element popped)
                player.draw_pile = list(reversed(player.discard_pile))
                player.discard_pile = []
            card = player.draw_pile.pop()
            card.ally_triggered = False
            player.hand.append(card)
            state.telemetry.inc(state.telemetry.card_drawn, card.card_id)
            drawn.append(card)
        return drawn
