"""Tier 1 & 2 parameterized HeuristicAgent with role-aware co-op presets."""

from __future__ import annotations

from dataclasses import dataclass

from deck_builder.agents.base import Agent
from deck_builder.agents.random_agent import RandomValidAgent
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState, PlayerState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.cards import CardDef, CardType, EffectDef, EffectKind, Faction


@dataclass(frozen=True)
class HeuristicWeights:
    """Tunable evaluation weights for card play, market buying, and scrap decisions."""

    trade_early: float = 2.4
    trade_late: float = 0.7
    combat: float = 1.9
    shield: float = 1.4
    heal: float = 1.5
    draw: float = 2.6
    thin: float = 2.3
    assist: float = 1.7
    threat: float = 2.0
    base_bonus: float = 2.6
    outpost_bonus: float = 3.2
    faction_synergy_bonus: float = 1.6
    scrap_combat_threshold_round: int = 8
    buy_threshold: float = 1.2


ROLE_PRESETS: dict[str, HeuristicWeights] = {
    "balanced": HeuristicWeights(),
    "striker": HeuristicWeights(
        trade_early=2.0,
        trade_late=0.4,
        combat=2.6,
        shield=0.9,
        heal=1.0,
        draw=2.6,
        thin=2.6,
        assist=1.2,
        faction_synergy_bonus=2.0,
        scrap_combat_threshold_round=6,
    ),
    "support": HeuristicWeights(
        trade_early=2.8,
        trade_late=1.1,
        combat=1.3,
        shield=2.0,
        heal=2.2,
        draw=2.5,
        thin=2.0,
        assist=2.5,
        threat=2.6,
        outpost_bonus=4.0,
        faction_synergy_bonus=1.6,
        scrap_combat_threshold_round=10,
    ),
}


