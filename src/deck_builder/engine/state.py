"""Lightweight, serializable GameState structures optimized for fast simulation."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Literal


@dataclass(slots=True)
class CardInstance:
    """A single physical card instance tracked by unique integer UID."""

    uid: int
    card_id: str
    ally_triggered: bool = False


@dataclass(slots=True)
class BaseInstance:
    """A persistent Base or Outpost currently in play."""

    uid: int
    card_id: str
    current_defense: int
    ally_triggered: bool = False


@dataclass(slots=True)
class PlayerState:
    """State for one cooperative player."""

    player_id: int
    draw_pile: list[CardInstance] = field(default_factory=list)
    hand: list[CardInstance] = field(default_factory=list)
    in_play: list[CardInstance] = field(default_factory=list)
    bases: list[BaseInstance] = field(default_factory=list)
    discard_pile: list[CardInstance] = field(default_factory=list)
    trade: int = 0
    energy: int = 0
    pending_bonus_trade: int = 0
    pending_bonus_combat: int = 0
    actions_taken_this_turn: int = 0
    role_id: str | None = None
    role_passive_used_this_turn: bool = False
    gifts_this_turn: int = 0

    def all_deck_card_ids(self) -> list[str]:
        return (
            [c.card_id for c in self.draw_pile]
            + [c.card_id for c in self.hand]
            + [c.card_id for c in self.in_play]
            + [b.card_id for b in self.bases]
            + [c.card_id for c in self.discard_pile]
        )


@dataclass(slots=True)
class MarketState:
    """Shared card market state supporting both trade-row and fixed-supply modules."""

    trade_deck: list[CardInstance] = field(default_factory=list)
    trade_row: list[CardInstance] = field(default_factory=list)
    fixed_piles: dict[str, list[CardInstance]] = field(default_factory=dict)
    always_available_id: str | None = None


@dataclass(slots=True)
class AdversaryState:
    """Boss / encounter adversary state."""

    adversary_id: str
    hp: int
    max_hp: int
    threat: int = 0
    intent_deck: list[str] = field(default_factory=list)
    intent_discard: list[str] = field(default_factory=list)
    next_intent_id: str = ""


@dataclass(slots=True)
class GameTelemetry:
    """In-game counters collected with minimal overhead for card balance analytics."""

    card_offered: dict[str, int] = field(default_factory=dict)
    card_acquired: dict[str, int] = field(default_factory=dict)
    card_acquired_rounds: dict[str, list[int]] = field(default_factory=dict)
    card_drawn: dict[str, int] = field(default_factory=dict)
    card_played: dict[str, int] = field(default_factory=dict)
    card_scrapped: dict[str, int] = field(default_factory=dict)
    ally_triggers_fired: dict[str, int] = field(default_factory=dict)
    damage_dealt_total: int = 0
    damage_blocked_total: int = 0
    healing_done_total: int = 0
    assists_given: int = 0
    gifts_given: int = 0
    role_passives_triggered: int = 0

    def inc(self, bucket: dict[str, int], key: str, delta: int = 1) -> None:
        bucket[key] = bucket.get(key, 0) + delta


@dataclass(slots=True)
class GameState:
    """Complete deterministic state of a collaborative deck-builder match."""

    seed: int
    round_num: int
    turn_queue: list[str]
    active_actor: str
    players: list[PlayerState]
    team_hp: int
    max_team_hp: int
    team_shield: int
    shared_trade_pool: int
    market: MarketState
    adversary: AdversaryState
    trash: list[CardInstance] = field(default_factory=list)
    next_uid: int = 0
    status: Literal["ongoing", "victory", "defeat"] = "ongoing"
    end_reason: str = ""
    record_log: bool = False
    event_log: list[str] = field(default_factory=list)
    telemetry: GameTelemetry = field(default_factory=GameTelemetry)
    turn_offered_recorded: set[str] = field(default_factory=set)
    phase_index: int = 0
    phase_id: str = ""
    phase_round: int = 1
    phase_progress: int = 0
    phase_target: int = 0
    phase_completed_all: bool = False

    def allocate_card(self, card_id: str) -> CardInstance:
        uid = self.next_uid
        self.next_uid += 1
        return CardInstance(uid=uid, card_id=card_id)

    def log(self, message: str) -> None:
        if self.record_log:
            phase_prefix = f" {self.phase_id.upper()}" if self.phase_id else ""
            self.event_log.append(
                f"[R{self.round_num}{phase_prefix} {self.active_actor}] {message}"
            )

    def active_player_index(self) -> int | None:
        if self.active_actor.startswith("P"):
            return int(self.active_actor[1:])
        return None

    def active_player(self) -> PlayerState:
        idx = self.active_player_index()
        if idx is None:
            raise RuntimeError(f"Active actor '{self.active_actor}' is not a player")
        return self.players[idx]

    def to_canonical_dict(self) -> dict:
        """JSON-serializable snapshot for replay checks and determinism hashing."""
        return {
            "seed": self.seed,
            "round_num": self.round_num,
            "phase_index": self.phase_index,
            "phase_id": self.phase_id,
            "phase_round": self.phase_round,
            "phase_progress": self.phase_progress,
            "phase_target": self.phase_target,
            "phase_completed_all": self.phase_completed_all,
            "turn_queue": list(self.turn_queue),
            "active_actor": self.active_actor,
            "team_hp": self.team_hp,
            "max_team_hp": self.max_team_hp,
            "team_shield": self.team_shield,
            "shared_trade_pool": self.shared_trade_pool,
            "status": self.status,
            "end_reason": self.end_reason,
            "next_uid": self.next_uid,
            "adversary": {
                "id": self.adversary.adversary_id,
                "hp": self.adversary.hp,
                "max_hp": self.adversary.max_hp,
                "threat": self.adversary.threat,
                "next_intent_id": self.adversary.next_intent_id,
                "intent_deck": list(self.adversary.intent_deck),
                "intent_discard": list(self.adversary.intent_discard),
            },
            "players": [
                {
                    "id": p.player_id,
                    "role_id": p.role_id,
                    "role_passive_used": p.role_passive_used_this_turn,
                    "gifts_this_turn": p.gifts_this_turn,
                    "trade": p.trade,
                    "energy": p.energy,
                    "pending_bonus_trade": p.pending_bonus_trade,
                    "pending_bonus_combat": p.pending_bonus_combat,
                    "draw_pile": [(c.uid, c.card_id) for c in p.draw_pile],
                    "hand": [(c.uid, c.card_id) for c in p.hand],
                    "in_play": [(c.uid, c.card_id, c.ally_triggered) for c in p.in_play],
                    "bases": [
                        (b.uid, b.card_id, b.current_defense, b.ally_triggered) for b in p.bases
                    ],
                    "discard_pile": [(c.uid, c.card_id) for c in p.discard_pile],
                }
                for p in self.players
            ],
            "market": {
                "trade_row": [(c.uid, c.card_id) for c in self.market.trade_row],
                "trade_deck_len": len(self.market.trade_deck),
                "fixed_piles": {
                    k: [c.uid for c in v] for k, v in sorted(self.market.fixed_piles.items())
                },
            },
            "trash": [(c.uid, c.card_id) for c in self.trash],
        }

    def state_hash(self) -> str:
        raw = json.dumps(self.to_canonical_dict(), sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
        return hashlib.sha256(raw).hexdigest()[:16]
