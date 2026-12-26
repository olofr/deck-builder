"""Click CLI entrypoint (`decksim`) for simulation, tuning, replay, and interactive play."""

from __future__ import annotations

import time
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel

from deck_builder.agents import HumanCLIAgent, build_agent_team
from deck_builder.content.loader import (
    DEFAULT_CONTENT_DIR,
    load_adversary_set,
    load_bundle,
    load_card_set,
    load_role_set,
    load_ruleset,
)
from deck_builder.engine import GameEngine
from deck_builder.sim import (
    compare_bundles,
    export_cards_csv,
    export_summary_json,
    render_comparison,
    render_summary,
    render_sweep,
    run_batch,
    run_parameter_sweep,
    run_single_game,
    summarize_batch,
)

console = Console()


@click.group()
def cli() -> None:
    """Modular collaborative deck-builder engine & balance simulation workbench."""


@cli.command("validate")
@click.option("--cards", type=click.Path(exists=True, path_type=Path), default=None)
@click.option("--adversaries", type=click.Path(exists=True, path_type=Path), default=None)
def cmd_validate(cards: Path | None, adversaries: Path | None) -> None:
    """Validate card sets, adversaries, and all ruleset presets."""
    cset = load_card_set(cards)
    aset = load_adversary_set(adversaries)
    rset = load_role_set()
    console.print(f"[green]OK[/green] CardSet '{cset.name}': {len(cset.cards)} cards")
    console.print(
        f"[green]OK[/green] AdversarySet '{aset.name}': {', '.join(a.id for a in aset.adversaries)}"
    )
    console.print(f"[green]OK[/green] RoleSet '{rset.name}': {', '.join(r.id for r in rset.roles)}")

    rulesets_dir = DEFAULT_CONTENT_DIR / "rulesets"
    for rpath in sorted(rulesets_dir.glob("*.yaml")):
        rcfg = load_ruleset(rpath)
        bundle = load_bundle(cards_path=cards, adversaries_path=adversaries, ruleset=rpath)
        console.print(
            f"[green]OK[/green] Ruleset '{rpath.stem}': {rcfg.name} "
            f"[dim](econ={rcfg.economy_module}, market={rcfg.market_module}, "
            f"cycle={rcfg.cycling_module}, order={rcfg.turn_order_module}, "
            f"coop={rcfg.coop_module}, identity={rcfg.identity_module}, "
            f"phase={rcfg.phase_module}, hash={bundle.content_hash})[/dim]"
        )


@cli.command("sim")
@click.option("--ruleset", default="baseline_coop", help="Ruleset name or path to YAML.")
@click.option(
    "--adversary", default=None, help="Adversary ID (default: first in core_bosses.yaml)."
)
@click.option("--players", type=int, default=None, help="Override player count (1-4).")
@click.option(
    "--policy", default="coop", help="Bot policy: random, balanced, striker, support, coop."
)
@click.option("--games", type=int, default=400, help="Number of games to simulate.")
@click.option("--seed-start", type=int, default=0, help="First RNG seed.")
@click.option("--workers", type=int, default=1, help="Parallel worker processes.")
@click.option(
    "--override", "overrides", multiple=True, help="Card override e.g. offense_skirmish:cost=2."
)
@click.option(
    "--check-invariants", is_flag=True, help="Assert state invariants after every action."
)
@click.option(
    "--json-out", type=click.Path(path_type=Path), default=None, help="Write JSON report."
)
@click.option(
    "--csv-out", type=click.Path(path_type=Path), default=None, help="Write card CSV report."
)
def cmd_sim(
    ruleset: str,
    adversary: str | None,
    players: int | None,
    policy: str,
    games: int,
    seed_start: int,
    workers: int,
    overrides: tuple[str, ...],
    check_invariants: bool,
    json_out: Path | None,
    csv_out: Path | None,
) -> None:
    """Run headless batch simulations and print card balance telemetry."""
    bundle = load_bundle(
        adversary_id=adversary,
        ruleset=ruleset,
        num_players=players,
        overrides=list(overrides),
    )
    t0 = time.perf_counter()
    results = run_batch(
        bundle,
        policy=policy,
        num_games=games,
        seed_start=seed_start,
        workers=workers,
        check_invariants=check_invariants,
    )
    elapsed = time.perf_counter() - t0
    summary = summarize_batch(
        bundle, results, policy=policy, seed_start=seed_start, elapsed_sec=elapsed
    )
    render_summary(summary, console=console)

    if json_out is not None:
        export_summary_json(summary, json_out)
        console.print(f"[green]Saved JSON report -> {json_out}[/green]")
    if csv_out is not None:
        export_cards_csv(summary, csv_out)
        console.print(f"[green]Saved CSV report -> {csv_out}[/green]")


