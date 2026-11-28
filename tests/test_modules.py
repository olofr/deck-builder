"""Tests verifying every swappable rule module (economy, market, cycling, turn order, coop)."""

from __future__ import annotations

from deck_builder.content.loader import load_bundle
from deck_builder.engine import GameEngine, assert_invariants
from deck_builder.schemas import Action, ActionType


def test_energy_gated_economy_restricts_plays() -> None:
    bundle = load_bundle(ruleset="energy_gated_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=10)

    p0 = state.players[0]
    assert p0.energy == 3
    while p0.hand:
        state.trash.append(p0.hand.pop())
    # Put two play_cost=2 cards in hand: only 1 can be played with 3 Energy
    p0.hand.append(state.allocate_card("offense_breaker"))
    p0.hand.append(state.allocate_card("offense_breaker"))

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_breaker"), rng
    )
    assert p0.energy == 1
    play_actions = [
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.PLAY_CARD
    ]
    assert play_actions == []
    assert_invariants(state)


def test_fixed_supply_market_exposes_all_piles() -> None:
    bundle = load_bundle(ruleset="fixed_supply_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=11)

    assert len(state.market.trade_row) == 0
    assert len(state.market.fixed_piles) >= 15

    p0 = state.players[0]
    p0.trade = 10
    buy_ids = {
        a.card_id for a in engine.get_legal_actions(state) if a.action_type == ActionType.BUY_MARKET
    }
    assert "offense_finisher" in buy_ids
    assert "defense_wall" in buy_ids

    before_count = len(state.market.fixed_piles["offense_finisher"])
    buy_act = next(a for a in engine.get_legal_actions(state) if a.card_id == "offense_finisher")
    engine.apply_action(state, buy_act, rng)
    assert len(state.market.fixed_piles["offense_finisher"]) == before_count - 1
    assert_invariants(state)


def test_no_shuffle_stack_preserves_discard_order() -> None:
    bundle = load_bundle(ruleset="shared_pool_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=12)

    p0 = state.players[0]
    while p0.draw_pile:
        state.trash.append(p0.draw_pile.pop())
    while p0.hand:
        state.trash.append(p0.hand.pop())
    while p0.discard_pile:
        state.trash.append(p0.discard_pile.pop())

    c1 = state.allocate_card("starter_trade")
    c2 = state.allocate_card("starter_attack")
    c3 = state.allocate_card("starter_assist")
    p0.discard_pile.extend([c1, c2, c3])

    drawn = engine.modules.cycling.draw_cards(state, p0, 3, rng)
    # First-discarded (c1) should be drawn first in no_shuffle_stack mode
    assert [c.uid for c in drawn] == [c1.uid, c2.uid, c3.uid]
    assert_invariants(state)


def test_shared_pool_deposit_and_withdraw_across_players() -> None:
    bundle = load_bundle(ruleset="shared_pool_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=13)

    # Active player deposits 1 Trade into shared pool
    active = state.active_player()
    active.trade = 2
    deposit = next(
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.DEPOSIT_TRADE
    )
    engine.apply_action(state, deposit, rng)
    assert active.trade == 1
    assert state.shared_trade_pool == 1

    # End turn until the other player is active, then withdraw from shared pool
    engine.apply_action(state, Action(ActionType.END_TURN), rng)
    if state.status == "ongoing":
        next_p = state.active_player()
        before_trade = next_p.trade
        withdraw = next(
            a for a in engine.get_legal_actions(state) if a.action_type == ActionType.WITHDRAW_TRADE
        )
        engine.apply_action(state, withdraw, rng)
        assert next_p.trade == before_trade + 1
        assert state.shared_trade_pool == 0
    assert_invariants(state)


def test_turn_order_deck_varies_actor_order_across_seeds() -> None:
    bundle = load_bundle(ruleset="shared_pool_coop", num_players=3)
    engine = GameEngine(bundle)
    first_actors = set()
    for s in range(25):
        state, _ = engine.init_game(seed=s)
        first_actors.add(state.active_actor)
    # Across 25 seeds with 3 players, randomized turn-order deck should start on multiple players
    assert len(first_actors) >= 2
