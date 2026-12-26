"""Determinism verification and invariant fuzzing across all rulesets and player counts."""

from __future__ import annotations

import pytest

from deck_builder.agents import build_agent_team
from deck_builder.content.loader import load_bundle
from deck_builder.engine import GameEngine
from deck_builder.sim import run_single_game

ALL_RULESETS = [
    "baseline_coop",
    "fixed_supply_coop",
    "shared_pool_coop",
    "energy_gated_coop",
    "asymmetric_roles_coop",
    "asymmetric_gifting_coop",
    "grand_heist_coop",
    "grand_heist_pool_coop",
]


@pytest.mark.parametrize("ruleset", ALL_RULESETS)
def test_deterministic_replay_identical_state_hash(ruleset: str) -> None:
    bundle = load_bundle(ruleset=ruleset, num_players=2)
    engine = GameEngine(bundle)
    for seed in (0, 7, 42):
        r1 = run_single_game(engine, build_agent_team("coop", 2), seed=seed)
        r2 = run_single_game(engine, build_agent_team("coop", 2), seed=seed)
        assert r1.state_hash == r2.state_hash
        assert r1.victory == r2.victory
        assert r1.rounds == r2.rounds


@pytest.mark.parametrize("ruleset", ALL_RULESETS)
@pytest.mark.parametrize("policy", ["random", "coop"])
def test_invariant_fuzzing_all_rulesets(ruleset: str, policy: str) -> None:
    bundle = load_bundle(ruleset=ruleset, num_players=2)
    engine = GameEngine(bundle)
    agents = build_agent_team(policy, 2)
    for seed in range(25):
        res = run_single_game(engine, agents, seed=seed, check_invariants=True)
        assert res.rounds >= 1
        assert res.end_reason in (
            "adversary_defeated",
            "all_phases_completed",
            "team_hp_depleted",
            "threat_maxed",
            "max_rounds_exceeded",
        )


@pytest.mark.parametrize("num_players", [1, 2, 3, 4])
@pytest.mark.parametrize("ruleset", ["baseline_coop", "grand_heist_coop"])
def test_player_count_scaling_invariants(num_players: int, ruleset: str) -> None:
    bundle = load_bundle(ruleset=ruleset, num_players=num_players)
    engine = GameEngine(bundle)
    agents = build_agent_team("coop", num_players)
    for seed in range(10):
        res = run_single_game(engine, agents, seed=seed, check_invariants=True)
        assert res.rounds >= 1
