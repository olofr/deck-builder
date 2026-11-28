"""Single-game and parallel batch simulation runner."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from deck_builder.agents.base import Agent
from deck_builder.agents.heuristic_agent import build_agent_team
from deck_builder.content.loader import ContentBundle
from deck_builder.engine.engine import GameEngine
from deck_builder.engine.invariants import assert_invariants
from deck_builder.engine.state import GameTelemetry


@dataclass(slots=True)
class GameResult:
    """Compact outcome and telemetry record from one simulated match."""

    seed: int
    victory: bool
    end_reason: str
    rounds: int
    remaining_team_hp: int
    remaining_adv_hp: int
    final_threat: int
    state_hash: str
    telemetry: GameTelemetry
    event_log: list[str]


def run_single_game(
    engine: GameEngine,
    agents: list[Agent],
    seed: int,
    check_invariants: bool = False,
    record_log: bool = False,
) -> GameResult:
    """Run one deterministic game from start to terminal state."""
    state, rng = engine.init_game(seed=seed, record_log=record_log)
    if check_invariants:
        assert_invariants(state)

    while state.status == "ongoing":
        player_idx = state.active_player_index()
        assert player_idx is not None
        legal = engine.get_legal_actions(state)
        action = agents[player_idx].choose_action(state, legal, engine.cards_by_id, rng)
        engine.apply_action(state, action, rng)
        if check_invariants:
            assert_invariants(state)

    return GameResult(
        seed=seed,
        victory=state.status == "victory",
        end_reason=state.end_reason,
        rounds=state.round_num,
        remaining_team_hp=state.team_hp,
        remaining_adv_hp=state.adversary.hp,
        final_threat=state.adversary.threat,
        state_hash=state.state_hash(),
        telemetry=state.telemetry,
        event_log=state.event_log if record_log else [],
    )


def _worker_chunk(
    args: tuple[ContentBundle, str, list[int], bool],
) -> list[GameResult]:
    bundle, policy, seeds, check_invariants = args
    engine = GameEngine(bundle)
    agents = build_agent_team(policy, bundle.ruleset.num_players)
    return [
        run_single_game(engine, agents, seed=s, check_invariants=check_invariants) for s in seeds
    ]


def run_batch(
    bundle: ContentBundle,
    policy: str = "coop",
    num_games: int = 500,
    seed_start: int = 0,
    workers: int = 1,
    check_invariants: bool = False,
) -> list[GameResult]:
    """Run a deterministic batch of games across seeds [seed_start, seed_start + num_games)."""
    seeds = list(range(seed_start, seed_start + num_games))
    if workers <= 1 or num_games < 20:
        engine = GameEngine(bundle)
        agents = build_agent_team(policy, bundle.ruleset.num_players)
        return [
            run_single_game(engine, agents, seed=s, check_invariants=check_invariants)
            for s in seeds
        ]

    chunk_size = max(1, (len(seeds) + workers - 1) // workers)
    chunks = [seeds[i : i + chunk_size] for i in range(0, len(seeds), chunk_size)]
    tasks = [(bundle, policy, chunk, check_invariants) for chunk in chunks]
    results: list[GameResult] = []
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for chunk_res in pool.map(_worker_chunk, tasks):
            results.extend(chunk_res)
    results.sort(key=lambda r: r.seed)
    return results
