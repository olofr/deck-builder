# Collaborative Deck Builder & Simulation Workbench

A modular **Python 3.12** collaborative (co-op) deck-building game engine paired with a headless Monte Carlo simulation and card-tuning CLI (`decksim`).

- [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md) — Architectural rules, baseline collaborative ruleset, modular exploration matrix, and simulation standards.
- [GLOSSARY.md](GLOSSARY.md) — Canonical definitions for all game mechanics, card types, swappable rule modules, and simulation metrics.

## Quickstart

```bash
# 1. Create virtualenv and install in editable mode with dev & web tools
uv venv
uv pip install -e ".[dev,web]"

# 2. Validate all YAML content packs and rulesets
.venv/bin/decksim validate

# 3. Run 500 simulated co-op games and view card balance telemetry
.venv/bin/decksim sim --games 500 --policy coop

# 4. Compare two rulesets (paired-seed A/B test)
.venv/bin/decksim compare --ruleset-a baseline_coop --ruleset-b shared_pool_coop --games 400

# 5. Sweep a card's cost to tune cost/benefit balance
.venv/bin/decksim sweep --card offense_skirmish --field cost --values 1,2,3,4 --games 300

# 6. Replay a single simulated game step by step
.venv/bin/decksim replay --seed 7

# 7. Play interactively in the terminal (you + an AI teammate)
.venv/bin/decksim play --humans 1 --players 2 --ai-policy support

# 8. Launch the browser-based tabletop UI (http://127.0.0.1:8000)
.venv/bin/decksim web
```

## Modular Architecture

All game content and ruleset choices are data-driven under `content/`:

- `content/cards/core_set.yaml` — Abstract cards across 4 literal factions (`offense`, `economy`, `utility`, `defense`) + `neutral` starters and role signature cards, supporting `primary_effects`, faction synergy (`ally_effects`), optional `scrap_effects`, and persistent `base` / `outpost` cards.
- `content/adversaries/core_bosses.yaml` — Cooperative adversaries with cycling telegraphed intents, round/threat escalation, base sieges, market wipes, and deck clutter.
- `content/roles/core_roles.yaml` — Asymmetric cooperative player roles (`Striker`, `Quartermaster`, `Tactician`, `Guardian`) with unique signature starter cards and passive triggers.
- `content/rulesets/` — Swappable rule module presets:
  - `baseline_coop.yaml` (Play-Whole-Hand + 5-slot Rotating Trade Row + Standard Reshuffle + Sequential Turns + Direct Assist)
  - `fixed_supply_coop.yaml` (Fixed Supply Market with continuously available card piles)
  - `shared_pool_coop.yaml` (Shared Team Trade Pool + No-Shuffle Discard Stacking + Randomized Turn-Order Deck)
  - `energy_gated_coop.yaml` (Energy-Gated Play Economy with fixed per-turn Energy budget)
  - `asymmetric_roles_coop.yaml` (Asymmetric player roles with signature starter cards and passive abilities)
  - `asymmetric_gifting_coop.yaml` (Asymmetric roles + Market Card Gifting directly into teammates' discard piles)

## Running Tests & Linting

```bash
.venv/bin/pytest
.venv/bin/ruff check src tests
```