@cli.command("compare")
@click.option("--ruleset-a", default="baseline_coop", help="Baseline ruleset name or path.")
@click.option(
    "--ruleset-b", default=None, help="Variant ruleset name or path (defaults to ruleset-a)."
)
@click.option("--override-b", "overrides_b", multiple=True, help="Variant card override(s).")
@click.option("--adversary", default=None, help="Adversary ID.")
@click.option("--players", type=int, default=None, help="Override player count.")
@click.option("--policy", default="coop", help="Bot policy.")
@click.option("--games", type=int, default=400, help="Number of paired seeds.")
@click.option("--seed-start", type=int, default=0, help="Starting RNG seed.")
@click.option("--workers", type=int, default=1, help="Parallel worker processes.")
def cmd_compare(
    ruleset_a: str,
    ruleset_b: str | None,
    overrides_b: tuple[str, ...],
    adversary: str | None,
    players: int | None,
    policy: str,
    games: int,
    seed_start: int,
    workers: int,
) -> None:
    """Paired-seed A/B comparison across rulesets or card tuning tweaks."""
    bundle_a = load_bundle(adversary_id=adversary, ruleset=ruleset_a, num_players=players)
    bundle_b = load_bundle(
        adversary_id=adversary,
        ruleset=ruleset_b or ruleset_a,
        num_players=players,
        overrides=list(overrides_b),
    )
    comp = compare_bundles(
        bundle_a,
        bundle_b,
        policy=policy,
        num_games=games,
        seed_start=seed_start,
        workers=workers,
    )
    render_comparison(comp, console=console)


@cli.command("sweep")
@click.option("--card", "card_id", required=True, help="Card ID to tune (e.g. offense_skirmish).")
@click.option(
    "--field", default="cost", help="Field to sweep: cost, defense, primary.0, ally.0, scrap.0."
)
@click.option("--values", required=True, help="Comma-separated integers, e.g. 1,2,3,4.")
@click.option("--ruleset", default="baseline_coop", help="Ruleset name or path.")
@click.option("--adversary", default=None, help="Adversary ID.")
@click.option("--players", type=int, default=None, help="Override player count.")
@click.option("--policy", default="coop", help="Bot policy.")
@click.option("--games", type=int, default=300, help="Paired games per sweep point.")
@click.option("--seed-start", type=int, default=0, help="Starting RNG seed.")
@click.option("--workers", type=int, default=1, help="Parallel worker processes.")
def cmd_sweep(
    card_id: str,
    field: str,
    values: str,
    ruleset: str,
    adversary: str | None,
    players: int | None,
    policy: str,
    games: int,
    seed_start: int,
    workers: int,
) -> None:
    """Sweep a card's cost or effect magnitude across paired seeds to find balance sweet spots."""
    parsed_vals = [int(v.strip()) for v in values.split(",") if v.strip()]
    bundle = load_bundle(adversary_id=adversary, ruleset=ruleset, num_players=players)
    sweep = run_parameter_sweep(
        bundle,
        card_id=card_id,
        field=field,
        values=parsed_vals,
        policy=policy,
        num_games=games,
        seed_start=seed_start,
        workers=workers,
    )
    render_sweep(sweep, console=console)


