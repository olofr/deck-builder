"""Rich terminal rendering and JSON/CSV/Markdown report exporters."""

from __future__ import annotations

import csv
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from deck_builder.sim.experiments import ComparisonResult, SweepResult
from deck_builder.sim.metrics import BatchSummary, CardBalanceMetrics


def _flag_style(flag: str) -> str:
    return {
        "OVERPOWERED": "[bold red]OVERPOWERED[/bold red]",
        "MUST_BUY": "[bold yellow]MUST_BUY[/bold yellow]",
        "UNDERPOWERED": "[bold blue]UNDERPOWERED[/bold blue]",
        "NEVER_BOUGHT": "[dim magenta]NEVER_BOUGHT[/dim magenta]",
        "BALANCED": "[green]BALANCED[/green]",
        "LOW_SAMPLE": "[dim]LOW_SAMPLE[/dim]",
    }.get(flag, flag)


def render_summary(summary: BatchSummary, console: Console | None = None) -> None:
    console = console or Console()
    hp_str = f"{summary.mean_win_hp:.1f}" if summary.mean_win_hp is not None else "n/a"
    adv_str = f"{summary.mean_loss_adv_hp:.1f}" if summary.mean_loss_adv_hp is not None else "n/a"
    reasons = ", ".join(f"{k}: {v}" for k, v in sorted(summary.end_reasons.items()))

    overview = (
        f"[bold]Ruleset:[/bold] {summary.ruleset_name} | [bold]Adversary:[/bold] {summary.adversary_name}\n"
        f"[bold]Policy:[/bold] {summary.policy} | [bold]Games:[/bold] {summary.num_games} "
        f"(seeds {summary.seed_start}..{summary.seed_start + summary.num_games - 1}) | "
        f"[bold]Hash:[/bold] {summary.content_hash}\n"
        f"[bold]Win Rate:[/bold] [bold cyan]{summary.win_rate * 100:.1f}%[/bold cyan] | "
        f"[bold]Rounds:[/bold] mean {summary.mean_rounds:.1f}, med {summary.median_rounds:.1f}, p90 {summary.p90_rounds:.0f}\n"
        f"[bold]Avg Win Team HP:[/bold] {hp_str} | [bold]Avg Loss Boss HP:[/bold] {adv_str} | "
        f"[bold]Assists/Game:[/bold] {summary.mean_assists_per_game:.1f} | "
        f"[bold]Gifts/Game:[/bold] {summary.mean_gifts_per_game:.1f} | "
        f"[bold]Passives/Game:[/bold] {summary.mean_role_passives_per_game:.1f}\n"
        f"[bold]End Reasons:[/bold] {reasons} | [dim]{summary.elapsed_sec:.2f}s ({summary.games_per_sec:.0f} games/s)[/dim]"
    )
    console.print(Panel(overview, title="Simulation Summary"))

    tbl = Table(title="Card Balance Telemetry (sorted by IWA)", show_lines=False)
    tbl.add_column("Card ID", no_wrap=True)
    tbl.add_column("Fac", no_wrap=True)
    tbl.add_column("$", justify="right")
    tbl.add_column("Acq%", justify="right")
    tbl.add_column("Play%", justify="right")
    tbl.add_column("GID WR", justify="right")
    tbl.add_column("IWA", justify="right")
    tbl.add_column("Rnd", justify="right")
    tbl.add_column("Ally", justify="right")
    tbl.add_column("Flag", no_wrap=True)

    for c in summary.cards:
        iwa_str = f"{c.iwa * 100:+.1f}%"
        rnd_str = f"{c.mean_acquire_round:.1f}" if c.mean_acquire_round is not None else "-"
        tbl.add_row(
            c.card_id,
            c.faction[:4],
            str(c.cost),
            f"{c.acquire_rate * 100:.1f}%",
            f"{c.play_rate * 100:.1f}%",
            f"{c.gid_win_rate * 100:.1f}%",
            iwa_str,
            rnd_str,
            str(c.ally_triggers),
            _flag_style(c.flag),
        )
    console.print(tbl)


def render_comparison(comp: ComparisonResult, console: Console | None = None) -> None:
    console = console or Console()
    header = (
        f"[bold]Baseline:[/bold] {comp.baseline.ruleset_name} ({comp.baseline.content_hash}) "
        f"-> WR [cyan]{comp.baseline.win_rate * 100:.1f}%[/cyan], Rounds {comp.baseline.mean_rounds:.2f}\n"
        f"[bold]Variant:[/bold]  {comp.variant.ruleset_name} ({comp.variant.content_hash}) "
        f"-> WR [cyan]{comp.variant.win_rate * 100:.1f}%[/cyan], Rounds {comp.variant.mean_rounds:.2f}\n"
        f"[bold]Paired Delta:[/bold] WR [bold]{comp.win_rate_delta * 100:+.2f}%[/bold] | "
        f"Rounds {comp.rounds_delta:+.2f} | "
        f"Flipped Loss->Win: [green]+{comp.seeds_flipped_to_win}[/green], "
        f"Win->Loss: [red]-{comp.seeds_flipped_to_loss}[/red]"
    )
    console.print(Panel(header, title="Paired-Seed A/B Comparison"))

    tbl = Table(title="Top Card Shifts (Baseline -> Variant)")
    tbl.add_column("Card ID")
    tbl.add_column("Cost", justify="right")
    tbl.add_column("Acq% Base -> Var", justify="right")
    tbl.add_column("Acq Delta", justify="right")
    tbl.add_column("IWA Base -> Var", justify="right")
    tbl.add_column("IWA Delta", justify="right")

    for d in comp.card_deltas[:12]:
        cost_str = (
            str(d.base_cost)
            if d.base_cost == d.variant_cost
            else f"{d.base_cost}->{d.variant_cost}"
        )
        tbl.add_row(
            d.card_id,
            cost_str,
            f"{d.base_acquire_rate * 100:.1f}% -> {d.variant_acquire_rate * 100:.1f}%",
            f"{d.acquire_rate_delta * 100:+.1f}%",
            f"{d.base_iwa * 100:+.1f}% -> {d.variant_iwa * 100:+.1f}%",
            f"{d.iwa_delta * 100:+.1f}%",
        )
    console.print(tbl)


def render_sweep(sweep: SweepResult, console: Console | None = None) -> None:
    console = console or Console()
    tbl = Table(
        title=f"Parameter Sweep: {sweep.card_id}:{sweep.field} ({sweep.num_games} paired games, policy={sweep.policy})"
    )
    tbl.add_column(sweep.field, justify="right")
    tbl.add_column("Team Win Rate", justify="right")
    tbl.add_column("Mean Rounds", justify="right")
    tbl.add_column("Card Acq%", justify="right")
    tbl.add_column("Card GID WR", justify="right")
    tbl.add_column("Card IWA", justify="right")
    tbl.add_column("Flag")

    for pt in sweep.points:
        tbl.add_row(
            str(pt.value),
            f"{pt.win_rate * 100:.1f}%",
            f"{pt.mean_rounds:.2f}",
            f"{pt.card_acquire_rate * 100:.1f}%",
            f"{pt.card_gid_win_rate * 100:.1f}%",
            f"{pt.card_iwa * 100:+.1f}%",
            _flag_style(pt.card_flag),
        )
    console.print(tbl)


def export_summary_json(summary: BatchSummary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(summary.model_dump_json(indent=2), encoding="utf-8")


def export_cards_csv(summary: BatchSummary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(CardBalanceMetrics.model_fields.keys())
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for c in summary.cards:
            writer.writerow(c.model_dump())
