"""Swappable Market rule modules (Rotating Trade Row vs. Fixed Supply)."""

from __future__ import annotations

from typing import Any, Protocol

from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import CardInstance, GameState, PlayerState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.cards import CardDef, CardSetDef


class MarketModule(Protocol):
    name: str

    def setup_market(
        self,
        state: GameState,
        card_set: CardSetDef,
        rng: DeterministicRNG,
        params: dict[str, Any],
    ) -> None: ...

    def get_buy_actions(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> list[Action]: ...

    def buy_card(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> CardInstance: ...

    def wipe_market(self, state: GameState, amount: int, rng: DeterministicRNG) -> None: ...

    def affordable_card_ids(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> set[str]: ...


class TradeRowMarket:
    """Rotating face-up trade row refilled from a shared Trade Deck + unlimited basic card."""

    name = "trade_row"

    def setup_market(
        self,
        state: GameState,
        card_set: CardSetDef,
        rng: DeterministicRNG,
        params: dict[str, Any],
    ) -> None:
        row_size = int(params.get("row_size", 5))
        deck: list[CardInstance] = []
        for card in card_set.cards:
            for _ in range(card.copies_in_market):
                deck.append(state.allocate_card(card.id))
        rng.shuffle(deck)
        state.market.trade_deck = deck
        state.market.trade_row = []
        state.market.fixed_piles = {}
        state.market.always_available_id = card_set.always_available_card_id
        for _ in range(row_size):
            if state.market.trade_deck:
                state.market.trade_row.append(state.market.trade_deck.pop())

    def get_buy_actions(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> list[Action]:
        actions: list[Action] = []
        for idx, inst in enumerate(state.market.trade_row):
            cdef = cards_by_id[inst.card_id]
            if player.trade >= cdef.cost:
                actions.append(
                    Action(
                        action_type=ActionType.BUY_MARKET,
                        card_index=idx,
                        card_id=inst.card_id,
                    )
                )
        always_id = state.market.always_available_id
        if always_id is not None:
            cdef = cards_by_id[always_id]
            if player.trade >= cdef.cost:
                actions.append(
                    Action(
                        action_type=ActionType.BUY_ALWAYS_AVAILABLE,
                        card_id=always_id,
                    )
                )
        return actions

    def buy_card(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> CardInstance:
        if action.action_type == ActionType.BUY_ALWAYS_AVAILABLE:
            always_id = state.market.always_available_id
            if always_id is None or action.card_id != always_id:
                raise ValueError("Invalid BUY_ALWAYS_AVAILABLE action")
            cdef = cards_by_id[always_id]
            if player.trade < cdef.cost:
                raise ValueError("Insufficient trade")
            player.trade -= cdef.cost
            return state.allocate_card(always_id)

        if action.action_type != ActionType.BUY_MARKET or action.card_index is None:
            raise ValueError(f"Unsupported buy action: {action}")
        inst = state.market.trade_row[action.card_index]
        cdef = cards_by_id[inst.card_id]
        if player.trade < cdef.cost:
            raise ValueError("Insufficient trade")
        player.trade -= cdef.cost
        bought = state.market.trade_row.pop(action.card_index)
        if state.market.trade_deck:
            state.market.trade_row.insert(action.card_index, state.market.trade_deck.pop())
        return bought

    def wipe_market(self, state: GameState, amount: int, rng: DeterministicRNG) -> None:
        for _ in range(amount):
            if not state.market.trade_row:
                break
            removed = state.market.trade_row.pop(0)
            state.trash.append(removed)
            if state.market.trade_deck:
                state.market.trade_row.append(state.market.trade_deck.pop())

    def affordable_card_ids(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> set[str]:
        offered: set[str] = set()
        for inst in state.market.trade_row:
            if player.trade >= cards_by_id[inst.card_id].cost:
                offered.add(inst.card_id)
        always_id = state.market.always_available_id
        if always_id is not None and player.trade >= cards_by_id[always_id].cost:
            offered.add(always_id)
        return offered


class FixedSupplyMarket:
    """Fixed supply piles: every market card type stays available while copies remain."""

    name = "fixed_supply"

    def setup_market(
        self,
        state: GameState,
        card_set: CardSetDef,
        rng: DeterministicRNG,
        params: dict[str, Any],
    ) -> None:
        piles: dict[str, list[CardInstance]] = {}
        for card in card_set.cards:
            if card.copies_in_market > 0:
                piles[card.id] = [
                    state.allocate_card(card.id) for _ in range(card.copies_in_market)
                ]
        state.market.trade_deck = []
        state.market.trade_row = []
        state.market.fixed_piles = piles
        state.market.always_available_id = card_set.always_available_card_id

    def get_buy_actions(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> list[Action]:
        actions: list[Action] = []
        for idx, (cid, pile) in enumerate(state.market.fixed_piles.items()):
            if pile and player.trade >= cards_by_id[cid].cost:
                actions.append(
                    Action(
                        action_type=ActionType.BUY_MARKET,
                        card_index=idx,
                        card_id=cid,
                    )
                )
        always_id = state.market.always_available_id
        if always_id is not None and player.trade >= cards_by_id[always_id].cost:
            actions.append(Action(action_type=ActionType.BUY_ALWAYS_AVAILABLE, card_id=always_id))
        return actions

    def buy_card(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> CardInstance:
        if action.action_type == ActionType.BUY_ALWAYS_AVAILABLE:
            always_id = state.market.always_available_id
            if always_id is None or action.card_id != always_id:
                raise ValueError("Invalid BUY_ALWAYS_AVAILABLE action")
            cdef = cards_by_id[always_id]
            if player.trade < cdef.cost:
                raise ValueError("Insufficient trade")
            player.trade -= cdef.cost
            return state.allocate_card(always_id)

        if action.action_type != ActionType.BUY_MARKET or action.card_id is None:
            raise ValueError(f"Unsupported buy action: {action}")
        pile = state.market.fixed_piles.get(action.card_id)
        if not pile:
            raise ValueError(f"Supply pile empty: {action.card_id}")
        cdef = cards_by_id[action.card_id]
        if player.trade < cdef.cost:
            raise ValueError("Insufficient trade")
        player.trade -= cdef.cost
        return pile.pop()

    def wipe_market(self, state: GameState, amount: int, rng: DeterministicRNG) -> None:
        non_empty = [cid for cid, pile in state.market.fixed_piles.items() if pile]
        for _ in range(amount):
            if not non_empty:
                break
            cid = rng.choice(non_empty)
            removed = state.market.fixed_piles[cid].pop()
            state.trash.append(removed)
            if not state.market.fixed_piles[cid]:
                non_empty.remove(cid)

    def affordable_card_ids(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> set[str]:
        offered: set[str] = set()
        for cid, pile in state.market.fixed_piles.items():
            if pile and player.trade >= cards_by_id[cid].cost:
                offered.add(cid)
        always_id = state.market.always_available_id
        if always_id is not None and player.trade >= cards_by_id[always_id].cost:
            offered.add(always_id)
        return offered
