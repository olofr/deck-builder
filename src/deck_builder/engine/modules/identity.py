"""Swappable Player Identity modules (Symmetric vs. Asymmetric Cooperative Roles)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Protocol

from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState, PlayerState
from deck_builder.schemas.cards import CardDef, CardSetDef, EffectDef
from deck_builder.schemas.roles import RoleDef, RoleSetDef, RoleTrigger
from deck_builder.schemas.ruleset import RulesetConfig

ResolveEffectsFn = Callable[[GameState, PlayerState, list[EffectDef], int | None], None]


class IdentityModule(Protocol):
    name: str

    def assign_roles(
        self,
        state: GameState,
        role_set: RoleSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
    ) -> None: ...

    def starter_deck_for_player(
        self,
        player: PlayerState,
        card_set: CardSetDef,
        roles_by_id: dict[str, RoleDef],
    ) -> dict[str, int]: ...

    def on_turn_start(
        self,
        state: GameState,
        player: PlayerState,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
    ) -> None: ...

    def on_card_played(
        self,
        state: GameState,
        player: PlayerState,
        card_def: CardDef,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
        target_player_idx: int | None,
    ) -> None: ...


class SymmetricIdentity:
    """Every player shares the same starter deck with no asymmetric passives."""

    name = "symmetric"

    def assign_roles(
        self,
        state: GameState,
        role_set: RoleSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
    ) -> None:
        for player in state.players:
            player.role_id = None

    def starter_deck_for_player(
        self,
        player: PlayerState,
        card_set: CardSetDef,
        roles_by_id: dict[str, RoleDef],
    ) -> dict[str, int]:
        return card_set.starter_deck

    def on_turn_start(
        self,
        state: GameState,
        player: PlayerState,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
    ) -> None:
        return None

    def on_card_played(
        self,
        state: GameState,
        player: PlayerState,
        card_def: CardDef,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
        target_player_idx: int | None,
    ) -> None:
        return None


class AsymmetricRolesIdentity:
    """Assigns distinct cooperative roles with unique starter decks and passive triggers."""

    name = "asymmetric_roles"

    def assign_roles(
        self,
        state: GameState,
        role_set: RoleSetDef | None,
        ruleset: RulesetConfig,
        rng: DeterministicRNG,
    ) -> None:
        if role_set is None or not role_set.roles:
            raise ValueError("asymmetric_roles identity module requires a non-empty RoleSetDef")
        configured_order: list[str] = list(ruleset.identity_params.get("role_order", []))
        role_ids = configured_order if configured_order else [r.id for r in role_set.roles]
        if bool(ruleset.identity_params.get("shuffle_roles", False)):
            rng.shuffle(role_ids)
        for idx, player in enumerate(state.players):
            player.role_id = role_ids[idx % len(role_ids)]

    def starter_deck_for_player(
        self,
        player: PlayerState,
        card_set: CardSetDef,
        roles_by_id: dict[str, RoleDef],
    ) -> dict[str, int]:
        if player.role_id and player.role_id in roles_by_id:
            return roles_by_id[player.role_id].starter_deck
        return card_set.starter_deck

    def on_turn_start(
        self,
        state: GameState,
        player: PlayerState,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
    ) -> None:
        player.role_passive_used_this_turn = False
        if not player.role_id or player.role_id not in roles_by_id:
            return
        role = roles_by_id[player.role_id]
        if role.passive_trigger == RoleTrigger.ON_TURN_START and role.passive_effects:
            player.role_passive_used_this_turn = True
            state.telemetry.role_passives_triggered += 1
            state.log(f"Role passive ({role.name}): {role.passive_summary()}")
            resolve_fn(state, player, role.passive_effects, None)

    def on_card_played(
        self,
        state: GameState,
        player: PlayerState,
        card_def: CardDef,
        roles_by_id: dict[str, RoleDef],
        resolve_fn: ResolveEffectsFn,
        target_player_idx: int | None,
    ) -> None:
        if player.role_passive_used_this_turn or not player.role_id:
            return
        role = roles_by_id.get(player.role_id)
        if role is None or role.passive_trigger != RoleTrigger.ON_FIRST_FACTION_PLAY:
            return
        if role.passive_faction == card_def.faction and role.passive_effects:
            player.role_passive_used_this_turn = True
            state.telemetry.role_passives_triggered += 1
            state.log(f"Role passive ({role.name}): {role.passive_summary()}")
            resolve_fn(state, player, role.passive_effects, target_player_idx)
