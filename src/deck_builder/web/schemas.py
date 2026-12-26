"""Pydantic API schemas for the playable web tabletop UI."""

from __future__ import annotations

from pydantic import BaseModel, Field


class CatalogRulesetInfo(BaseModel):
    id: str
    name: str
    description: str
    economy_module: str
    market_module: str
    cycling_module: str
    turn_order_module: str
    coop_module: str
    identity_module: str
    phase_module: str = "single_stage"
    theme_id: str = "abstract"
    default_players: int
    adversary_ids: list[str] = Field(default_factory=list)
    default_adversary_id: str | None = None


class CatalogRoleInfo(BaseModel):
    id: str
    name: str
    description: str
    preferred_faction: str
    passive_summary: str


class CatalogIntentInfo(BaseModel):
    id: str
    name: str
    summary: str
    phases: list[str] = Field(default_factory=list)


class CatalogAdversaryInfo(BaseModel):
    id: str
    name: str
    base_hp: int
    hp_per_player: int
    escalation_interval: int
    escalation_damage: int
    intents: list[CatalogIntentInfo]


class CardMetadataView(BaseModel):
    id: str
    name: str
    faction: str
    card_type: str
    cost: int
    play_cost: int
    defense: int
    tags: list[str]
    primary_text: str
    phase_texts: dict[str, str] = Field(default_factory=dict)
    ally_text: str
    scrap_text: str
    summary_text: str


class CatalogResponse(BaseModel):
    rulesets: list[CatalogRulesetInfo]
    adversaries: list[CatalogAdversaryInfo]
    roles: list[CatalogRoleInfo]
    policies: list[str]
    cards: dict[str, CardMetadataView]


class CreateMatchRequest(BaseModel):
    ruleset: str = "baseline_coop"
    adversary: str | None = None
    players: int = Field(default=2, ge=1, le=4)
    humans: int = Field(default=1, ge=1, le=4)
    ai_policy: str = "support"
    seed: int | None = None


class ActionRequest(BaseModel):
    action_index: int | None = None
    play_all: bool = False


class LegalActionView(BaseModel):
    index: int
    action_type: str
    card_index: int | None = None
    card_id: str | None = None
    target_player: int | None = None
    amount: int = 0
    label: str


class CardInstanceView(BaseModel):
    uid: int
    card_id: str
    ally_triggered: bool = False


class BaseInstanceView(BaseModel):
    uid: int
    card_id: str
    current_defense: int
    max_defense: int
    ally_triggered: bool = False


class PlayerView(BaseModel):
    player_id: int
    is_human: bool
    agent_label: str
    role_id: str | None = None
    role_name: str | None = None
    role_faction: str | None = None
    role_passive: str | None = None
    role_passive_used: bool = False
    gifts_this_turn: int = 0
    trade: int
    energy: int
    pending_bonus_trade: int
    pending_bonus_combat: int
    draw_count: int
    discard_count: int
    hand_count: int
    hand: list[CardInstanceView]
    in_play: list[CardInstanceView]
    bases: list[BaseInstanceView]


class MarketPileView(BaseModel):
    card_id: str
    count: int


class MarketView(BaseModel):
    mode: str
    trade_deck_count: int
    trade_row: list[CardInstanceView]
    fixed_piles: list[MarketPileView]
    always_available_id: str | None = None


class AdversaryView(BaseModel):
    id: str
    name: str
    hp: int
    max_hp: int
    threat: int
    max_threat: int
    escalation_bonus: int
    next_intent_id: str
    next_intent_name: str
    next_intent_summary: str


class PhaseStepView(BaseModel):
    id: str
    name: str
    description: str
    transition_kind: str
    duration_rounds: int | None = None
    target_progress: int = 0
    allow_market_buy: bool = True
    status: str  # "completed" | "active" | "upcoming"


class MatchSummaryStats(BaseModel):
    damage_dealt_total: int
    damage_blocked_total: int
    healing_done_total: int
    assists_given: int
    gifts_given: int
    role_passives_triggered: int
    cards_acquired_total: int
    ally_triggers_total: int
    state_hash: str


class MatchView(BaseModel):
    match_id: str
    seed: int
    ruleset_id: str
    ruleset_name: str
    theme_id: str = "abstract"
    economy_module: str
    market_module: str
    cycling_module: str
    turn_order_module: str
    coop_module: str
    identity_module: str
    phase_module: str = "single_stage"
    cross_player_faction_synergy: bool
    round_num: int
    max_rounds: int
    phase_index: int = 0
    phase_id: str = ""
    phase_name: str = ""
    phase_description: str = ""
    phase_round: int = 1
    phase_duration_rounds: int | None = None
    phase_progress: int = 0
    phase_target: int = 0
    allows_market_buy: bool = True
    phases: list[PhaseStepView] = Field(default_factory=list)
    active_actor: str
    active_player_id: int | None
    is_human_turn: bool
    turn_queue: list[str]
    team_hp: int
    max_team_hp: int
    team_shield: int
    shared_trade_pool: int
    max_shared_trade: int
    adversary: AdversaryView
    market: MarketView
    players: list[PlayerView]
    legal_actions: list[LegalActionView]
    can_play_all: bool
    can_undo: bool
    status: str
    end_reason: str
    event_log: list[str]
    new_events: list[str]
    stats: MatchSummaryStats
    cli_replay_cmd: str