class HeuristicAgent(Agent):
    """Fast rule-aware bot supporting balanced play and role-specialized co-op teams."""

    def __init__(self, role: str = "balanced", weights: HeuristicWeights | None = None) -> None:
        self.role = role
        self.name = f"heuristic:{role}"
        self.weights = weights or ROLE_PRESETS.get(role, HeuristicWeights())

    def choose_action(
        self,
        state: GameState,
        legal_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> Action:
        if len(legal_actions) == 1:
            return legal_actions[0]

        player = state.active_player()

        # 1. Play cards from hand first (prioritize draw & economy before buys)
        play_actions = [a for a in legal_actions if a.action_type == ActionType.PLAY_CARD]
        if play_actions:
            return max(
                play_actions,
                key=lambda a: (
                    self._score_play(state, player, cards_by_id[a.card_id or ""]),
                    -(a.card_index or 0),
                ),
            )

        # 2. Withdraw from shared pool if doing so unlocks a better affordable card
        withdraw_actions = [a for a in legal_actions if a.action_type == ActionType.WITHDRAW_TRADE]
        if withdraw_actions and self._should_withdraw(state, player, cards_by_id):
            return withdraw_actions[0]

        # 3. Buy or gift the highest-scoring affordable card (if above buy threshold)
        buy_actions = [
            a
            for a in legal_actions
            if a.action_type
            in (ActionType.BUY_MARKET, ActionType.BUY_ALWAYS_AVAILABLE, ActionType.BUY_FOR_ALLY)
        ]
        if buy_actions:
            best_buy = max(
                buy_actions,
                key=lambda a: self._score_buy_action(state, player, a, cards_by_id),
            )
            best_score = self._score_buy_action(state, player, best_buy, cards_by_id)
            if best_score >= self.weights.buy_threshold:
                return best_buy

        # 4. Spend spare Trade on phase improvised actions (Cool Heat / Bribe Cover) when market is closed
        cool_actions = [a for a in legal_actions if a.action_type == ActionType.COOL_HEAT]
        if cool_actions and state.adversary.threat >= 4:
            return cool_actions[0]
        bribe_actions = [a for a in legal_actions if a.action_type == ActionType.BRIBE_COVER]
        if bribe_actions:
            return bribe_actions[0]

        # 5. Activate scrap abilities when lethal, late-game, or weak starter/explorer card
        scrap_actions = [a for a in legal_actions if a.action_type == ActionType.ACTIVATE_SCRAP]
        if scrap_actions:
            for act in scrap_actions:
                cdef = cards_by_id[act.card_id or ""]
                if self._should_scrap(state, cdef):
                    return act

        # 6. Deposit leftover Trade into shared pool (if enabled) before ending turn
        deposit_actions = [a for a in legal_actions if a.action_type == ActionType.DEPOSIT_TRADE]
        if deposit_actions and player.trade > 0:
            return deposit_actions[0]

        return Action(action_type=ActionType.END_TURN)

    def _deck_faction_counts(
        self, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> dict[Faction, int]:
        counts: dict[Faction, int] = {}
        for cid in player.all_deck_card_ids():
            f = cards_by_id[cid].faction
            if f != Faction.NEUTRAL:
                counts[f] = counts.get(f, 0) + 1
        return counts

    def _score_effect(self, state: GameState, eff: EffectDef, is_early: bool) -> float:
        w = self.weights
        hp_ratio = state.team_hp / max(1, state.max_team_hp)
        urgency_def = 1.45 if hp_ratio < 0.55 else 1.0
        if eff.kind == EffectKind.GAIN_TRADE:
            return eff.amount * (w.trade_early if is_early else w.trade_late)
        if eff.kind == EffectKind.GAIN_COMBAT:
            return eff.amount * w.combat
        if eff.kind == EffectKind.GAIN_SHIELD:
            return eff.amount * w.shield * urgency_def
        if eff.kind == EffectKind.HEAL_TEAM:
            missing = state.max_team_hp - state.team_hp
            return eff.amount * w.heal * (1.6 if missing >= 6 else 0.7)
        if eff.kind == EffectKind.DRAW:
            return eff.amount * w.draw
        if eff.kind == EffectKind.ALLY_DRAW:
            return eff.amount * (w.draw * 0.9 + w.assist * 0.4)
        if eff.kind == EffectKind.ALLY_TRADE:
            return eff.amount * (w.assist * (1.2 if is_early else 0.6))
        if eff.kind == EffectKind.ALLY_COMBAT:
            return eff.amount * (w.combat * 0.95)
        if eff.kind == EffectKind.SCRAP_HAND_OR_DISCARD:
            return eff.amount * (w.thin if is_early else w.thin * 0.5)
        if eff.kind == EffectKind.CONTRIBUTE_TRADE_POOL:
            return eff.amount * (w.assist * 1.1)
        if eff.kind == EffectKind.CONTRIBUTE_COMBAT_POOL:
            return eff.amount * w.combat
        if eff.kind == EffectKind.REDUCE_THREAT:
            return eff.amount * w.threat * (1.6 if state.adversary.threat >= 5 else 0.85)
        if eff.kind == EffectKind.GAIN_ENERGY:
            return eff.amount * 2.0
        return 0.0

    def _score_play(self, state: GameState, player: PlayerState, cdef: CardDef) -> float:
        is_early = state.round_num <= 6
        effects = list(cdef.primary_effects)
        if state.phase_id and state.phase_id in cdef.phase_effects:
            effects.extend(cdef.phase_effects[state.phase_id])
        score = sum(self._score_effect(state, e, is_early) for e in effects)
        # Prefer playing draw/energy cards first so we see full hand before energy runs out
        if any(e.kind in (EffectKind.DRAW, EffectKind.GAIN_ENERGY) for e in effects):
            score += 5.0
        if cdef.card_type in (CardType.BASE, CardType.OUTPOST):
            score += 3.0
        # Normalize slightly by play_cost in energy-gated mode
        if player.energy > 0 and cdef.play_cost > 0:
            score = score / (0.6 + 0.4 * cdef.play_cost)
        return score

    def _score_buy_action(
        self,
        state: GameState,
        buyer: PlayerState,
        action: Action,
        cards_by_id: dict[str, CardDef],
    ) -> float:
        cdef = cards_by_id[action.card_id or ""]
        if action.action_type == ActionType.BUY_FOR_ALLY and action.target_player is not None:
            recipient = state.players[action.target_player]
            # Gift when the card fits the teammate's deck/role meaningfully better than buyer's
            return self._score_buy(state, recipient, cdef, cards_by_id) - 0.35
        return self._score_buy(state, buyer, cdef, cards_by_id)

    def _score_buy(
        self,
        state: GameState,
        player: PlayerState,
        cdef: CardDef,
        cards_by_id: dict[str, CardDef],
    ) -> float:
        w = self.weights
        is_early = state.round_num <= 6 and state.phase_id in ("", "prepare")
        val = sum(self._score_effect(state, e, is_early) for e in cdef.primary_effects)

        # Value phase-specific payoffs so bots recruit Heist Tech & Escape Gear during Prepare
        for phase_id, peffs in cdef.phase_effects.items():
            weight = 0.55 if phase_id == "prepare" else 0.72
            val += weight * sum(self._score_effect(state, e, phase_id == "prepare") for e in peffs)

        same_faction = (
            self._deck_faction_counts(player, cards_by_id).get(cdef.faction, 0)
            if cdef.faction != Faction.NEUTRAL
            else 0
        )
        if cdef.ally_effects:
            synergy_prob = min(0.85, 0.22 * same_faction)
            ally_val = sum(self._score_effect(state, e, is_early) for e in cdef.ally_effects)
            val += ally_val * synergy_prob + (w.faction_synergy_bonus if same_faction >= 2 else 0.0)

        # Reward aligning purchases with the player's assigned asymmetric role specialization
        role_faction_map = {
            "role_striker": Faction.OFFENSE,
            "role_quartermaster": Faction.ECONOMY,
            "role_tactician": Faction.UTILITY,
            "role_guardian": Faction.DEFENSE,
            "role_safecracker": Faction.TECH,
            "role_fixer": Faction.INSIDER,
            "role_grifter": Faction.CREW,
            "role_wheelman": Faction.ESCAPE,
        }
        if player.role_id and role_faction_map.get(player.role_id) == cdef.faction:
            val += 1.5

        if cdef.scrap_effects:
            val += 0.35 * sum(self._score_effect(state, e, False) for e in cdef.scrap_effects)

        if cdef.card_type == CardType.OUTPOST:
            val += w.outpost_bonus
        elif cdef.card_type == CardType.BASE:
            val += w.base_bonus

        # Slight preference to buy stronger cards over always-available basic late-game
        if "basic" in cdef.tags and state.round_num >= 6:
            val -= 2.0

        # Reward spending available trade on higher-impact cards while penalizing overpriced traps
        efficiency = val / max(1.0, float(cdef.cost))
        return val * 0.55 + efficiency * 1.45 - 0.15 * cdef.cost

    def _should_withdraw(
        self, state: GameState, player: PlayerState, cards_by_id: dict[str, CardDef]
    ) -> bool:
        # Withdraw if there is a market card costing more than current trade but <= trade + pool
        max_possible = player.trade + state.shared_trade_pool
        visible = [c.card_id for c in state.market.trade_row] + [
            cid for cid, pile in state.market.fixed_piles.items() if pile
        ]
        return any(player.trade < cards_by_id[cid].cost <= max_possible for cid in visible)

    def _should_scrap(self, state: GameState, cdef: CardDef) -> bool:
        scrap_combat = sum(e.amount for e in cdef.scrap_effects if e.kind == EffectKind.GAIN_COMBAT)
        # Always scrap if it secures lethal / phase completion
        if state.phase_id:
            remaining_target = max(0, state.phase_target - state.phase_progress)
            if remaining_target > 0 and scrap_combat >= remaining_target:
                return True
            # Burn basic phones/low-cost cards during Heist or Escape when market is closed
            if state.phase_id != "prepare" and cdef.cost <= 2 and scrap_combat > 0:
                return True
            return False
        if scrap_combat >= state.adversary.hp:
            return True
        # Otherwise scrap low-cost economy/basic cards once past early-game ramp
        if state.round_num >= self.weights.scrap_combat_threshold_round and cdef.cost <= 2:
            return True
        return False


def build_agent_team(policy: str, num_players: int) -> list[Agent]:
    """Construct a list of agents for a game given a policy name.

    Supported policies:
      - 'random'
      - 'balanced'
      - 'striker'
      - 'support'
      - 'coop' (assigns complementary striker/support/balanced roles across players)
    """
    if policy == "random":
        return [RandomValidAgent() for _ in range(num_players)]
    if policy in ROLE_PRESETS:
        return [HeuristicAgent(role=policy) for _ in range(num_players)]
    if policy == "coop":
        cycle = ["striker", "support", "balanced", "striker"]
        return [HeuristicAgent(role=cycle[i % len(cycle)]) for i in range(num_players)]
    raise ValueError(
        f"Unknown agent policy '{policy}'. Expected one of: random, balanced, striker, support, coop"
    )
