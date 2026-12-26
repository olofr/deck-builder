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


def test_asymmetric_roles_starter_decks_and_passives() -> None:
    bundle = load_bundle(ruleset="asymmetric_roles_coop", num_players=4)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=20)

    assert [p.role_id for p in state.players] == [
        "role_striker",
        "role_quartermaster",
        "role_tactician",
        "role_guardian",
    ]
    assert "role_focus_strike" in state.players[0].all_deck_card_ids()
    assert "role_supply_drop" in state.players[1].all_deck_card_ids()
    assert "role_tactical_relay" in state.players[2].all_deck_card_ids()
    assert "role_defensive_brace" in state.players[3].all_deck_card_ids()

    # P0 (Striker): first offense card gets +1 combat passive; second offense card does not
    p0 = state.players[0]
    while p0.hand:
        state.trash.append(p0.hand.pop())
    p0.hand.append(state.allocate_card("offense_skirmish"))
    p0.hand.append(state.allocate_card("offense_skirmish"))
    start_hp = state.adversary.hp

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_skirmish"), rng
    )
    # 3 base combat + 1 Striker passive = 4
    assert state.adversary.hp == start_hp - 4
    assert p0.role_passive_used_this_turn is True

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_skirmish"), rng
    )
    # Second play adds 3 base + 2 + 2 ally synergy = 7 (NO second Striker passive)
    assert state.adversary.hp == start_hp - 11
    assert state.telemetry.role_passives_triggered == 1

    # End P0 turn -> P1 (Quartermaster) turn start passive adds +1 to shared_trade_pool
    engine.apply_action(state, Action(ActionType.END_TURN), rng)
    assert state.active_player_index() == 1
    assert state.shared_trade_pool == 1
    assert_invariants(state)


def test_card_gifting_buys_into_ally_discard_and_enforces_limit() -> None:
    bundle = load_bundle(ruleset="asymmetric_gifting_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=21)

    p0 = state.players[0]
    p1 = state.players[1]
    p0.trade = 10
    p1_discard_before = len(p1.discard_pile)

    gift_actions = [
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.BUY_FOR_ALLY
    ]
    assert len(gift_actions) >= 1
    chosen = gift_actions[0]
    assert chosen.target_player == 1

    engine.apply_action(state, chosen, rng)

    assert len(p1.discard_pile) == p1_discard_before + 1
    assert p1.discard_pile[-1].card_id == chosen.card_id
    assert p0.gifts_this_turn == 1
    assert state.telemetry.gifts_given == 1
    assert state.telemetry.assists_given >= 1

    # max_gifts_per_turn == 1 -> no more BUY_FOR_ALLY actions this turn
    remaining_gifts = [
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.BUY_FOR_ALLY
    ]
    assert remaining_gifts == []
    assert_invariants(state)


def test_multi_phase_heist_progression_and_phase_mechanics() -> None:
    bundle = load_bundle(ruleset="grand_heist_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=30)

    # Act I: Prepare starts with market open and prepare-scoped security intent
    assert state.phase_id == "prepare"
    assert state.phase_index == 0
    assert state.phase_round == 1
    assert engine.modules.phase.allows_market_buy(state, bundle.phase_set) is True
    assert "prepare" in engine.intents_by_id[state.adversary.next_intent_id].phases

    # Combat during Prepare banks Prep Intel without reducing adversary HP
    p0 = state.players[0]
    adv_hp_before = state.adversary.hp
    while p0.hand:
        state.trash.append(p0.hand.pop())
    p0.hand.append(state.allocate_card("tech_lockpicks"))  # +2 primary, +3 in heist only
    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="tech_lockpicks"), rng
    )
    # P0 is The Safecracker (first TECH play grants +2 combat), so 2 + 2 = 4 Prep Intel (no heist +3!)
    assert state.phase_progress == 4
    assert state.adversary.hp == adv_hp_before

    # Advance through all 4 Prepare rounds -> auto-transitions to Act II: The Heist
    while state.phase_id == "prepare" and state.status == "ongoing":
        engine.apply_action(state, Action(ActionType.END_TURN), rng)

    assert state.status == "ongoing"
    assert state.phase_id == "heist"
    assert state.phase_index == 1
    assert state.phase_progress == 2  # floor(4 / 2) Prep Intel carried over
    assert state.phase_target == bundle.phase_set.phases[1].target_progress(2)  # type: ignore[union-attr]
    assert engine.modules.phase.allows_market_buy(state, bundle.phase_set) is False
    assert "heist" in engine.intents_by_id[state.adversary.next_intent_id].phases

    # Market buys are disallowed in Act II, while Bribe Cover & Cool Heat are available with Cash
    active = state.active_player()
    active.trade = 7
    state.adversary.threat = 3
    legal = engine.get_legal_actions(state)
    assert not any(
        a.action_type
        in (ActionType.BUY_MARKET, ActionType.BUY_ALWAYS_AVAILABLE, ActionType.BUY_FOR_ALLY)
        for a in legal
    )
    bribe_act = next(a for a in legal if a.action_type == ActionType.BRIBE_COVER)
    shield_before = state.team_shield
    engine.apply_action(state, bribe_act, rng)
    assert state.team_shield == shield_before + 2
    assert active.trade == 4

    cool_act = next(
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.COOL_HEAT
    )
    engine.apply_action(state, cool_act, rng)
    assert state.adversary.threat == 2
    assert active.trade == 0

    # Playing a TECH card in Act II triggers its heist phase_effects (+3 extra)
    while active.hand:
        state.trash.append(active.hand.pop())
    active.role_passive_used_this_turn = True  # isolate base + phase_effects
    active.hand.append(state.allocate_card("tech_lockpicks"))
    prog_before = state.phase_progress
    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="tech_lockpicks"), rng
    )
    assert state.phase_progress == prog_before + 5  # 2 primary + 3 heist bonus

    # Push Act II progress across target -> immediately transitions to Act III: The Escape
    state.phase_progress = state.phase_target - 1
    active.hand.append(state.allocate_card("tech_lockpicks"))
    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="tech_lockpicks"), rng
    )
    assert state.phase_id == "escape"
    assert state.phase_index == 2
    assert "escape" in engine.intents_by_id[state.adversary.next_intent_id].phases

    # Push Act III progress across target -> immediate all_phases_completed victory!
    state.phase_progress = state.phase_target - 1
    active.hand.append(state.allocate_card("escape_alley_map"))  # escape: +3 progress
    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="escape_alley_map"), rng
    )
    assert state.phase_completed_all is True
    assert state.status == "victory"
    assert state.end_reason == "all_phases_completed"
    assert_invariants(state)
