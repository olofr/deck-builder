"""In-memory match session manager with deterministic Undo, Restart, and AI stepping."""

from __future__ import annotations

import secrets
import uuid
from dataclasses import dataclass, field

from deck_builder.agents import Agent, build_agent_team
from deck_builder.content.loader import (
    DEFAULT_CONTENT_DIR,
    ContentBundle,
    load_adversary_set,
    load_bundle,
    load_card_set,
    load_role_set,
    load_ruleset,
)
from deck_builder.engine import DeterministicRNG, GameEngine, GameState
from deck_builder.schemas import Action, ActionType, CardDef
from deck_builder.schemas.cards import _fmt_effect
from deck_builder.web.schemas import (
    AdversaryView,
    BaseInstanceView,
    CardInstanceView,
    CardMetadataView,
    CatalogAdversaryInfo,
    CatalogIntentInfo,
    CatalogResponse,
    CatalogRoleInfo,
    CatalogRulesetInfo,
    CreateMatchRequest,
    LegalActionView,
    MarketPileView,
    MarketView,
    MatchSummaryStats,
    MatchView,
    PhaseStepView,
    PlayerView,
)


def build_catalog() -> CatalogResponse:
    """Return available rulesets, adversaries, roles, policies, and card metadata."""
    rulesets_dir = DEFAULT_CONTENT_DIR / "rulesets"

    cards_by_id: dict[str, CardMetadataView] = {}
    adversaries_by_id: dict[str, CatalogAdversaryInfo] = {}
    roles_by_id: dict[str, CatalogRoleInfo] = {}
    adv_ids_by_file: dict[str, list[str]] = {}

    def _register_cards(filename: str) -> None:
        cset = load_card_set(DEFAULT_CONTENT_DIR / "cards" / filename)
        for c in cset.cards:
            cards_by_id.setdefault(c.id, _card_to_metadata(c))

    def _register_adversaries(filename: str) -> list[str]:
        if filename in adv_ids_by_file:
            return adv_ids_by_file[filename]
        aset = load_adversary_set(DEFAULT_CONTENT_DIR / "adversaries" / filename)
        ids: list[str] = []
        for a in aset.adversaries:
            ids.append(a.id)
            adversaries_by_id.setdefault(
                a.id,
                CatalogAdversaryInfo(
                    id=a.id,
                    name=a.name,
                    base_hp=a.base_hp,
                    hp_per_player=a.hp_per_player,
                    escalation_interval=a.escalation_interval,
                    escalation_damage=a.escalation_damage,
                    intents=[
                        CatalogIntentInfo(
                            id=i.id,
                            name=i.name,
                            summary=i.summary_text(),
                            phases=list(i.phases),
                        )
                        for i in a.intents
                    ],
                ),
            )
        adv_ids_by_file[filename] = ids
        return ids

    def _register_roles(filename: str) -> None:
        rset = load_role_set(DEFAULT_CONTENT_DIR / "roles" / filename)
        for r in rset.roles:
            roles_by_id.setdefault(
                r.id,
                CatalogRoleInfo(
                    id=r.id,
                    name=r.name,
                    description=r.description,
                    preferred_faction=r.preferred_faction.value,
                    passive_summary=r.passive_summary(),
                ),
            )

    rulesets: list[CatalogRulesetInfo] = []
    for rpath in sorted(rulesets_dir.glob("*.yaml")):
        cfg = load_ruleset(rpath)
        _register_cards(cfg.cards_file or "core_set.yaml")
        adv_ids = _register_adversaries(cfg.adversaries_file or "core_bosses.yaml")
        _register_roles(cfg.roles_file or "core_roles.yaml")
        default_adv = cfg.default_adversary_id or (adv_ids[0] if adv_ids else None)
        rulesets.append(
            CatalogRulesetInfo(
                id=rpath.stem,
                name=cfg.name,
                description=cfg.description,
                economy_module=cfg.economy_module,
                market_module=cfg.market_module,
                cycling_module=cfg.cycling_module,
                turn_order_module=cfg.turn_order_module,
                coop_module=cfg.coop_module,
                identity_module=cfg.identity_module,
                phase_module=cfg.phase_module,
                theme_id=cfg.theme_id,
                default_players=cfg.num_players,
                adversary_ids=list(adv_ids),
                default_adversary_id=default_adv,
            )
        )

    return CatalogResponse(
        rulesets=rulesets,
        adversaries=list(adversaries_by_id.values()),
        roles=list(roles_by_id.values()),
        policies=["support", "striker", "balanced", "coop", "random"],
        cards=cards_by_id,
    )


