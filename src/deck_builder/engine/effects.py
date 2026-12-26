"""Composable atomic effect resolver registry."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from deck_builder.engine.hooks import EventType, GameEvent, HookBus
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import CardInstance, GameState, PlayerState
from deck_builder.schemas.cards import CardDef, CardType, EffectDef, EffectKind


@dataclass(slots=True)
class EffectContext:
    state: GameState
    player: PlayerState
    cards_by_id: dict[str, CardDef]
    rng: DeterministicRNG
    hooks: HookBus
    draw_fn: Callable[[GameState, PlayerState, int, DeterministicRNG], list[CardInstance]]
    target_player_idx: int | None = None
    max_shared_trade: int = 8
    apply_combat_fn: Callable[[int], int] | None = None


EffectHandler = Callable[[EffectContext, EffectDef], None]


def _pick_ally(ctx: EffectContext) -> PlayerState | None:
    num = len(ctx.state.players)
    if num <= 1:
        return None
    if ctx.target_player_idx is not None and ctx.target_player_idx != ctx.player.player_id:
        return ctx.state.players[ctx.target_player_idx]
    return ctx.state.players[(ctx.player.player_id + 1) % num]


def _deal_combat_to_adversary(ctx: EffectContext, amount: int) -> None:
    if ctx.apply_combat_fn is not None:
        dealt = ctx.apply_combat_fn(amount)
    else:
        dealt = min(ctx.state.adversary.hp, amount)
        ctx.state.adversary.hp -= dealt
        ctx.state.telemetry.damage_dealt_total += dealt
        ctx.state.log(f"Deals {dealt} combat (Adversary HP: {ctx.state.adversary.hp})")
    ctx.hooks.emit(
        ctx.state,
        GameEvent(EventType.ON_DAMAGE_DEALT, player_id=ctx.player.player_id, amount=dealt),
    )


def _scrap_priority(card_def: CardDef) -> tuple[int, int]:
    """Lower tuple = higher priority to scrap (clutter first, then basic starters, then cheapest)."""
    if card_def.card_type == CardType.CLUTTER:
        return (0, 0)
    if "starter" in card_def.tags:
        return (1, 0 if "attack" in card_def.tags else 1)
    return (2, card_def.cost)


def _handle_gain_trade(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.player.trade += effect.amount


def _handle_gain_combat(ctx: EffectContext, effect: EffectDef) -> None:
    _deal_combat_to_adversary(ctx, effect.amount)


def _handle_gain_shield(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.state.team_shield += effect.amount


def _handle_heal_team(ctx: EffectContext, effect: EffectDef) -> None:
    before = ctx.state.team_hp
    ctx.state.team_hp = min(ctx.state.max_team_hp, ctx.state.team_hp + effect.amount)
    healed = ctx.state.team_hp - before
    ctx.state.telemetry.healing_done_total += healed


def _handle_draw(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.draw_fn(ctx.state, ctx.player, effect.amount, ctx.rng)


def _handle_ally_draw(ctx: EffectContext, effect: EffectDef) -> None:
    ally = _pick_ally(ctx)
    if ally is None:
        ctx.draw_fn(ctx.state, ctx.player, effect.amount, ctx.rng)
        return
    ctx.draw_fn(ctx.state, ally, effect.amount, ctx.rng)
    ctx.state.telemetry.assists_given += 1
    ctx.state.log(f"Assists P{ally.player_id} with Draw {effect.amount}")
    ctx.hooks.emit(
        ctx.state,
        GameEvent(
            EventType.ON_ALLY_ASSISTED,
            player_id=ctx.player.player_id,
            amount=effect.amount,
            metadata={"ally_id": ally.player_id, "kind": "draw"},
        ),
    )


def _handle_ally_trade(ctx: EffectContext, effect: EffectDef) -> None:
    ally = _pick_ally(ctx)
    if ally is None:
        ctx.player.trade += effect.amount
        return
    ally.pending_bonus_trade += effect.amount
    ctx.state.telemetry.assists_given += 1
    ctx.state.log(f"Assists P{ally.player_id} with +{effect.amount} next-turn Trade")
    ctx.hooks.emit(
        ctx.state,
        GameEvent(
            EventType.ON_ALLY_ASSISTED,
            player_id=ctx.player.player_id,
            amount=effect.amount,
            metadata={"ally_id": ally.player_id, "kind": "trade"},
        ),
    )


def _handle_ally_combat(ctx: EffectContext, effect: EffectDef) -> None:
    ally = _pick_ally(ctx)
    if ally is None:
        _deal_combat_to_adversary(ctx, effect.amount)
        return
    ally.pending_bonus_combat += effect.amount
    ctx.state.telemetry.assists_given += 1
    ctx.state.log(f"Assists P{ally.player_id} with +{effect.amount} next-turn Combat")
    ctx.hooks.emit(
        ctx.state,
        GameEvent(
            EventType.ON_ALLY_ASSISTED,
            player_id=ctx.player.player_id,
            amount=effect.amount,
            metadata={"ally_id": ally.player_id, "kind": "combat"},
        ),
    )


def _handle_scrap_hand_or_discard(ctx: EffectContext, effect: EffectDef) -> None:
    """Thin the weakest clutter or starter card from discard or hand."""
    for _ in range(effect.amount):
        best_zone: list[CardInstance] | None = None
        best_idx = -1
        best_prio = (99, 99)

        # Prefer scrapping clutter or starters only (never trash strong bought cards accidentally)
        for zone in (ctx.player.discard_pile, ctx.player.hand):
            for idx, inst in enumerate(zone):
                cdef = ctx.cards_by_id[inst.card_id]
                prio = _scrap_priority(cdef)
                if prio[0] <= 1 and prio < best_prio:
                    best_prio = prio
                    best_zone = zone
                    best_idx = idx

        if best_zone is not None and best_idx >= 0:
            removed = best_zone.pop(best_idx)
            ctx.state.trash.append(removed)
            ctx.state.telemetry.inc(ctx.state.telemetry.card_scrapped, removed.card_id)
            ctx.state.log(f"Thinned (scrapped) {removed.card_id}")
            ctx.hooks.emit(
                ctx.state,
                GameEvent(
                    EventType.ON_CARD_SCRAPPED,
                    player_id=ctx.player.player_id,
                    card_id=removed.card_id,
                ),
            )


def _handle_contribute_trade_pool(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.state.shared_trade_pool = min(
        ctx.max_shared_trade, ctx.state.shared_trade_pool + effect.amount
    )
    ctx.state.telemetry.assists_given += 1


def _handle_contribute_combat_pool(ctx: EffectContext, effect: EffectDef) -> None:
    # Immediate collaborative bonus damage when not using a separate combat pool
    _deal_combat_to_adversary(ctx, effect.amount)


def _handle_reduce_threat(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.state.adversary.threat = max(0, ctx.state.adversary.threat - effect.amount)


def _handle_gain_energy(ctx: EffectContext, effect: EffectDef) -> None:
    ctx.player.energy += effect.amount


EFFECT_HANDLERS: dict[EffectKind, EffectHandler] = {
    EffectKind.GAIN_TRADE: _handle_gain_trade,
    EffectKind.GAIN_COMBAT: _handle_gain_combat,
    EffectKind.GAIN_SHIELD: _handle_gain_shield,
    EffectKind.HEAL_TEAM: _handle_heal_team,
    EffectKind.DRAW: _handle_draw,
    EffectKind.ALLY_DRAW: _handle_ally_draw,
    EffectKind.ALLY_TRADE: _handle_ally_trade,
    EffectKind.ALLY_COMBAT: _handle_ally_combat,
    EffectKind.SCRAP_HAND_OR_DISCARD: _handle_scrap_hand_or_discard,
    EffectKind.CONTRIBUTE_TRADE_POOL: _handle_contribute_trade_pool,
    EffectKind.CONTRIBUTE_COMBAT_POOL: _handle_contribute_combat_pool,
    EffectKind.REDUCE_THREAT: _handle_reduce_threat,
    EffectKind.GAIN_ENERGY: _handle_gain_energy,
}


def resolve_effects(ctx: EffectContext, effects: list[EffectDef]) -> None:
    for eff in effects:
        if ctx.state.phase_completed_all or (
            not ctx.state.phase_id and ctx.state.adversary.hp <= 0
        ):
            break
        EFFECT_HANDLERS[eff.kind](ctx, eff)
