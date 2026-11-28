"""Core deterministic game engine exports."""

from deck_builder.engine.engine import GameEngine
from deck_builder.engine.hooks import EventType, GameEvent, HookBus
from deck_builder.engine.invariants import InvariantViolation, assert_invariants
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import (
    AdversaryState,
    BaseInstance,
    CardInstance,
    GameState,
    GameTelemetry,
    MarketState,
    PlayerState,
)

__all__ = [
    "AdversaryState",
    "BaseInstance",
    "CardInstance",
    "DeterministicRNG",
    "EventType",
    "GameEngine",
    "GameEvent",
    "GameState",
    "GameTelemetry",
    "HookBus",
    "InvariantViolation",
    "MarketState",
    "PlayerState",
    "assert_invariants",
]
