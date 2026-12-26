"""Paired-seed A/B experiments and card parameter sweeps."""

from __future__ import annotations

import time

from pydantic import BaseModel

from deck_builder.content.loader import ContentBundle, apply_card_overrides, compute_content_hash
from deck_builder.sim.metrics import BatchSummary, summarize_batch
from deck_builder.sim.runner import run_batch


class CardDelta(BaseModel):
    card_id: str
    name: str
    base_cost: int
    variant_cost: int
    base_acquire_rate: float
    variant_acquire_rate: float
    acquire_rate_delta: float
    base_iwa: float
    variant_iwa: float
    iwa_delta: float


class ComparisonResult(BaseModel):
    baseline: BatchSummary
    variant: BatchSummary
    win_rate_delta: float
    rounds_delta: float
    seeds_flipped_to_win: int
    seeds_flipped_to_loss: int
    card_deltas: list[CardDelta]


class SweepPoint(BaseModel):
    value: int
    win_rate: float
    mean_rounds: float
    card_acquire_rate: float
    card_gid_win_rate: float
    card_iwa: float
    card_flag: str


class SweepResult(BaseModel):
    card_id: str
    field: str
    policy: str
    num_games: int
    seed_start: int
    points: list[SweepPoint]


def compare_bundles(
    baseline_bundle: ContentBundle,
    variant_bundle: ContentBundle,
    policy: str = "coop",
    num_games: int = 400,
    seed_start: int = 0,
    workers: int = 1,
) -> ComparisonResult:
    """Compare two configurations on the exact same seed suite (paired-seed A/B)."""
    t0 = time.perf_counter()
    base_results = run_batch(
        baseline_bundle, policy=policy, num_games=num_games, seed_start=seed_start, workers=workers
    )
    t1 = time.perf_counter()
    var_results = run_batch(
        variant_bundle, policy=policy, num_games=num_games, seed_start=seed_start, workers=workers
    )
    t2 = time.perf_counter()

    base_summary = summarize_batch(baseline_bundle, base_results, policy, seed_start, t1 - t0)
    var_summary = summarize_batch(variant_bundle, var_results, policy, seed_start, t2 - t1)

    flipped_win = sum(
        1 for b, v in zip(base_results, var_results, strict=True) if (not b.victory and v.victory)
    )
    flipped_loss = sum(
        1 for b, v in zip(base_results, var_results, strict=True) if (b.victory and not v.victory)
    )

    base_cards = {c.card_id: c for c in base_summary.cards}
    var_cards = {c.card_id: c for c in var_summary.cards}
    deltas: list[CardDelta] = []
    for cid, bc in base_cards.items():
        if cid in var_cards:
            vc = var_cards[cid]
            deltas.append(
                CardDelta(
                    card_id=cid,
                    name=bc.name,
                    base_cost=bc.cost,
                    variant_cost=vc.cost,
                    base_acquire_rate=bc.acquire_rate,
                    variant_acquire_rate=vc.acquire_rate,
                    acquire_rate_delta=round(vc.acquire_rate - bc.acquire_rate, 4),
                    base_iwa=bc.iwa,
                    variant_iwa=vc.iwa,
                    iwa_delta=round(vc.iwa - bc.iwa, 4),
                )
            )
    deltas.sort(key=lambda d: abs(d.iwa_delta) + abs(d.acquire_rate_delta), reverse=True)

    return ComparisonResult(
        baseline=base_summary,
        variant=var_summary,
        win_rate_delta=round(var_summary.win_rate - base_summary.win_rate, 4),
        rounds_delta=round(var_summary.mean_rounds - base_summary.mean_rounds, 2),
        seeds_flipped_to_win=flipped_win,
        seeds_flipped_to_loss=flipped_loss,
        card_deltas=deltas,
    )


def run_parameter_sweep(
    base_bundle: ContentBundle,
    card_id: str,
    field: str,
    values: list[int],
    policy: str = "coop",
    num_games: int = 300,
    seed_start: int = 0,
    workers: int = 1,
) -> SweepResult:
    """Sweep one card parameter (e.g., cost or primary.0) across paired seeds."""
    points: list[SweepPoint] = []
    for val in values:
        new_cards = apply_card_overrides(base_bundle.card_set, [f"{card_id}:{field}={val}"])
        new_hash = compute_content_hash(
            new_cards,
            base_bundle.adversary,
            base_bundle.ruleset,
            base_bundle.role_set,
            base_bundle.phase_set,
        )
        bundle = ContentBundle(
            card_set=new_cards,
            adversary=base_bundle.adversary,
            ruleset=base_bundle.ruleset,
            content_hash=new_hash,
            role_set=base_bundle.role_set,
            phase_set=base_bundle.phase_set,
        )
        t0 = time.perf_counter()
        results = run_batch(
            bundle, policy=policy, num_games=num_games, seed_start=seed_start, workers=workers
        )
        summary = summarize_batch(bundle, results, policy, seed_start, time.perf_counter() - t0)
        card_m = next((c for c in summary.cards if c.card_id == card_id), None)
        if card_m is None:
            raise ValueError(f"Card '{card_id}' not found in market metrics")
        points.append(
            SweepPoint(
                value=val,
                win_rate=summary.win_rate,
                mean_rounds=summary.mean_rounds,
                card_acquire_rate=card_m.acquire_rate,
                card_gid_win_rate=card_m.gid_win_rate,
                card_iwa=card_m.iwa,
                card_flag=card_m.flag,
            )
        )

    return SweepResult(
        card_id=card_id,
        field=field,
        policy=policy,
        num_games=num_games,
        seed_start=seed_start,
        points=points,
    )
