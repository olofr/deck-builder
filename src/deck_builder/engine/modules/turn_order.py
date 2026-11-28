"""Swappable Turn Order modules (Sequential vs. Randomized Turn-Order Deck)."""

from __future__ import annotations

from typing import Protocol

from deck_builder.engine.rng import DeterministicRNG


class TurnOrderModule(Protocol):
    name: str

    def build_round_queue(self, num_players: int, rng: DeterministicRNG) -> list[str]: ...


class SequentialTurnOrder:
    """Fixed round order: P0 -> P1 -> ... -> Adversary."""

    name = "sequential"

    def build_round_queue(self, num_players: int, rng: DeterministicRNG) -> list[str]:
        return [f"P{i}" for i in range(num_players)] + ["ADV"]


class TurnOrderDeck:
    """Shuffled turn-order deck rebuilt at the start of each round."""

    name = "turn_order_deck"

    def build_round_queue(self, num_players: int, rng: DeterministicRNG) -> list[str]:
        queue = [f"P{i}" for i in range(num_players)] + ["ADV"]
        rng.shuffle(queue)
        return queue
