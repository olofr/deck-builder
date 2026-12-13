"""Game-level and card-level balance analytics (GID WR, IWA, Acquire Rate, Flags)."""

from __future__ import annotations

import statistics

from pydantic import BaseModel

from deck_builder.content.loader import ContentBundle
from deck_builder.sim.runner import GameResult


class CardBalanceMetrics(BaseModel):
    card_id: str
    name: str
    faction: str
    cost: int
    offered: int
    acquired: int
    acquire_rate: float
    drawn: int
    played: int
    play_rate: float
    scrapped: int
    ally_triggers: int
    games_acquired: int
    gid_win_rate: float
    not_acquired_win_rate: float
    iwa: float  # Improvement When Acquired = gid_win_rate - not_acquired_win_rate
    mean_acquire_round: float | None
    flag: str


class BatchSummary(BaseModel):
    ruleset_name: str
    adversary_name: str
    policy: str
    content_hash: str
    num_games: int
    seed_start: int
    elapsed_sec: float
    games_per_sec: float
    win_rate: float
    mean_rounds: float
    median_rounds: float
    p90_rounds: float
    mean_win_hp: float | None
    mean_loss_adv_hp: float | None
    mean_assists_per_game: float
    mean_gifts_per_game: float = 0.0
    mean_role_passives_per_game: float = 0.0
    end_reasons: dict[str, int]
    cards: list[CardBalanceMetrics]


def _classify_card(
    games_acquired: int,
    games_without: int,
    offered: int,
    acquire_rate: float,
    iwa: float,
    min_samples: int,
) -> str:
    if games_acquired < min_samples and offered < min_samples:
        return "LOW_SAMPLE"
    if offered >= min_samples and acquire_rate <= 0.05:
        return "NEVER_BOUGHT"
    has_both_cohorts = games_acquired >= min_samples and games_without >= min_samples
    if has_both_cohorts and iwa >= 0.08:
        return "OVERPOWERED"
    if offered >= min_samples and acquire_rate >= 0.75:
        return "MUST_BUY"
    if has_both_cohorts and iwa <= -0.08:
        return "UNDERPOWERED"
    return "BALANCED"


def summarize_batch(
    bundle: ContentBundle,
    results: list[GameResult],
    policy: str,
    seed_start: int,
    elapsed_sec: float,
) -> BatchSummary:
    n = len(results)
    if n == 0:
        raise ValueError("Cannot summarize empty batch")

    wins = [r for r in results if r.victory]
    losses = [r for r in results if not r.victory]
    rounds = sorted(r.rounds for r in results)
    p90_idx = min(n - 1, int(0.9 * n))

    end_reasons: dict[str, int] = {}
    for r in results:
        end_reasons[r.end_reason] = end_reasons.get(r.end_reason, 0) + 1

    # Market-eligible cards (copies_in_market > 0 or always_available)
    market_cards = [
        c
        for c in bundle.card_set.cards
        if c.copies_in_market > 0 or c.id == bundle.card_set.always_available_card_id
    ]
    min_samples = max(10, int(0.05 * n))

    card_metrics: list[CardBalanceMetrics] = []
    for cdef in market_cards:
        cid = cdef.id
        offered = 0
        acquired = 0
        drawn = 0
        played = 0
        scrapped = 0
        ally_triggers = 0
        acq_rounds: list[int] = []
        games_with = 0
        wins_with = 0
        games_offered_without = 0
        wins_offered_without = 0
        games_without = 0
        wins_without = 0

        for r in results:
            t = r.telemetry
            off = t.card_offered.get(cid, 0)
            acq = t.card_acquired.get(cid, 0)
            offered += max(off, acq)
            acquired += acq
            drawn += t.card_drawn.get(cid, 0)
            played += t.card_played.get(cid, 0)
            scrapped += t.card_scrapped.get(cid, 0)
            ally_triggers += t.ally_triggers_fired.get(cid, 0)
            if cid in t.card_acquired_rounds:
                acq_rounds.extend(t.card_acquired_rounds[cid])
            if acq > 0:
                games_with += 1
                if r.victory:
                    wins_with += 1
            else:
                games_without += 1
                if r.victory:
                    wins_without += 1
                if off > 0:
                    games_offered_without += 1
                    if r.victory:
                        wins_offered_without += 1

        acquire_rate = min(1.0, acquired / offered) if offered > 0 else 0.0
        play_rate = played / drawn if drawn > 0 else 0.0
        gid_wr = wins_with / games_with if games_with > 0 else 0.0
        # Prefer comparing against games where the card was affordable & passed (removes survivorship bias)
        if games_offered_without >= min_samples:
            comp_games = games_offered_without
            not_acq_wr = wins_offered_without / games_offered_without
        elif games_without > 0:
            comp_games = games_without
            not_acq_wr = wins_without / games_without
        else:
            comp_games = 0
            not_acq_wr = len(wins) / n
        iwa = gid_wr - not_acq_wr if games_with > 0 and comp_games > 0 else 0.0
        mean_acq_round = statistics.mean(acq_rounds) if acq_rounds else None
        flag = _classify_card(games_with, comp_games, offered, acquire_rate, iwa, min_samples)

        card_metrics.append(
            CardBalanceMetrics(
                card_id=cid,
                name=cdef.name,
                faction=cdef.faction.value,
                cost=cdef.cost,
                offered=offered,
                acquired=acquired,
                acquire_rate=round(acquire_rate, 4),
                drawn=drawn,
                played=played,
                play_rate=round(play_rate, 4),
                scrapped=scrapped,
                ally_triggers=ally_triggers,
                games_acquired=games_with,
                gid_win_rate=round(gid_wr, 4),
                not_acquired_win_rate=round(not_acq_wr, 4),
                iwa=round(iwa, 4),
                mean_acquire_round=round(mean_acq_round, 2) if mean_acq_round is not None else None,
                flag=flag,
            )
        )

    card_metrics.sort(key=lambda m: (m.iwa, m.acquire_rate), reverse=True)

    return BatchSummary(
        ruleset_name=bundle.ruleset.name,
        adversary_name=bundle.adversary.name,
        policy=policy,
        content_hash=bundle.content_hash,
        num_games=n,
        seed_start=seed_start,
        elapsed_sec=round(elapsed_sec, 3),
        games_per_sec=round(n / max(elapsed_sec, 1e-6), 1),
        win_rate=round(len(wins) / n, 4),
        mean_rounds=round(statistics.mean(rounds), 2),
        median_rounds=round(statistics.median(rounds), 2),
        p90_rounds=float(rounds[p90_idx]),
        mean_win_hp=round(statistics.mean(r.remaining_team_hp for r in wins), 2) if wins else None,
        mean_loss_adv_hp=round(statistics.mean(r.remaining_adv_hp for r in losses), 2)
        if losses
        else None,
        mean_assists_per_game=round(statistics.mean(r.telemetry.assists_given for r in results), 2),
        mean_gifts_per_game=round(statistics.mean(r.telemetry.gifts_given for r in results), 2),
        mean_role_passives_per_game=round(
            statistics.mean(r.telemetry.role_passives_triggered for r in results), 2
        ),
        end_reasons=end_reasons,
        cards=card_metrics,
    )
