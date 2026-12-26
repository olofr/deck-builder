"""Lightweight immutable action definitions shared by engine, bots, and CLI."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class ActionType(StrEnum):
    PLAY_CARD = "play_card"
    ACTIVATE_SCRAP = "activate_scrap"
    BUY_MARKET = "buy_market"
    BUY_ALWAYS_AVAILABLE = "buy_always_available"
    BUY_FOR_ALLY = "buy_for_ally"
    DEPOSIT_TRADE = "deposit_trade"
    WITHDRAW_TRADE = "withdraw_trade"
    BRIBE_COVER = "bribe_cover"
    COOL_HEAT = "cool_heat"
    END_TURN = "end_turn"


@dataclass(frozen=True, slots=True)
class Action:
    """Discrete legal action emitted by the engine and selected by an agent."""

    action_type: ActionType
    card_index: int | None = None
    card_id: str | None = None
    target_player: int | None = None
    amount: int = 0

    def label(self) -> str:
        if self.action_type == ActionType.PLAY_CARD:
            tgt = f" -> P{self.target_player}" if self.target_player is not None else ""
            return f"Play {self.card_id} (hand[{self.card_index}]){tgt}"
        if self.action_type == ActionType.ACTIVATE_SCRAP:
            tgt = f" -> P{self.target_player}" if self.target_player is not None else ""
            return f"Scrap {self.card_id} (in_play[{self.card_index}]){tgt}"
        if self.action_type == ActionType.BUY_MARKET:
            return f"Buy {self.card_id} (market[{self.card_index}])"
        if self.action_type == ActionType.BUY_ALWAYS_AVAILABLE:
            return f"Buy {self.card_id} (basic supply)"
        if self.action_type == ActionType.BUY_FOR_ALLY:
            return f"Gift {self.card_id} (market[{self.card_index}]) -> P{self.target_player}"
        if self.action_type == ActionType.DEPOSIT_TRADE:
            return f"Deposit {self.amount} Trade to Shared Pool"
        if self.action_type == ActionType.WITHDRAW_TRADE:
            return f"Withdraw {self.amount} Trade from Shared Pool"
        if self.action_type == ActionType.BRIBE_COVER:
            return f"Spend {self.amount} Trade -> Improvised Cover"
        if self.action_type == ActionType.COOL_HEAT:
            return f"Spend {self.amount} Trade -> Reduce Threat"
        return "End Turn"
