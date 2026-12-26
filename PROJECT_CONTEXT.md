# Collaborative Deck Builder — Project Context & Rules

> Living document capturing the vision, architectural principles, baseline rules, modular mechanics to explore, and simulation/balancing standards for this project. Update this file whenever core rules or design decisions change.

---

## 1. Project Vision & Goals

We are building a **modular collaborative (co-op) deck-building game** paired with a **headless simulation and balance-tuning workbench**.

### Primary Objectives
1. **Modular Game Mechanics**: Every major rule subsystem (turn order, market, resource economy, deck cycling, collaboration mechanics, adversary AI) must be swappable so we can prototype, combine, and compare different game designs without rewriting the core engine.
2. **Simulation-Driven Balancing**: The game engine must run deterministically and headlessly at high speed so bots can simulate thousands of games to evaluate card cost/benefit curves, detect degenerate combos, and compare rule variants.
3. **Human Playability & Rapid Iteration**: Card pools, scenarios, and rule presets should be data-driven (human-readable config files) so designers can tweak numbers, run a batch simulation, inspect balance reports, and playtest interactively.

---

## 2. Architectural Principles & Project Rules

These rules govern all code and data in the repository:

1. **Pure, Deterministic Engine Core**
   - The core simulation engine has **zero UI, network, or filesystem side effects**.
   - All randomness flows exclusively through an injected, seedable PRNG (`seed`). Given the same ruleset, card pool, seed, and agent decisions, a game must replay identically.
   - `GameState` is serializable (JSON) to support replays, bug reproduction, mid-game snapshots, and bot lookahead.
2. **Data-Driven Content Over Hardcoded Cards**
   - Cards, enemies, scenarios, starting decks, and rulesets live in schema-validated data files.
   - Cards express behavior by composing reusable **Effect Primitives** and **Event Hooks** rather than bespoke per-card classes whenever possible.
3. **Strict Separation of Concerns**
   - `engine`: State transitions, legal-action generation, effect resolution, event hooks, and ruleset modules.
   - `content`: Card definitions, decks, encounters, scenarios, and ruleset presets.
   - `agents`: Bot policies (random, heuristic, role-aware, search-based) and human input adapters—all consuming the same `Observation -> Action` interface.
   - `sim`: Batch runner, paired-seed A/B experiments, parameter sweeps, and balance telemetry/reporting.
   - `ui` *(later phase)*: CLI / Web playtester and visual balance dashboard consuming the same engine.
4. **Invariants & Safety Guards**
   - Every state transition must preserve engine invariants (e.g., card conservation across zones, valid resource bounds, finite turn/action caps to catch infinite loops during simulation).
   - Every new mechanic or effect primitive must ship with deterministic unit tests and a quick fuzz/random-bot smoke test.
5. **Versioned Experiments**
   - Balance runs record the exact content hash / config snapshot, ruleset preset, bot versions, and seed range so results are comparable over time.
6. **Self-Contained Mechanical Vocabulary**
   - Never reference existing or external games in documentation, ruleset names, or code comments. Describe every mechanic directly by its rules and define shared terminology in [GLOSSARY.md](GLOSSARY.md).

---

## 3. Baseline Collaborative Game Rules (v0.1 Draft)

*This baseline gives us a playable, simulatable starting point ("Vertical Slice"). Every bracketed subsystem is designed as a swappable module; see [GLOSSARY.md](GLOSSARY.md) for canonical definitions.*

### 3.1 Setup
- **Players**: 2–4 cooperative players (default simulation benchmark: 2 and 3 players).
- **Starting Decks**: Each player starts with an identical basic deck (e.g., 10 cards: basic resource generators, basic threat/damage actions, and 1–2 basic assist/utility cards) — *later swappable with asymmetric player roles*.
- **Zones per Player**: `drawPile`, `hand`, `inPlay`, `bases`, `discardPile`, plus a global `trash` zone.
- **Shared Board**:
  - **Team Health / Morale** (shared loss condition) or individual player health.
  - **Objective / Adversary Track** (shared win condition, e.g., defeat boss HP or complete target progress).
  - **Threat / Escalation Track** (increases pressure over rounds).
  - **Card Market** (available cards players can acquire).

### 3.2 Turn / Round Structure *(Baseline: Sequential Turns + Adversary Phase)*
A **Round** consists of:
1. **Player Turns** (each player acts in turn order):
   - **Start of Turn**: Trigger `onTurnStart` hooks; activate persistent bases; apply pending ally bonuses; reset per-turn resources.
   - **Action / Buy Phase**: Play cards from hand, trigger faction synergies, activate optional scrap abilities, assist allies, and acquire cards from the market using available Trade.
   - **Cleanup Phase**: Move played Actions and remaining hand cards to discard (Bases/Outposts remain in play); draw `handSize` (default: 5) cards from `drawPile` (cycling `discardPile` when empty).
