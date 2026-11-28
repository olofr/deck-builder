"""Smoke tests for decksim CLI commands."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from deck_builder.cli.main import cli


def test_cli_validate() -> None:
    runner = CliRunner()
    res = runner.invoke(cli, ["validate"])
    assert res.exit_code == 0, res.output
    assert "Core Abstract Set" in res.output
    assert "baseline_coop" in res.output


def test_cli_sim_and_exports(tmp_path: Path) -> None:
    runner = CliRunner()
    json_out = tmp_path / "summary.json"
    csv_out = tmp_path / "cards.csv"
    res = runner.invoke(
        cli,
        [
            "sim",
            "--games",
            "30",
            "--policy",
            "coop",
            "--json-out",
            str(json_out),
            "--csv-out",
            str(csv_out),
        ],
    )
    assert res.exit_code == 0, res.output
    assert json_out.exists()
    assert csv_out.exists()


def test_cli_compare_and_sweep_and_replay() -> None:
    runner = CliRunner()
    r_cmp = runner.invoke(
        cli,
        [
            "compare",
            "--ruleset-a",
            "baseline_coop",
            "--ruleset-b",
            "shared_pool_coop",
            "--games",
            "20",
        ],
    )
    assert r_cmp.exit_code == 0, r_cmp.output

    r_swp = runner.invoke(
        cli,
        [
            "sweep",
            "--card",
            "offense_skirmish",
            "--field",
            "cost",
            "--values",
            "1,3",
            "--games",
            "20",
        ],
    )
    assert r_swp.exit_code == 0, r_swp.output

    r_rep = runner.invoke(cli, ["replay", "--seed", "0"])
    assert r_rep.exit_code == 0, r_rep.output
    assert "State Hash:" in r_rep.output
