"""Base interface for all bots and human playtest adapters."""

from __future__ import annotations

from abc import ABC, abstractmethod

from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState
from deck_builder.schemas.actions import Action
from deck_builder.schemas.cards import CardDef


class Agent(ABC):
    """Unified decision contract shared by bots and interactive CLI players."""

    name: str = "agent"

    @abstractmethod
    def choose_action(
        self,
        state: GameState,
        legal_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> Action:
        """Pick one action from legal_actions."""
