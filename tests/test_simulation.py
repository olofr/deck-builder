"""Tests for batch simulation, parallel parity, A/B comparison, sweep, and canary balance detection."""

from __future__ import annotations

from deck_builder.content.loader import load_bundle
from deck_builder.sim import (
    compare_bundles,
    run_batch,
    run_parameter_sweep,
    summarize_batch,
)


def test_parallel_batch_matches_single_process() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    seq = run_batch(bundle, policy="coop", num_games=40, seed_start=0, workers=1)
    par = run_batch(bundle, policy="coop", num_games=40, seed_start=0, workers=2)
    assert [r.state_hash for r in seq] == [r.state_hash for r in par]


def test_canary_overpowered_card_detected_by_simulation() -> None:
    """Buffing a card absurdly should noticeably lift team win rate and card IWA / acquire rate."""
    base = load_bundle(ruleset="baseline_coop", num_players=2, adversary_id="dread_engine")
    buffed = load_bundle(
        ruleset="baseline_coop",
        num_players=2,
        adversary_id="dread_engine",
        overrides=["offense_skirmish:primary.0=25"],
    )
    comp = compare_bundles(base, buffed, policy="coop", num_games=120, seed_start=0)
    assert comp.win_rate_delta > 0.05
    skirmish_var = next(c for c in comp.variant.cards if c.card_id == "offense_skirmish")
    assert skirmish_var.acquired > 0
    assert skirmish_var.iwa > 0.05


def test_parameter_sweep_shows_cost_elasticity() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    sweep = run_parameter_sweep(
        bundle,
        card_id="offense_assault",
        field="cost",
        values=[1, 4, 8],
        policy="coop",
        num_games=80,
        seed_start=0,
    )
    assert len(sweep.points) == 3
    # Higher cost should reduce acquire rate
    assert sweep.points[0].card_acquire_rate >= sweep.points[-1].card_acquire_rate


def test_batch_summary_structure() -> None:
    bundle = load_bundle(ruleset="baseline_coop", num_players=2)
    res = run_batch(bundle, policy="balanced", num_games=50, seed_start=0)
    summary = summarize_batch(bundle, res, policy="balanced", seed_start=0, elapsed_sec=0.1)
    assert summary.num_games == 50
    assert 0.0 <= summary.win_rate <= 1.0
    assert len(summary.cards) >= 15