def _card_to_metadata(c: CardDef) -> CardMetadataView:
    return CardMetadataView(
        id=c.id,
        name=c.name,
        faction=c.faction.value,
        card_type=c.card_type.value,
        cost=c.cost,
        play_cost=c.play_cost,
        defense=c.defense,
        tags=list(c.tags),
        primary_text=", ".join(_fmt_effect(e) for e in c.primary_effects),
        phase_texts={
            pid: ", ".join(_fmt_effect(e) for e in effs)
            for pid, effs in c.phase_effects.items()
            if effs
        },
        ally_text=", ".join(_fmt_effect(e) for e in c.ally_effects),
        scrap_text=", ".join(_fmt_effect(e) for e in c.scrap_effects),
        summary_text=c.summary_text(),
    )


@dataclass
class MatchSession:
    match_id: str
    ruleset_id: str
    adversary_id: str
    num_players: int
    humans: int
    ai_policy: str
    seed: int
    bundle: ContentBundle
    engine: GameEngine
    ai_agents: list[Agent]
    state: GameState
    rng: DeterministicRNG
    # Each entry is one human click/decision group (1 action or a play_all batch)
    human_history: list[list[Action]] = field(default_factory=list)
    last_log_cursor: int = 0

    def is_player_human(self, player_id: int) -> bool:
        return player_id < self.humans

    def is_human_turn(self) -> bool:
        if self.state.status != "ongoing":
            return False
        idx = self.state.active_player_index()
        return idx is not None and self.is_player_human(idx)

    def to_view(self, new_events: list[str] | None = None) -> MatchView:
        state = self.state
        engine = self.engine
        ruleset = self.bundle.ruleset
        adv_def = self.bundle.adversary
        adv_state = state.adversary
        intent = engine.intents_by_id[adv_state.next_intent_id]
        escalation = (
            (state.round_num - 1) // adv_def.escalation_interval
        ) * adv_def.escalation_damage + (adv_state.threat // 3)

        active_pid = state.active_player_index()
        human_turn = self.is_human_turn()

        raw_legal = engine.get_legal_actions(state) if human_turn else []
        legal_views = [
            LegalActionView(
                index=idx,
                action_type=act.action_type.value,
                card_index=act.card_index,
                card_id=act.card_id,
                target_player=act.target_player,
                amount=act.amount,
                label=act.label(),
            )
            for idx, act in enumerate(raw_legal)
        ]

        can_play_all = False
        if human_turn and ruleset.economy_module == "play_whole_hand":
            can_play_all = self._next_unambiguous_play_action(raw_legal) is not None

        players_view: list[PlayerView] = []
        for p in state.players:
            is_h = self.is_player_human(p.player_id)
            show_hand = is_h and (active_pid == p.player_id or self.humans == 1)
            role_def = engine.roles_by_id.get(p.role_id) if p.role_id else None
            players_view.append(
                PlayerView(
                    player_id=p.player_id,
                    is_human=is_h,
                    agent_label=f"Human P{p.player_id + 1}"
                    if is_h
                    else f"AI ({self.ai_agents[p.player_id].name})",
                    role_id=p.role_id,
                    role_name=role_def.name if role_def else None,
                    role_faction=role_def.preferred_faction.value if role_def else None,
                    role_passive=role_def.passive_summary() if role_def else None,
                    role_passive_used=p.role_passive_used_this_turn,
                    gifts_this_turn=p.gifts_this_turn,
                    trade=p.trade,
                    energy=p.energy,
                    pending_bonus_trade=p.pending_bonus_trade,
                    pending_bonus_combat=p.pending_bonus_combat,
                    draw_count=len(p.draw_pile),
                    discard_count=len(p.discard_pile),
                    hand_count=len(p.hand),
                    hand=[
                        CardInstanceView(
                            uid=c.uid, card_id=c.card_id, ally_triggered=c.ally_triggered
                        )
                        for c in (p.hand if show_hand else [])
                    ],
                    in_play=[
                        CardInstanceView(
                            uid=c.uid, card_id=c.card_id, ally_triggered=c.ally_triggered
                        )
                        for c in p.in_play
                    ],
                    bases=[
                        BaseInstanceView(
                            uid=b.uid,
                            card_id=b.card_id,
                            current_defense=b.current_defense,
                            max_defense=engine.cards_by_id[b.card_id].defense,
                            ally_triggered=b.ally_triggered,
                        )
                        for b in p.bases
                    ],
                )
            )

        market_view = MarketView(
            mode=ruleset.market_module,
            trade_deck_count=len(state.market.trade_deck),
            trade_row=[
                CardInstanceView(uid=c.uid, card_id=c.card_id) for c in state.market.trade_row
            ],
            fixed_piles=[
                MarketPileView(card_id=cid, count=len(pile))
                for cid, pile in state.market.fixed_piles.items()
            ],
            always_available_id=state.market.always_available_id,
        )

        t = state.telemetry
        stats = MatchSummaryStats(
            damage_dealt_total=t.damage_dealt_total,
            damage_blocked_total=t.damage_blocked_total,
            healing_done_total=t.healing_done_total,
            assists_given=t.assists_given,
            gifts_given=t.gifts_given,
            role_passives_triggered=t.role_passives_triggered,
            cards_acquired_total=sum(t.card_acquired.values()),
            ally_triggers_total=sum(t.ally_triggers_fired.values()),
            state_hash=state.state_hash(),
        )

        replay_cmd = (
            f"decksim replay --seed {self.seed} --ruleset {self.ruleset_id} "
            f"--adversary {self.adversary_id} --players {self.num_players}"
        )

        phase_steps: list[PhaseStepView] = []
        phase_name = ""
        phase_description = ""
        phase_duration: int | None = None
        if self.bundle.phase_set is not None and ruleset.phase_module == "multi_phase":
            for idx, pdef in enumerate(self.bundle.phase_set.phases):
                if state.phase_completed_all or idx < state.phase_index:
                    pstatus = "completed"
                elif idx == state.phase_index:
                    pstatus = "active"
                else:
                    pstatus = "upcoming"
                target_prog = (
                    pdef.target_progress(ruleset.num_players)
                    if pdef.transition_kind.value == "progress_target"
                    else 0
                )
                phase_steps.append(
                    PhaseStepView(
                        id=pdef.id,
                        name=pdef.name,
                        description=pdef.description,
                        transition_kind=pdef.transition_kind.value,
                        duration_rounds=pdef.duration_rounds,
                        target_progress=target_prog,
                        allow_market_buy=pdef.allow_market_buy,
                        status=pstatus,
                    )
                )
            cur_phase = self.bundle.phase_set.phases[state.phase_index]
            phase_name = cur_phase.name
            phase_description = cur_phase.description
            phase_duration = cur_phase.duration_rounds

        return MatchView(
            match_id=self.match_id,
            seed=self.seed,
            ruleset_id=self.ruleset_id,
            ruleset_name=ruleset.name,
            theme_id=ruleset.theme_id,
            economy_module=ruleset.economy_module,
            market_module=ruleset.market_module,
            cycling_module=ruleset.cycling_module,
            turn_order_module=ruleset.turn_order_module,
            coop_module=ruleset.coop_module,
            identity_module=ruleset.identity_module,
            phase_module=ruleset.phase_module,
            cross_player_faction_synergy=bool(
                ruleset.coop_params.get("cross_player_faction_synergy", True)
            ),
            round_num=state.round_num,
            max_rounds=ruleset.max_rounds,
            phase_index=state.phase_index,
            phase_id=state.phase_id,
            phase_name=phase_name,
            phase_description=phase_description,
            phase_round=state.phase_round,
            phase_duration_rounds=phase_duration,
            phase_progress=state.phase_progress,
            phase_target=state.phase_target,
            allows_market_buy=engine.modules.phase.allows_market_buy(state, self.bundle.phase_set),
            phases=phase_steps,
            active_actor=state.active_actor,
            active_player_id=active_pid,
            is_human_turn=human_turn,
            turn_queue=list(state.turn_queue),
            team_hp=state.team_hp,
            max_team_hp=state.max_team_hp,
            team_shield=state.team_shield,
            shared_trade_pool=state.shared_trade_pool,
            max_shared_trade=int(ruleset.coop_params.get("max_shared_trade", 8)),
            adversary=AdversaryView(
                id=adv_def.id,
                name=adv_def.name,
                hp=adv_state.hp,
                max_hp=adv_state.max_hp,
                threat=adv_state.threat,
                max_threat=ruleset.max_threat,
                escalation_bonus=escalation,
                next_intent_id=intent.id,
                next_intent_name=intent.name,
                next_intent_summary=intent.summary_text(),
            ),
            market=market_view,
            players=players_view,
            legal_actions=legal_views,
            can_play_all=can_play_all,
            can_undo=len(self.human_history) > 0,
            status=state.status,
            end_reason=state.end_reason,
            event_log=list(state.event_log),
            new_events=new_events if new_events is not None else list(state.event_log),
            stats=stats,
            cli_replay_cmd=replay_cmd,
        )

    @staticmethod
    def _next_unambiguous_play_action(legal: list[Action]) -> Action | None:
        """Find the first PLAY_CARD action whose hand index has only one valid target."""
        by_hand_idx: dict[int, list[Action]] = {}
        for act in legal:
            if act.action_type == ActionType.PLAY_CARD and act.card_index is not None:
                by_hand_idx.setdefault(act.card_index, []).append(act)
        for idx in sorted(by_hand_idx):
            if len(by_hand_idx[idx]) == 1:
                return by_hand_idx[idx][0]
        return None


class SessionManager:
    """Manages active interactive web match sessions."""

    def __init__(self) -> None:
        self._sessions: dict[str, MatchSession] = {}

    def create_match(self, req: CreateMatchRequest) -> MatchView:
        seed = req.seed if req.seed is not None else secrets.randbelow(100_000)
        humans = max(1, min(req.humans, req.players))
        bundle = load_bundle(
            adversary_id=req.adversary,
            ruleset=req.ruleset,
            num_players=req.players,
        )
        engine = GameEngine(bundle)
        ai_agents = build_agent_team(req.ai_policy, bundle.ruleset.num_players)
        state, rng = engine.init_game(seed=seed, record_log=True)

        session = MatchSession(
            match_id=uuid.uuid4().hex[:12],
            ruleset_id=req.ruleset,
            adversary_id=bundle.adversary.id,
            num_players=bundle.ruleset.num_players,
            humans=humans,
            ai_policy=req.ai_policy,
            seed=seed,
            bundle=bundle,
            engine=engine,
            ai_agents=ai_agents,
            state=state,
            rng=rng,
            last_log_cursor=len(state.event_log),
        )
        self._sessions[session.match_id] = session
        return session.to_view(new_events=list(state.event_log))

    def get_match(self, match_id: str) -> MatchView:
        session = self._require(match_id)
        return session.to_view(new_events=[])

    def apply_human_action(
        self, match_id: str, action_index: int | None = None, play_all: bool = False
    ) -> MatchView:
        session = self._require(match_id)
        if session.state.status != "ongoing":
            raise ValueError("Match has already ended")
        if not session.is_human_turn():
            raise ValueError("It is currently an AI teammate's turn")

        start_log = len(session.state.event_log)
        applied: list[Action] = []

        if play_all:
            if session.bundle.ruleset.economy_module != "play_whole_hand":
                raise ValueError("play_all is only available under play_whole_hand economy")
            while session.state.status == "ongoing" and session.is_human_turn():
                legal = session.engine.get_legal_actions(session.state)
                next_act = session._next_unambiguous_play_action(legal)
                if next_act is None:
                    break
                session.engine.apply_action(session.state, next_act, session.rng)
                applied.append(next_act)
            if not applied:
                raise ValueError("No unambiguous hand cards available to play")
        else:
            legal = session.engine.get_legal_actions(session.state)
            if action_index is None or not (0 <= action_index < len(legal)):
                raise ValueError(f"Invalid action_index: {action_index}")
            act = legal[action_index]
            session.engine.apply_action(session.state, act, session.rng)
            applied.append(act)

        session.human_history.append(applied)
        new_events = session.state.event_log[start_log:]
        session.last_log_cursor = len(session.state.event_log)
        return session.to_view(new_events=new_events)

    def step_ai_turn(self, match_id: str) -> MatchView:
        """Resolve one complete AI teammate turn (stopping on next actor or terminal state)."""
        session = self._require(match_id)
        if session.state.status != "ongoing" or session.is_human_turn():
            return session.to_view(new_events=[])

        start_log = len(session.state.event_log)
        ai_pid = session.state.active_player_index()
        assert ai_pid is not None
        agent = session.ai_agents[ai_pid]

        while session.state.status == "ongoing" and session.state.active_player_index() == ai_pid:
            legal = session.engine.get_legal_actions(session.state)
            chosen = agent.choose_action(
                session.state, legal, session.engine.cards_by_id, session.rng
            )
            session.engine.apply_action(session.state, chosen, session.rng)
            if chosen.action_type == ActionType.END_TURN:
                break

        new_events = session.state.event_log[start_log:]
        session.last_log_cursor = len(session.state.event_log)
        return session.to_view(new_events=new_events)

    def undo(self, match_id: str) -> MatchView:
        """Deterministically replay from seed up to the prior human decision."""
        session = self._require(match_id)
        if not session.human_history:
            return session.to_view(new_events=[])

        target_groups = session.human_history[:-1]
        self._replay_groups(session, target_groups, advance_to_human=True)
        return session.to_view(new_events=["Undid last action."])

    def restart(self, match_id: str) -> MatchView:
        """Reset match to round 1 with the exact same seed."""
        session = self._require(match_id)
        self._replay_groups(session, [], advance_to_human=False)
        return session.to_view(new_events=list(session.state.event_log))

    def _replay_groups(
        self,
        session: MatchSession,
        groups: list[list[Action]],
        *,
        advance_to_human: bool = False,
    ) -> None:
        state, rng = session.engine.init_game(seed=session.seed, record_log=True)
        session.state = state
        session.rng = rng
        session.human_history = []

        def _advance_ai_turns() -> None:
            while state.status == "ongoing" and not session.is_human_turn():
                ai_pid = state.active_player_index()
                assert ai_pid is not None
                legal = session.engine.get_legal_actions(state)
                chosen = session.ai_agents[ai_pid].choose_action(
                    state, legal, session.engine.cards_by_id, rng
                )
                session.engine.apply_action(state, chosen, rng)

        for group in groups:
            # Advance any AI turns that occurred prior to this human decision
            _advance_ai_turns()
            for act in group:
                session.engine.apply_action(state, act, rng)
            session.human_history.append(list(group))

        if advance_to_human:
            _advance_ai_turns()

        session.last_log_cursor = len(state.event_log)

    def _require(self, match_id: str) -> MatchSession:
        session = self._sessions.get(match_id)
        if session is None:
            raise KeyError(f"Match '{match_id}' not found")
        return session