2. **Adversary / Environment Phase**:
   - Resolve the telegraphed adversary intent (deals damage, sieges bases, adds clutter to decks, raises threat, heals, or wipes market slots).
   - Escalate damage on round and threat thresholds, then reveal the next intent.
3. **End of Round Check**:
   - Evaluate win/loss conditions and `onRoundEnd` hooks.

### 3.3 Win & Loss Conditions *(Baseline)*
- **Victory**: Adversary HP reaches `0` (or Shared Objective progress reaches target).
- **Defeat**: Team Health reaches `0`, Threat reaches maximum threshold, or round limit is exceeded.

### 3.4 Card Schema (Conceptual)
Every card is defined declaratively with:
- `id`, `name`, `faction`, `card_type` (`action`, `base`, `outpost`, `clutter`), `tags`
- `cost`: Trade cost to acquire from market (and `play_cost` for Energy-Gated play)
- `defense`: Hit points for persistent `base` / `outpost` cards
- `primary_effects`: Ordered list of atomic effect primitives (`gain_trade`, `gain_combat`, `gain_shield`, `heal_team`, `draw`, `ally_draw`, `ally_trade`, `ally_combat`, `scrap_hand_or_discard`, `contribute_trade_pool`, `contribute_combat_pool`, `reduce_threat`, `gain_energy`)
- `ally_effects`: Faction synergy bonus effects triggered when 2+ cards of the same faction are in play
- `scrap_effects`: Optional burst effects gained by permanently moving an in-play card to Trash

---

## 4. Modular Mechanics Matrix (Exploration Space)

Each row represents an axis we want to experiment with by swapping a single module in the ruleset config (see [GLOSSARY.md](GLOSSARY.md) for detailed mechanic definitions):

| Subsystem | Baseline Module (v0.1) | Alternative Modules to Explore |
| :--- | :--- | :--- |
| **Turn Order** | Fixed sequential player turns + adversary phase | Randomized turn-order deck each round; simultaneous planning & resolution; free-order interleaved actions |
| **Economy** | Play-whole-hand (cards generate Trade, Combat, Shield/Heal, and Assists freely) | Energy-gated play (fixed per-turn Energy budget spent via `play_cost`); persistent banked resources; multi-resource |
| **Market** | Rotating trade row (5 face-up slots from market deck + always-available basic card) | Fixed supply piles (all card types continuously available while copies remain); post-encounter draft packs; shared team unlock tiers |
| **Deck Cycling** | Standard reshuffle of discard into draw pile | No-shuffle stack ordering (flip discard onto draw pile preserving order); exhaust-heavy decks |
| **Collaboration** | Direct buff/assist cards + cross-player Base faction synergy | Shared resource pool / Trade banking (`shared_pool`); market card gifting to ally discard (`card_gifting`); reaction cards played on allies' turns |
| **Player Identity** | Symmetric starting decks (`symmetric`) | Asymmetric cooperative roles (`asymmetric_roles`: unique signature starter cards + deterministic passive triggers) |
| **Phase Progression** | Single-stage adversary battle (`single_stage`) | Multi-phase scenario progression (`multi_phase`: fixed-round prep + progress-target execution phases, market gating, `phase_effects`, improvised cash actions, phase-scoped intents) |
| **Adversary / Crisis** | Single Boss with cycling telegraphed intent deck | Multi-target enemies + locations; escalating crisis deck; phase-scoped security responses; deck-polluting clutter cards |

---

## 5. Simulation & Card Tuning Standards

### 5.1 Agent Tiers
- **Tier 0 — Random Valid Bot**: Picks uniformly from legal actions. Used for invariant fuzzing, crash detection, and infinite-loop checks.
- **Tier 1 — Configurable Heuristic Bot**: Scores legal actions using parameterized weights (economy vs. tempo vs. defense vs. team assist) and buy-priority curves.
- **Tier 2 — Role-Aware / Cooperative Heuristic Bot**: Coordinates complementary team roles (e.g., Striker + Support + Balanced), aligns purchases with assigned role specialization, manages shared pools, evaluates market card gifting to teammates, and adapts card scoring to active/upcoming phases.
- **Tier 3 — Lookahead / Search Bot** *(future)*: Beam search or Monte Carlo tree search over short horizons to approximate high-skill human play and uncover hidden combo ceilings.

### 5.2 Key Balance Metrics
Every simulation batch outputs structured telemetry (JSON/CSV + terminal tables; full definitions in [GLOSSARY.md](GLOSSARY.md)):

