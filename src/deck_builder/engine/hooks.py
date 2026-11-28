"""Event hook bus for extensible mechanics, passives, and telemetry listeners."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class EventType(StrEnum):
    ON_TURN_START = "on_turn_start"
    ON_CARD_PLAYED = "on_card_played"
    ON_CARD_ACQUIRED = "on_card_acquired"
    ON_CARD_SCRAPPED = "on_card_scrapped"
    ON_DAMAGE_DEALT = "on_damage_dealt"
    ON_ALLY_ASSISTED = "on_ally_assisted"
    ON_ROUND_END = "on_round_end"


@dataclass(slots=True)
class GameEvent:
    event_type: EventType
    player_id: int | None = None
    card_id: str | None = None
    amount: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)


HookHandler = Callable[[Any, GameEvent], None]


class HookBus:
    """Minimal synchronous event dispatcher."""

    def __init__(self) -> None:
        self._listeners: dict[EventType, list[HookHandler]] = {e: [] for e in EventType}

    def subscribe(self, event_type: EventType, handler: HookHandler) -> None:
        self._listeners[event_type].append(handler)

    def emit(self, state: Any, event: GameEvent) -> None:
        for handler in self._listeners[event.event_type]:
            handler(state, event)
