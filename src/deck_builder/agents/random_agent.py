"""Tier 0 RandomValidAgent for fuzzing and state invariant verification."""

from __future__ import annotations

from deck_builder.agents.base import Agent
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.cards import CardDef


class RandomValidAgent(Agent):
    """Uniformly selects among legal actions (with optional bias away from immediate pass)."""

    name = "random"

    def __init__(self, pass_probability: float = 0.08) -> None:
        self.pass_probability = pass_probability

    def choose_action(
        self,
        state: GameState,
        legal_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> Action:
        if len(legal_actions) == 1:
            return legal_actions[0]
        non_pass = [a for a in legal_actions if a.action_type != ActionType.END_TURN]
        if non_pass and rng.randrange(100) >= int(self.pass_probability * 100):
            return rng.choice(non_pass)
        return rng.choice(legal_actions)