@cli.command("replay")
@click.option("--seed", type=int, default=0, help="RNG seed to replay.")
@click.option("--ruleset", default="baseline_coop", help="Ruleset name or path.")
@click.option("--adversary", default=None, help="Adversary ID.")
@click.option("--players", type=int, default=None, help="Override player count.")
@click.option("--policy", default="coop", help="Bot policy.")
def cmd_replay(
    seed: int,
    ruleset: str,
    adversary: str | None,
    players: int | None,
    policy: str,
) -> None:
    """Replay a single simulated game deterministically with full event log."""
    bundle = load_bundle(adversary_id=adversary, ruleset=ruleset, num_players=players)
    engine = GameEngine(bundle)
    agents = build_agent_team(policy, bundle.ruleset.num_players)
    res = run_single_game(engine, agents, seed=seed, check_invariants=True, record_log=True)

    for line in res.event_log:
        console.print(line)

    outcome = "[bold green]VICTORY[/bold green]" if res.victory else "[bold red]DEFEAT[/bold red]"
    console.print(
        Panel(
            f"{outcome} ({res.end_reason}) in {res.rounds} rounds | "
            f"Team HP: {res.remaining_team_hp} | Adversary HP: {res.remaining_adv_hp} | "
            f"Threat: {res.final_threat} | State Hash: {res.state_hash}",
            title=f"Replay Seed {seed}",
        )
    )


@cli.command("play")
@click.option("--ruleset", default="baseline_coop", help="Ruleset name or path.")
@click.option("--adversary", default=None, help="Adversary ID.")
@click.option("--players", type=int, default=2, help="Total players (1-4).")
@click.option(
    "--humans", type=int, default=1, help="Number of human-controlled seats (rest are AI)."
)
@click.option(
    "--ai-policy", default="support", help="AI teammate policy: balanced, striker, support, coop."
)
@click.option("--seed", type=int, default=42, help="Game RNG seed.")
def cmd_play(
    ruleset: str,
    adversary: str | None,
    players: int,
    humans: int,
    ai_policy: str,
    seed: int,
) -> None:
    """Play an interactive collaborative match in the terminal (solo, hotseat, or with AI teammates)."""
    bundle = load_bundle(adversary_id=adversary, ruleset=ruleset, num_players=players)
    engine = GameEngine(bundle)
    ai_team = build_agent_team(ai_policy, bundle.ruleset.num_players)
    human_count = max(1, min(humans, bundle.ruleset.num_players))
    agents = [
        HumanCLIAgent(bundle.adversary, console=console) if i < human_count else ai_team[i]
        for i in range(bundle.ruleset.num_players)
    ]

    console.print(
        Panel(
            f"Ruleset: [bold]{bundle.ruleset.name}[/bold] | Adversary: [bold]{bundle.adversary.name}[/bold]\n"
            f"Seats: {human_count} Human + {bundle.ruleset.num_players - human_count} AI ({ai_policy}) | Seed: {seed}",
            title="Starting Interactive Match",
        )
    )

    try:
        res = run_single_game(engine, agents, seed=seed, check_invariants=True, record_log=True)
    except KeyboardInterrupt:
        console.print("\n[yellow]Match exited.[/yellow]")
        return

    outcome = "[bold green]VICTORY![/bold green]" if res.victory else "[bold red]DEFEAT[/bold red]"
    console.print(
        Panel(
            f"{outcome} ({res.end_reason}) in {res.rounds} rounds\n"
            f"Team HP: {res.remaining_team_hp} | Adversary HP: {res.remaining_adv_hp} | "
            f"Damage Dealt: {res.telemetry.damage_dealt_total} | Assists: {res.telemetry.assists_given}",
            title="Match Complete",
        )
    )


@cli.command("web")
@click.option("--host", default="127.0.0.1", help="Host interface to bind.")
@click.option("--port", type=int, default=8000, help="Port to serve the web UI on.")
def cmd_web(host: str, port: int) -> None:
    """Launch the local web-based tabletop UI for playing collaborative matches."""
    try:
        import uvicorn

        from deck_builder.web import create_app
    except ImportError as exc:
        raise click.ClickException(
            "Web dependencies are not installed. Run: uv pip install -e '.[web]'"
        ) from exc

    console.print(
        Panel(
            f"Serving Collaborative Deck Builder web UI at [bold cyan]http://{host}:{port}[/bold cyan]\n"
            "Press [bold]Ctrl+C[/bold] to stop.",
            title="decksim web",
        )
    )
    uvicorn.run(create_app(), host=host, port=port)
