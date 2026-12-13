"""Swappable Co-op interaction modules (Direct Assist, Shared Pool, Card Gifting)."""

from __future__ import annotations

from typing import Any, Protocol

from deck_builder.engine.state import GameState, PlayerState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.cards import CardDef, Faction


class CoopModule(Protocol):
    name: str

    def get_coop_actions(
        self, state: GameState, player: PlayerState, params: dict[str, Any]
    ) -> list[Action]: ...

    def get_gift_actions(
        self,
        state: GameState,
        player: PlayerState,
        buy_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> list[Action]: ...

    def apply_coop_action(
        self, state: GameState, player: PlayerState, action: Action, params: dict[str, Any]
    ) -> None: ...

    def faction_counts_in_play(
        self,
        state: GameState,
        player: PlayerState,
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> dict[Faction, int]: ...


def _count_factions(
    state: GameState,
    player: PlayerState,
    cards_by_id: dict[str, CardDef],
    cross_player_synergy: bool,
) -> dict[Faction, int]:
    counts: dict[Faction, int] = {}
    for c in player.in_play:
        f = cards_by_id[c.card_id].faction
        counts[f] = counts.get(f, 0) + 1
    for b in player.bases:
        f = cards_by_id[b.card_id].faction
        counts[f] = counts.get(f, 0) + 1
    if cross_player_synergy:
        # Teammates' active bases/outposts also contribute to triggering your ally abilities!
        for other in state.players:
            if other.player_id == player.player_id:
                continue
            for b in other.bases:
                f = cards_by_id[b.card_id].faction
                counts[f] = counts.get(f, 0) + 1
    return counts


class DirectAssistCoop:
    """Direct targeted assists + optional cross-player base faction synergy.

    Players can also withdraw from shared_trade_pool if a card (like Economy Bank) contributed to it.
    """

    name = "direct_assist"

    def get_coop_actions(
        self, state: GameState, player: PlayerState, params: dict[str, Any]
    ) -> list[Action]:
        if state.shared_trade_pool > 0:
            return [Action(action_type=ActionType.WITHDRAW_TRADE, amount=1)]
        return []

    def get_gift_actions(
        self,
        state: GameState,
        player: PlayerState,
        buy_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> list[Action]:
        return []

    def apply_coop_action(
        self, state: GameState, player: PlayerState, action: Action, params: dict[str, Any]
    ) -> None:
        if action.action_type == ActionType.WITHDRAW_TRADE:
            if state.shared_trade_pool < action.amount:
                raise ValueError("Insufficient trade in shared pool")
            state.shared_trade_pool -= action.amount
            player.trade += action.amount
            state.log(f"Withdraws {action.amount} Trade from shared pool")
        else:
            raise ValueError(f"Unsupported coop action for direct_assist: {action}")

    def faction_counts_in_play(
        self,
        state: GameState,
        player: PlayerState,
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> dict[Faction, int]:
        return _count_factions(
            state,
            player,
            cards_by_id,
            bool(params.get("cross_player_faction_synergy", True)),
        )


class SharedPoolCoop:
    """Allows players to bank Trade into a shared team pool and withdraw on allies' turns."""

    name = "shared_pool"

    def get_coop_actions(
        self, state: GameState, player: PlayerState, params: dict[str, Any]
    ) -> list[Action]:
        actions: list[Action] = []
        max_pool = int(params.get("max_shared_trade", 8))
        # Avoid meaningless deposit+withdraw ping-pong within the same turn via a lightweight guard
        if state.shared_trade_pool > 0 and "deposited_pool" not in state.turn_offered_recorded:
            actions.append(Action(action_type=ActionType.WITHDRAW_TRADE, amount=1))
        if (
            player.trade > 0
            and state.shared_trade_pool < max_pool
            and "withdrew_pool" not in state.turn_offered_recorded
        ):
            actions.append(Action(action_type=ActionType.DEPOSIT_TRADE, amount=1))
        return actions

    def get_gift_actions(
        self,
        state: GameState,
        player: PlayerState,
        buy_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> list[Action]:
        return []

    def apply_coop_action(
        self, state: GameState, player: PlayerState, action: Action, params: dict[str, Any]
    ) -> None:
        max_pool = int(params.get("max_shared_trade", 8))
        if action.action_type == ActionType.DEPOSIT_TRADE:
            if player.trade < action.amount or state.shared_trade_pool + action.amount > max_pool:
                raise ValueError("Cannot deposit trade to shared pool")
            player.trade -= action.amount
            state.shared_trade_pool += action.amount
            state.turn_offered_recorded.add("deposited_pool")
            state.telemetry.assists_given += 1
            state.log(
                f"Deposits {action.amount} Trade to shared pool (pool={state.shared_trade_pool})"
            )
        elif action.action_type == ActionType.WITHDRAW_TRADE:
            if state.shared_trade_pool < action.amount:
                raise ValueError("Insufficient trade in shared pool")
            state.shared_trade_pool -= action.amount
            player.trade += action.amount
            state.turn_offered_recorded.add("withdrew_pool")
            state.log(
                f"Withdraws {action.amount} Trade from shared pool (pool={state.shared_trade_pool})"
            )
        else:
            raise ValueError(f"Unsupported coop action: {action}")

    def faction_counts_in_play(
        self,
        state: GameState,
        player: PlayerState,
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> dict[Faction, int]:
        return _count_factions(
            state,
            player,
            cards_by_id,
            bool(params.get("cross_player_faction_synergy", True)),
        )


class CardGiftingCoop(DirectAssistCoop):
    """Allows players to purchase market cards directly into a teammate's discard pile."""

    name = "card_gifting"

    def get_gift_actions(
        self,
        state: GameState,
        player: PlayerState,
        buy_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        params: dict[str, Any],
    ) -> list[Action]:
        if len(state.players) <= 1:
            return []
        max_gifts = int(params.get("max_gifts_per_turn", 1))
        if player.gifts_this_turn >= max_gifts:
            return []
        surcharge = int(params.get("gift_cost_surcharge", 0))

        gifts: list[Action] = []
        for act in buy_actions:
            if act.action_type != ActionType.BUY_MARKET or act.card_id is None:
                continue
            total_cost = cards_by_id[act.card_id].cost + surcharge
            if player.trade < total_cost:
                continue
            for other in state.players:
                if other.player_id == player.player_id:
                    continue
                gifts.append(
                    Action(
                        action_type=ActionType.BUY_FOR_ALLY,
                        card_index=act.card_index,
                        card_id=act.card_id,
                        target_player=other.player_id,
                    )
                )
        return gifts