- **Game-Level Health**:
  - Win rate (target sweet spot configurable, e.g., 45%–65% for balanced difficulty)
  - Turn distribution (mean / median / p90 rounds to win vs. lose)
  - Tension metric (average remaining Team HP on wins and remaining Adversary HP on losses)
  - Stalemate / timeout / error rate (must be `0%`)
- **Card-Level Tuning Metrics**:
  - **Acquire Rate (`Acq%`)**: Fraction of affordable offers on which the card is bought.
  - **Play Rate (`Play%`)**: Fraction of draws on which the card is played.
  - **Games-in-Deck Win Rate (`GID WR`)** & **Improvement When Acquired (`IWA`)**: Win rate in games where the card was acquired minus win rate in games where the card was affordable (offered) and passed, eliminating survivorship bias from early defeats.
  - **Dominance / Dead-Card Flags**: Automated alerts (`OVERPOWERED`, `MUST_BUY`, `UNDERPOWERED`, `NEVER_BOUGHT`, `BALANCED`, `LOW_SAMPLE`).

### 5.3 Experimental Rigor
- **Paired-Seed A/B Testing**: Compare candidate card tweaks or rule modules on the exact same seed list to minimize Monte Carlo variance.
- **Sensitivity Sweeps**: Sweep a card's cost (`cost ± 1`) or primary effect magnitude (`val ± 1`) and measure win-rate and acquire-rate elasticity.

---

## 6. Locked-In Design Decisions

- [x] **Tech Stack**: **Python 3.12** (`Pydantic` for schemas/validation, `PyYAML` for data files, `Click` + `Rich` for CLI/tables, `Pytest` + `Ruff` for testing/linting, lightweight `dataclass(slots=True)` in the hot simulation loop; optional `Polars`/`Jupyter` extra for notebook analysis).
- [x] **Core Play Loop Flavor**: **Play-whole-hand trade-row baseline** (cards generate Trade + Combat + Shield/Heal + Assist, rotating 5-slot Trade Row + unlimited basic card, Faction Synergy triggers, optional Scrap abilities, and persistent Bases/Outposts) — with economy, market, cycling, turn order, co-op, identity, and phase progression layers implemented as **swappable rule modules**.
- [x] **Theme / Setting (v0.1+)**: Abstract literal baseline (`core_set.yaml`) preserved alongside data-driven themed scenarios (`content/cards/heist_set.yaml`, `content/phases/grand_heist_phases.yaml`, `content/roles/heist_crew.yaml`, `content/adversaries/heist_security.yaml`) loaded purely via `RulesetConfig` content pointers.
- [x] **First Playable Interface**: **CLI first** (`decksim play`, `decksim sim`, `decksim compare`, `decksim sweep`, `decksim replay`, `decksim validate`), followed by zero-build FastAPI tabletop web UI (`decksim web`).

---

## 7. Changelog / Decision Log

| Date | Decision | Rationale |
| :--- | :--- | :--- |
| 2026-11-28 | Created initial `PROJECT_CONTEXT.md` | Establish shared rules, modular exploration axes, and simulation metrics before writing code. |
| 2026-11-28 | Selected Python 3.12 stack, play-whole-hand trade-row modular baseline, abstract placeholders, and CLI-first interface | Prioritizes rapid mechanical iteration, statistical balance analysis, clean modular swapping, and zero UI overhead while validating core gameplay and simulation metrics. |
| 2026-11-28 | Enforced self-contained mechanical vocabulary and added `GLOSSARY.md` | Keeps design docs, rulesets, and code self-contained and unambiguous without referencing existing external games. |
| 2026-11-29 | Added zero-build FastAPI + Vanilla HTML/CSS/ES-module playable tabletop web UI (`decksim web`) | Provides tactile playtesting for solo+AI and local hotseat directly backed by `GameEngine` with zero duplicated rules or Node toolchain overhead. |
| 2026-12-13 | Added swappable `identity_module` (`asymmetric_roles` via `content/roles/core_roles.yaml`) and `card_gifting` co-op module (`BUY_FOR_ALLY`) | Enables asymmetric team specialization and cross-player deck building while keeping `MarketModule`, `CoopModule`, and `IdentityModule` decoupled and preserving exact card UID conservation. |
| 2026-12-26 | Added swappable `phase_module` (`multi_phase`), scenario content pointers on `RulesetConfig`, card `phase_effects`, and the 3-Act Heist scenario (`grand_heist_coop` & `grand_heist_pool_coop`) | Enables multi-act games (Prepare → The Heist → The Escape) where early drafting of Crew, Tech, Insiders, and Escape cards pays off in later closed-market execution acts—without hardcoding theme logic into `engine/`. |
