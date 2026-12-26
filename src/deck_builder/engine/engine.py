"""Pure, deterministic GameEngine coordinating modules, effects, hooks, and adversary AI."""

from __future__ import annotations

from deck_builder.content.loader import ContentBundle
from deck_builder.engine.effects import EffectContext, resolve_effects
from deck_builder.engine.hooks import EventType, GameEvent, HookBus
from deck_builder.engine.modules.registry import ModuleSet, resolve_modules
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import (
    AdversaryState,
    BaseInstance,
    CardInstance,
    GameState,
    MarketState,
    PlayerState,
)
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.adversary import AdversaryIntentDef, IntentEffectKind
from deck_builder.schemas.cards import CardDef, CardType, EffectDef, Faction
from deck_builder.schemas.roles import RoleDef


class GameEngine:
    """Stateless orchestrator operating on GameState + DeterministicRNG."""

    def __init__(self, bundle: ContentBundle, hooks: HookBus | None = None) -> None:
        self.bundle = bundle
        self.card_set = bundle.card_set
        self.cards_by_id: dict[str, CardDef] = bundle.card_set.by_id()
        self.roles_by_id: dict[str, RoleDef] = (
            bundle.role_set.by_id() if bundle.role_set is not None else {}
        )
        self.adversary_def = bundle.adversary
        self.intents_by_id: dict[str, AdversaryIntentDef] = {
            i.id: i for i in bundle.adversary.intents
        }
        self.ruleset = bundle.ruleset
        self.modules: ModuleSet = resolve_modules(bundle.ruleset)
        self.hooks = hooks or HookBus()

    def init_game(self, seed: int, record_log: bool = False) -> tuple[GameState, DeterministicRNG]:
        rng = DeterministicRNG(seed)
        adv_hp = self.adversary_def.total_hp(self.ruleset.num_players)

        state = GameState(
            seed=seed,
            round_num=1,
            turn_queue=[],
            active_actor="",
            players=[PlayerState(player_id=i) for i in range(self.ruleset.num_players)],
            team_hp=self.ruleset.initial_team_hp(),
            max_team_hp=self.ruleset.max_team_hp,
            team_shield=0,
            shared_trade_pool=0,
            market=MarketState(),
            adversary=AdversaryState(
                adversary_id=self.adversary_def.id,
                hp=adv_hp,
                max_hp=adv_hp,
                threat=0,
                intent_deck=[],
                intent_discard=[],
                next_intent_id="",
            ),
            record_log=record_log,
        )

        # Initialize phase state (no-op for single_stage; Act I for multi_phase)
        self.modules.phase.setup_phases(state, self.bundle.phase_set, self.ruleset)
        self._reset_adversary_intents_for_phase(state, rng)

        # Assign symmetric or asymmetric player roles
        self.modules.identity.assign_roles(state, self.bundle.role_set, self.ruleset, rng)

        # Build starter decks & initial hands
        for player in state.players:
            starter = self.modules.identity.starter_deck_for_player(
                player, self.card_set, self.roles_by_id
            )
            for cid, count in starter.items():
                for _ in range(count):
                    player.draw_pile.append(state.allocate_card(cid))
            rng.shuffle(player.draw_pile)
            self.modules.cycling.draw_cards(state, player, self.ruleset.hand_size, rng)

        # Setup market
        self.modules.market.setup_market(state, self.card_set, rng, self.ruleset.market_params)

        # Start Round 1 turn queue
        state.turn_queue = self.modules.turn_order.build_round_queue(self.ruleset.num_players, rng)
        self._advance_to_next_player_or_terminal(state, rng)
        return state, rng

    def _reset_adversary_intents_for_phase(self, state: GameState, rng: DeterministicRNG) -> None:
        """Build and shuffle the adversary intent deck filtered to the active phase."""
        matching = [
            i.id
            for i in self.adversary_def.intents
            if not i.phases or (state.phase_id and state.phase_id in i.phases)
        ]
        if not matching:
            matching = [i.id for i in self.adversary_def.intents]
        rng.shuffle(matching)
        state.adversary.intent_deck = matching
        state.adversary.intent_discard = []
        state.adversary.next_intent_id = state.adversary.intent_deck.pop()

    def get_legal_actions(self, state: GameState) -> list[Action]:
        if state.status != "ongoing":
            return []
        player = state.active_player()
        if player.actions_taken_this_turn >= self.ruleset.max_actions_per_turn:
            return [Action(action_type=ActionType.END_TURN)]

        actions: list[Action] = []
        num_players = len(state.players)

        # 1. Play cards from hand
        for idx, inst in enumerate(player.hand):
            cdef = self.cards_by_id[inst.card_id]
            if not self.modules.economy.can_play_card(
                state, player, cdef, self.ruleset.economy_params
            ):
                continue
            needs_ally_target = num_players > 2 and any(
                e.target == "ally" for e in (cdef.primary_effects + cdef.ally_effects)
            )
            if needs_ally_target:
                for ally_idx in range(num_players):
                    if ally_idx != player.player_id:
                        actions.append(
                            Action(
                                action_type=ActionType.PLAY_CARD,
                                card_index=idx,
                                card_id=inst.card_id,
                                target_player=ally_idx,
                            )
                        )
            else:
                default_ally = (player.player_id + 1) % num_players if num_players > 1 else None
                actions.append(
                    Action(
                        action_type=ActionType.PLAY_CARD,
                        card_index=idx,
                        card_id=inst.card_id,
                        target_player=default_ally
                        if any(
                            e.target == "ally" for e in (cdef.primary_effects + cdef.ally_effects)
                        )
                        else None,
                    )
                )

        # 2. Optional Scrap abilities on in-play cards
        for idx, inst in enumerate(player.in_play):
            cdef = self.cards_by_id[inst.card_id]
            if cdef.scrap_effects:
                actions.append(
                    Action(
                        action_type=ActionType.ACTIVATE_SCRAP,
                        card_index=idx,
                        card_id=inst.card_id,
                    )
                )

        # 3. Market buys & optional co-op market gifts (only when market is open in current phase)
        if self.modules.phase.allows_market_buy(state, self.bundle.phase_set):
            buy_actions = self.modules.market.get_buy_actions(state, player, self.cards_by_id)
            actions.extend(buy_actions)
            actions.extend(
                self.modules.coop.get_gift_actions(
                    state, player, buy_actions, self.cards_by_id, self.ruleset.coop_params
                )
            )

        # 4. Phase-specific improvised actions (e.g., spending cash for cover/heat when market is closed)
        actions.extend(self.modules.phase.get_phase_actions(state, player, self.bundle.phase_set))

        # 5. Co-op module actions (e.g., shared pool deposit/withdraw)
        actions.extend(self.modules.coop.get_coop_actions(state, player, self.ruleset.coop_params))

        # 6. End turn is always legal
        actions.append(Action(action_type=ActionType.END_TURN))
        return actions

    def apply_action(self, state: GameState, action: Action, rng: DeterministicRNG) -> None:
        if state.status != "ongoing":
            raise RuntimeError(f"Cannot apply action to terminal game ({state.status})")

        player = state.active_player()
        player.actions_taken_this_turn += 1

        if action.action_type == ActionType.PLAY_CARD:
            self._apply_play_card(state, player, action, rng)
        elif action.action_type == ActionType.ACTIVATE_SCRAP:
            self._apply_activate_scrap(state, player, action, rng)
        elif action.action_type in (
            ActionType.BUY_MARKET,
            ActionType.BUY_ALWAYS_AVAILABLE,
            ActionType.BUY_FOR_ALLY,
        ):
            if not self.modules.phase.allows_market_buy(state, self.bundle.phase_set):
                raise ValueError("Market purchases are closed during the current phase")
            self._apply_buy(state, player, action, rng)
        elif action.action_type in (ActionType.BRIBE_COVER, ActionType.COOL_HEAT):
            self.modules.phase.apply_phase_action(state, player, action, self.bundle.phase_set)
        elif action.action_type in (ActionType.DEPOSIT_TRADE, ActionType.WITHDRAW_TRADE):
            self.modules.coop.apply_coop_action(state, player, action, self.ruleset.coop_params)
        elif action.action_type == ActionType.END_TURN:
            self._apply_end_turn(state, player, rng)
            return
        else:
            raise ValueError(f"Unknown action type: {action.action_type}")

        self._check_terminal(state)
        if state.status == "ongoing":
            self._record_market_offers(state)

    def _apply_combat(self, state: GameState, amount: int, rng: DeterministicRNG) -> int:
        return self.modules.phase.apply_combat_output(
            state,
            amount,
            self.bundle.phase_set,
            self.ruleset,
            rng,
            self._reset_adversary_intents_for_phase,
        )

    def _make_effect_ctx(
        self,
        state: GameState,
        player: PlayerState,
        rng: DeterministicRNG,
        target_player_idx: int | None = None,
    ) -> EffectContext:
        return EffectContext(
            state=state,
            player=player,
            cards_by_id=self.cards_by_id,
            rng=rng,
            hooks=self.hooks,
            draw_fn=self.modules.cycling.draw_cards,
            target_player_idx=target_player_idx,
            max_shared_trade=int(self.ruleset.coop_params.get("max_shared_trade", 8)),
            apply_combat_fn=lambda amt: self._apply_combat(state, amt, rng),
        )

    def _resolve_role_effects(
        self,
        state: GameState,
        player: PlayerState,
        effects: list[EffectDef],
        target_player_idx: int | None,
        rng: DeterministicRNG,
    ) -> None:
        ctx = self._make_effect_ctx(state, player, rng, target_player_idx)
        resolve_effects(ctx, effects)

    def _apply_play_card(
        self, state: GameState, player: PlayerState, action: Action, rng: DeterministicRNG
    ) -> None:
        if action.card_index is None or not (0 <= action.card_index < len(player.hand)):
            raise ValueError(f"Invalid hand index in action: {action}")
        inst = player.hand.pop(action.card_index)
        cdef = self.cards_by_id[inst.card_id]
        if not self.modules.economy.can_play_card(state, player, cdef, self.ruleset.economy_params):
            raise ValueError(f"Card {cdef.id} cannot be played under current economy")

        self.modules.economy.on_card_played(state, player, cdef, self.ruleset.economy_params)
        state.telemetry.inc(state.telemetry.card_played, inst.card_id)
        state.log(f"Plays {cdef.name} ({cdef.faction.value})")

        if cdef.card_type in (CardType.BASE, CardType.OUTPOST):
            player.bases.append(
                BaseInstance(
                    uid=inst.uid,
                    card_id=inst.card_id,
                    current_defense=cdef.defense,
                    ally_triggered=False,
                )
            )
        else:
            player.in_play.append(inst)

        ctx = self._make_effect_ctx(state, player, rng, action.target_player)
        resolve_effects(ctx, cdef.primary_effects)
        if state.phase_id and state.phase_id in cdef.phase_effects:
            resolve_effects(ctx, cdef.phase_effects[state.phase_id])
        self._check_ally_synergies(state, player, rng, action.target_player)
        self.modules.identity.on_card_played(
            state,
            player,
            cdef,
            self.roles_by_id,
            lambda st, pl, effs, tgt: self._resolve_role_effects(st, pl, effs, tgt, rng),
            action.target_player,
        )
        self.hooks.emit(
            state,
            GameEvent(EventType.ON_CARD_PLAYED, player_id=player.player_id, card_id=inst.card_id),
        )

    def _apply_activate_scrap(
        self, state: GameState, player: PlayerState, action: Action, rng: DeterministicRNG
    ) -> None:
        if action.card_index is None or not (0 <= action.card_index < len(player.in_play)):
            raise ValueError(f"Invalid in_play index for scrap: {action}")
        inst = player.in_play.pop(action.card_index)
        cdef = self.cards_by_id[inst.card_id]
        if not cdef.scrap_effects:
            raise ValueError(f"Card {cdef.id} has no scrap_effects")
        state.trash.append(inst)
        state.telemetry.inc(state.telemetry.card_scrapped, inst.card_id)
        state.log(f"Scraps {cdef.name} for scrap ability")
        ctx = self._make_effect_ctx(state, player, rng, action.target_player)
        resolve_effects(ctx, cdef.scrap_effects)
        self.hooks.emit(
            state,
            GameEvent(EventType.ON_CARD_SCRAPPED, player_id=player.player_id, card_id=inst.card_id),
        )

    def _apply_buy(
        self, state: GameState, player: PlayerState, action: Action, rng: DeterministicRNG
    ) -> None:
        if action.action_type == ActionType.BUY_FOR_ALLY:
            if (
                action.target_player is None
                or not (0 <= action.target_player < len(state.players))
                or action.target_player == player.player_id
            ):
                raise ValueError(f"Invalid ally target for BUY_FOR_ALLY: {action}")
            max_gifts = int(self.ruleset.coop_params.get("max_gifts_per_turn", 1))
            if player.gifts_this_turn >= max_gifts:
                raise ValueError("Gift limit reached for this turn")
            surcharge = int(self.ruleset.coop_params.get("gift_cost_surcharge", 0))
            if action.card_id is None or action.card_id not in self.cards_by_id:
                raise ValueError(f"Unknown card_id in BUY_FOR_ALLY: {action}")
            total_cost = self.cards_by_id[action.card_id].cost + surcharge
            if player.trade < total_cost:
                raise ValueError("Insufficient trade for gift purchase")
            player.trade -= surcharge
            market_action = Action(
                action_type=ActionType.BUY_MARKET,
                card_index=action.card_index,
                card_id=action.card_id,
            )
            bought = self.modules.market.buy_card(
                state, player, market_action, self.cards_by_id, rng
            )
            recipient = state.players[action.target_player]
            recipient.discard_pile.append(bought)
            player.gifts_this_turn += 1
            state.telemetry.gifts_given += 1
            state.telemetry.assists_given += 1
            state.telemetry.inc(state.telemetry.card_acquired, bought.card_id)
            state.telemetry.card_acquired_rounds.setdefault(bought.card_id, []).append(
                state.round_num
            )
            state.log(
                f"Gifts {self.cards_by_id[bought.card_id].name} to P{recipient.player_id} "
                f"(remaining Trade={player.trade})"
            )
            self.hooks.emit(
                state,
                GameEvent(
                    EventType.ON_CARD_ACQUIRED,
                    player_id=recipient.player_id,
                    card_id=bought.card_id,
                    metadata={"gifted_by": player.player_id},
                ),
            )
            return

        bought = self.modules.market.buy_card(state, player, action, self.cards_by_id, rng)
        player.discard_pile.append(bought)
        state.telemetry.inc(state.telemetry.card_acquired, bought.card_id)
        state.telemetry.card_acquired_rounds.setdefault(bought.card_id, []).append(state.round_num)
        state.log(f"Buys {self.cards_by_id[bought.card_id].name} (remaining Trade={player.trade})")
        self.hooks.emit(
            state,
            GameEvent(
                EventType.ON_CARD_ACQUIRED, player_id=player.player_id, card_id=bought.card_id
            ),
        )

    def _apply_end_turn(self, state: GameState, player: PlayerState, rng: DeterministicRNG) -> None:
        # Move played and remaining hand cards to discard
        for c in player.in_play:
            c.ally_triggered = False
            player.discard_pile.append(c)
        player.in_play.clear()

        for c in player.hand:
            c.ally_triggered = False
            player.discard_pile.append(c)
        player.hand.clear()

        player.trade = 0
        player.energy = 0

        # Draw new hand for next turn
        self.modules.cycling.draw_cards(state, player, self.ruleset.hand_size, rng)
        state.log("Ends turn")

        self._advance_to_next_player_or_terminal(state, rng)

    def _check_ally_synergies(
        self,
        state: GameState,
        player: PlayerState,
        rng: DeterministicRNG,
        target_player_idx: int | None,
    ) -> None:
        """Trigger Faction Synergy (ally_effects) when >= 2 cards of the same faction are in play."""
        counts = self.modules.coop.faction_counts_in_play(
            state, player, self.cards_by_id, self.ruleset.coop_params
        )
        ctx = self._make_effect_ctx(state, player, rng, target_player_idx)

        for inst in list(player.in_play):
            if inst.ally_triggered:
                continue
            cdef = self.cards_by_id[inst.card_id]
            if (
                cdef.faction != Faction.NEUTRAL
                and cdef.ally_effects
                and counts.get(cdef.faction, 0) >= 2
            ):
                inst.ally_triggered = True
                state.telemetry.inc(state.telemetry.ally_triggers_fired, inst.card_id)
                state.log(f"Ally synergy triggered: {cdef.name} ({cdef.faction.value})")
                resolve_effects(ctx, cdef.ally_effects)

        for base in list(player.bases):
            if base.ally_triggered:
                continue
            cdef = self.cards_by_id[base.card_id]
            if (
                cdef.faction != Faction.NEUTRAL
                and cdef.ally_effects
                and counts.get(cdef.faction, 0) >= 2
            ):
                base.ally_triggered = True
                state.telemetry.inc(state.telemetry.ally_triggers_fired, base.card_id)
                state.log(f"Base Ally synergy triggered: {cdef.name} ({cdef.faction.value})")
                resolve_effects(ctx, cdef.ally_effects)

    def _start_player_turn(self, state: GameState, rng: DeterministicRNG) -> None:
        player = state.active_player()
        player.trade = player.pending_bonus_trade
        player.pending_bonus_trade = 0
        player.actions_taken_this_turn = 0
        player.gifts_this_turn = 0
        state.turn_offered_recorded.clear()

        self.modules.economy.on_turn_start(state, player, self.ruleset.economy_params)
        self.modules.identity.on_turn_start(
            state,
            player,
            self.roles_by_id,
            lambda st, pl, effs, tgt: self._resolve_role_effects(st, pl, effs, tgt, rng),
        )
        self.hooks.emit(state, GameEvent(EventType.ON_TURN_START, player_id=player.player_id))

        # Apply ally-granted bonus combat
        if player.pending_bonus_combat > 0:
            bonus = player.pending_bonus_combat
            player.pending_bonus_combat = 0
            self._apply_combat(state, bonus, rng)

        # Activate persistent bases at start of turn (including phase-specific bonuses)
        ctx = self._make_effect_ctx(state, player, rng)
        for base in player.bases:
            base.ally_triggered = False
            cdef = self.cards_by_id[base.card_id]
            state.log(f"Base activates: {cdef.name}")
            resolve_effects(ctx, cdef.primary_effects)
            if state.phase_id and state.phase_id in cdef.phase_effects:
                resolve_effects(ctx, cdef.phase_effects[state.phase_id])
        self._check_ally_synergies(state, player, rng, None)

        self._check_terminal(state)
        if state.status == "ongoing":
            self._record_market_offers(state)

    def _record_market_offers(self, state: GameState) -> None:
        if not self.modules.phase.allows_market_buy(state, self.bundle.phase_set):
            return
        player = state.active_player()
        affordable = self.modules.market.affordable_card_ids(state, player, self.cards_by_id)
        for cid in affordable:
            if cid not in state.turn_offered_recorded:
                state.turn_offered_recorded.add(cid)
                state.telemetry.inc(state.telemetry.card_offered, cid)

    def _advance_to_next_player_or_terminal(self, state: GameState, rng: DeterministicRNG) -> None:
        while state.status == "ongoing":
            if not state.turn_queue:
                self.hooks.emit(state, GameEvent(EventType.ON_ROUND_END))
                self.modules.phase.on_round_end(
                    state,
                    self.bundle.phase_set,
                    self.ruleset,
                    rng,
                    self._reset_adversary_intents_for_phase,
                )
                self._check_terminal(state)
                if state.status != "ongoing":
                    return
                state.round_num += 1
                if state.round_num > self.ruleset.max_rounds:
                    state.status = "defeat"
                    state.end_reason = "max_rounds_exceeded"
                    state.log("Defeat: max rounds exceeded")
                    return
                state.turn_queue = self.modules.turn_order.build_round_queue(
                    self.ruleset.num_players, rng
                )

            actor = state.turn_queue.pop(0)
            state.active_actor = actor
            if actor == "ADV":
                self._resolve_adversary_turn(state, rng)
                self._check_terminal(state)
            else:
                self._start_player_turn(state, rng)
                if state.status == "ongoing":
                    return

    def _resolve_adversary_turn(self, state: GameState, rng: DeterministicRNG) -> None:
        intent = self.intents_by_id[state.adversary.next_intent_id]
        escalation = (
            (state.round_num - 1) // self.adversary_def.escalation_interval
        ) * self.adversary_def.escalation_damage + (state.adversary.threat // 3)
        state.log(f"Adversary executes {intent.name} (escalation +{escalation})")

        for eff in intent.effects:
            if eff.kind == IntentEffectKind.ATTACK_TEAM:
                self._apply_adversary_damage(
                    state, eff.amount + escalation, hit_non_outpost_bases=False
                )
            elif eff.kind == IntentEffectKind.DESTROY_BASE:
                self._apply_adversary_damage(
                    state, eff.amount + escalation, hit_non_outpost_bases=True
                )
            elif eff.kind == IntentEffectKind.ADD_CLUTTER:
                cid = self.adversary_def.clutter_card_id
                if cid is not None:
                    for p in state.players:
                        for _ in range(eff.amount):
                            p.discard_pile.append(state.allocate_card(cid))
                    state.log(f"Added {eff.amount} {cid} to each player's discard")
            elif eff.kind == IntentEffectKind.RAISE_THREAT:
                state.adversary.threat += eff.amount
                state.log(f"Threat rises to {state.adversary.threat}/{self.ruleset.max_threat}")
            elif eff.kind == IntentEffectKind.HEAL_SELF:
                state.adversary.hp = min(state.adversary.max_hp, state.adversary.hp + eff.amount)
                state.log(f"Adversary heals to {state.adversary.hp}/{state.adversary.max_hp}")
            elif eff.kind == IntentEffectKind.WIPE_MARKET:
                self.modules.market.wipe_market(state, eff.amount, rng)
                state.log(f"Adversary wipes {eff.amount} market card(s)")

        # Shield expires after absorbing the adversary's phase
        state.team_shield = 0

        # Telegraph next intent
        state.adversary.intent_discard.append(state.adversary.next_intent_id)
        if not state.adversary.intent_deck:
            state.adversary.intent_deck = state.adversary.intent_discard
            state.adversary.intent_discard = []
            rng.shuffle(state.adversary.intent_deck)
        state.adversary.next_intent_id = state.adversary.intent_deck.pop()

    def _apply_adversary_damage(
        self, state: GameState, incoming: int, hit_non_outpost_bases: bool
    ) -> None:
        remaining = incoming

        # 1. Outposts always intercept damage first
        for player in state.players:
            surviving: list[BaseInstance] = []
            for base in player.bases:
                cdef = self.cards_by_id[base.card_id]
                if remaining > 0 and cdef.card_type == CardType.OUTPOST:
                    absorbed = min(base.current_defense, remaining)
                    base.current_defense -= absorbed
                    remaining -= absorbed
                    state.telemetry.damage_blocked_total += absorbed
                    if base.current_defense <= 0:
                        player.discard_pile.append(CardInstance(uid=base.uid, card_id=base.card_id))
                        state.log(f"P{player.player_id} Outpost {cdef.name} destroyed")
                        continue
                surviving.append(base)
            player.bases = surviving

        # 2. Siege attacks also target regular Bases before Team HP
        if hit_non_outpost_bases and remaining > 0:
            for player in state.players:
                surviving = []
                for base in player.bases:
                    cdef = self.cards_by_id[base.card_id]
                    if remaining > 0 and cdef.card_type == CardType.BASE:
                        absorbed = min(base.current_defense, remaining)
                        base.current_defense -= absorbed
                        remaining -= absorbed
                        state.telemetry.damage_blocked_total += absorbed
                        if base.current_defense <= 0:
                            player.discard_pile.append(
                                CardInstance(uid=base.uid, card_id=base.card_id)
                            )
                            state.log(f"P{player.player_id} Base {cdef.name} destroyed")
                            continue
                    surviving.append(base)
                player.bases = surviving

        # 3. Team shield absorbs next
        if remaining > 0 and state.team_shield > 0:
            blocked = min(state.team_shield, remaining)
            state.team_shield -= blocked
            remaining -= blocked
            state.telemetry.damage_blocked_total += blocked

        # 4. Remainder hits Team HP
        if remaining > 0:
            state.team_hp = max(0, state.team_hp - remaining)
            state.log(
                f"Team takes {remaining} damage (Team HP: {state.team_hp}/{state.max_team_hp})"
            )
        else:
            state.log(f"Team fully blocks {incoming} incoming damage")

    def _check_terminal(self, state: GameState) -> None:
        if state.status != "ongoing":
            return
        if state.phase_completed_all:
            state.status = "victory"
            state.end_reason = "all_phases_completed"
            state.log("Victory: All phases completed!")
        elif not state.phase_id and state.adversary.hp <= 0:
            state.adversary.hp = 0
            state.status = "victory"
            state.end_reason = "adversary_defeated"
            state.log("Victory: Adversary defeated!")
        elif state.team_hp <= 0:
            state.team_hp = 0
            state.status = "defeat"
            state.end_reason = "team_hp_depleted"
            state.log("Defeat: Team HP depleted")
        elif state.adversary.threat >= self.ruleset.max_threat:
            state.status = "defeat"
            state.end_reason = "threat_maxed"
            state.log("Defeat: Threat reached maximum")
