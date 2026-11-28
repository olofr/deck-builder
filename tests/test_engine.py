"""Unit tests for core GameEngine mechanics: ally synergy, scrap, bases/outposts, hooks."""

from __future__ import annotations

from deck_builder.content.loader import load_bundle
from deck_builder.engine import EventType, GameEngine, HookBus, assert_invariants
from deck_builder.engine.state import BaseInstance, CardInstance
from deck_builder.schemas import Action, ActionType


def test_faction_ally_synergy_triggers_once_per_card() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=1)

    p0 = state.players[0]
    # Replace P0 hand with two Offense Skirmishes (+3 combat each, Ally: +2 combat each -> total 10)
    while p0.hand:
        state.trash.append(p0.hand.pop())
    d1 = state.allocate_card("offense_skirmish")
    d2 = state.allocate_card("offense_skirmish")
    p0.hand.extend([d1, d2])
    start_hp = state.adversary.hp

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_skirmish"), rng
    )
    assert state.adversary.hp == start_hp - 3

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_skirmish"), rng
    )
    # 3 (d1) + 3 (d2) + 2 (d1 ally) + 2 (d2 ally) = 10 total combat
    assert state.adversary.hp == start_hp - 10
    assert state.telemetry.ally_triggers_fired["offense_skirmish"] == 2
    assert_invariants(state)


def test_cross_player_base_triggers_ally_synergy() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=2)

    # Give P1 an active Offense Turret base
    base_card = state.allocate_card("offense_turret")
    state.players[1].bases.append(
        BaseInstance(uid=base_card.uid, card_id=base_card.card_id, current_defense=4)
    )

    p0 = state.players[0]
    while p0.hand:
        state.trash.append(p0.hand.pop())
    p0.hand.append(state.allocate_card("offense_skirmish"))
    start_hp = state.adversary.hp

    # Playing a single Offense Skirmish should trigger Ally thanks to P1's Offense base!
    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="offense_skirmish"), rng
    )
    assert state.adversary.hp == start_hp - 5
    assert_invariants(state)


def test_scrap_ability_moves_card_to_trash_and_resolves_effect() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    engine = GameEngine(bundle)
    state, rng = engine.init_game(seed=3)

    p0 = state.players[0]
    while p0.hand:
        state.trash.append(p0.hand.pop())
    trader = state.allocate_card("basic_trader")
    p0.hand.append(trader)
    start_hp = state.adversary.hp

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="basic_trader"), rng
    )
    assert p0.trade == 2

    scrap_actions = [
        a for a in engine.get_legal_actions(state) if a.action_type == ActionType.ACTIVATE_SCRAP
    ]
    assert len(scrap_actions) == 1
    engine.apply_action(state, scrap_actions[0], rng)

    assert state.adversary.hp == start_hp - 2
    assert any(c.uid == trader.uid for c in state.trash)
    assert_invariants(state)


def test_outpost_absorbs_adversary_damage_and_discards_on_destruction() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    engine = GameEngine(bundle)
    state, _rng = engine.init_game(seed=4)

    outpost_card = state.allocate_card("defense_wall")
    state.players[0].bases.append(
        BaseInstance(uid=outpost_card.uid, card_id=outpost_card.card_id, current_defense=5)
    )
    start_team_hp = state.team_hp

    # Deal 7 damage: 5 absorbed by Outpost (destroying it -> P0 discard), 2 hits Team HP
    engine._apply_adversary_damage(state, incoming=7, hit_non_outpost_bases=False)

    assert len(state.players[0].bases) == 0
    assert any(
        isinstance(c, CardInstance) and c.uid == outpost_card.uid
        for c in state.players[0].discard_pile
    )
    assert state.team_hp == start_team_hp - 2
    assert_invariants(state)


def test_hook_bus_emits_events() -> None:
    events_seen: list[EventType] = []
    hooks = HookBus()
    hooks.subscribe(EventType.ON_CARD_PLAYED, lambda _s, e: events_seen.append(e.event_type))
    hooks.subscribe(EventType.ON_DAMAGE_DEALT, lambda _s, e: events_seen.append(e.event_type))

    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    engine = GameEngine(bundle, hooks=hooks)
    state, rng = engine.init_game(seed=5)

    p0 = state.players[0]
    while p0.hand:
        state.trash.append(p0.hand.pop())
    p0.hand.append(state.allocate_card("starter_attack"))

    engine.apply_action(
        state, Action(ActionType.PLAY_CARD, card_index=0, card_id="starter_attack"), rng
    )
    assert EventType.ON_CARD_PLAYED in events_seen
    assert EventType.ON_DAMAGE_DEALT in events_seen
