"""Swappable Phase Progression modules (Single-Stage vs. Multi-Phase Scenarios)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState, PlayerState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.phases import PhaseDef, PhaseSetDef, PhaseTransitionKind
from deck_builder.schemas.ruleset import RulesetConfig

ResetIntentsFn = Callable[[GameState, DeterministicRNG], None]


class PhaseModule(Protocol):
    name: str

    def setup_phases(
        self, state: GameState, phase_set: PhaseSetDef | None, ruleset: RulesetConfig
    ) -> None: ...

    def current_phase(self, state: GameState, phase_set: PhaseSetDef | None) -> PhaseDef | None: ...

    def allows_market_buy(self, state: GameState, phase_set: PhaseSetDef | None) -> bool: ...

    def get_phase_actions(
        self, state: GameState, player: PlayerState, phase_set: PhaseSetDef | None
    ) -> list[Action]: ...

    def apply_phase_action(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        phase_set: PhaseSetDef | None,
    ) -> None: ...

    def apply_combat_output(
        self,
        state: GameState,
        amount: int,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> int: ...

    def on_round_end(
        self,
        state: GameState,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> None: ...


class SingleStagePhase:
    """Classic single-stage encounter: reduce Adversary HP to 0 with market always open."""

    name = "single_stage"

    def setup_phases(
        self, state: GameState, phase_set: PhaseSetDef | None, ruleset: RulesetConfig
    ) -> None:
        state.phase_index = 0
        state.phase_id = ""
        state.phase_round = 1
        state.phase_progress = 0
        state.phase_target = 0
        state.phase_completed_all = False

    def current_phase(self, state: GameState, phase_set: PhaseSetDef | None) -> PhaseDef | None:
        return None

    def allows_market_buy(self, state: GameState, phase_set: PhaseSetDef | None) -> bool:
        return True

    def get_phase_actions(
        self, state: GameState, player: PlayerState, phase_set: PhaseSetDef | None
    ) -> list[Action]:
        return []

    def apply_phase_action(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        phase_set: PhaseSetDef | None,
    ) -> None:
        raise ValueError(f"SingleStagePhase does not support phase action: {action}")

    def apply_combat_output(
        self,
        state: GameState,
        amount: int,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> int:
        dealt = min(state.adversary.hp, amount)
        state.adversary.hp -= dealt
        state.telemetry.damage_dealt_total += dealt
        state.log(f"Deals {dealt} combat (Adversary HP: {state.adversary.hp})")
        return dealt

    def on_round_end(
        self,
        state: GameState,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> None:
        state.phase_round += 1


class MultiPhaseProgression:
    """Multi-act cooperative progression (e.g. Prepare -> The Heist -> The Escape)."""

    name = "multi_phase"

    def setup_phases(
        self, state: GameState, phase_set: PhaseSetDef | None, ruleset: RulesetConfig
    ) -> None:
        if phase_set is None or not phase_set.phases:
            raise ValueError("multi_phase module requires a non-empty PhaseSetDef")
        first = phase_set.phases[0]
        state.phase_index = 0
        state.phase_id = first.id
        state.phase_round = 1
        state.phase_progress = 0
        state.phase_target = first.target_progress(ruleset.num_players)
        state.phase_completed_all = False

    def current_phase(self, state: GameState, phase_set: PhaseSetDef | None) -> PhaseDef | None:
        if phase_set is None or not (0 <= state.phase_index < len(phase_set.phases)):
            return None
        return phase_set.phases[state.phase_index]

    def allows_market_buy(self, state: GameState, phase_set: PhaseSetDef | None) -> bool:
        phase = self.current_phase(state, phase_set)
        return True if phase is None else phase.allow_market_buy

    def get_phase_actions(
        self, state: GameState, player: PlayerState, phase_set: PhaseSetDef | None
    ) -> list[Action]:
        phase = self.current_phase(state, phase_set)
        if phase is None or phase.allow_market_buy:
            return []
        actions: list[Action] = []
        if phase.improvise_cover_cost > 0 and player.trade >= phase.improvise_cover_cost:
            actions.append(
                Action(action_type=ActionType.BRIBE_COVER, amount=phase.improvise_cover_cost)
            )
        if (
            phase.cool_threat_cost > 0
            and player.trade >= phase.cool_threat_cost
            and state.adversary.threat > 0
        ):
            actions.append(Action(action_type=ActionType.COOL_HEAT, amount=phase.cool_threat_cost))
        return actions

    def apply_phase_action(
        self,
        state: GameState,
        player: PlayerState,
        action: Action,
        phase_set: PhaseSetDef | None,
    ) -> None:
        phase = self.current_phase(state, phase_set)
        if phase is None:
            raise ValueError("No active phase")
        if action.action_type == ActionType.BRIBE_COVER:
            cost = phase.improvise_cover_cost
            if cost <= 0 or player.trade < cost:
                raise ValueError("Insufficient trade for improvised cover")
            player.trade -= cost
            state.team_shield += phase.improvise_cover_amount
            state.log(
                f"Spends {cost} Trade for +{phase.improvise_cover_amount} Improvised Cover "
                f"(Shield={state.team_shield})"
            )
        elif action.action_type == ActionType.COOL_HEAT:
            cost = phase.cool_threat_cost
            if cost <= 0 or player.trade < cost or state.adversary.threat <= 0:
                raise ValueError("Cannot reduce threat with trade")
            player.trade -= cost
            state.adversary.threat = max(0, state.adversary.threat - phase.cool_threat_amount)
            state.log(
                f"Spends {cost} Trade to reduce Threat by {phase.cool_threat_amount} "
                f"(Threat={state.adversary.threat})"
            )
        else:
            raise ValueError(f"Unsupported phase action: {action}")

    def apply_combat_output(
        self,
        state: GameState,
        amount: int,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> int:
        phase = self.current_phase(state, phase_set)
        if phase is None or phase_set is None:
            return 0
        state.phase_progress += amount
        state.telemetry.damage_dealt_total += amount
        if phase.transition_kind == PhaseTransitionKind.PROGRESS_TARGET:
            state.log(
                f"Adds +{amount} {phase.name} progress "
                f"({min(state.phase_progress, state.phase_target)}/{state.phase_target})"
            )
            if state.phase_progress >= state.phase_target:
                self._advance_phase(state, phase_set, ruleset, rng, reset_intents_fn, carryover=0)
        else:
            state.log(f"Gathers +{amount} Prep Intel (total={state.phase_progress})")
        return amount

    def on_round_end(
        self,
        state: GameState,
        phase_set: PhaseSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
    ) -> None:
        phase = self.current_phase(state, phase_set)
        if phase is None or phase_set is None:
            return
        if (
            phase.transition_kind == PhaseTransitionKind.FIXED_ROUNDS
            and phase.duration_rounds is not None
            and state.phase_round >= phase.duration_rounds
        ):
            carryover = 0
            if phase.carryover_progress_divisor > 0:
                carryover = min(
                    phase.carryover_progress_cap,
                    state.phase_progress // phase.carryover_progress_divisor,
                )
            self._advance_phase(
                state, phase_set, ruleset, rng, reset_intents_fn, carryover=carryover
            )
        else:
            state.phase_round += 1

    def _advance_phase(
        self,
        state: GameState,
        phase_set: PhaseSetDef,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
        reset_intents_fn: ResetIntentsFn,
        carryover: int,
    ) -> None:
        next_idx = state.phase_index + 1
        if next_idx >= len(phase_set.phases):
            state.phase_completed_all = True
            state.phase_progress = state.phase_target
            state.log(f"Completed final phase ({state.phase_id})!")
            return

        prev_name = phase_set.phases[state.phase_index].name
        next_phase = phase_set.phases[next_idx]
        state.phase_index = next_idx
        state.phase_id = next_phase.id
        state.phase_round = 1
        state.phase_target = next_phase.target_progress(ruleset.num_players)
        state.phase_progress = (
            min(carryover, max(0, state.phase_target - 1)) if state.phase_target > 0 else carryover
        )
        bonus_note = (
            f" (Prep Intel head-start: +{state.phase_progress})" if state.phase_progress > 0 else ""
        )
        state.log(f"=== Phase Transition: {prev_name} -> {next_phase.name}{bonus_note} ===")
        reset_intents_fn(state, rng)
