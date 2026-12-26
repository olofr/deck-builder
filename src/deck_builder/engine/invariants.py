"""State invariant checks for fuzz testing and debugging."""

from __future__ import annotations

from deck_builder.engine.state import GameState


class InvariantViolation(AssertionError):
    """Raised when a GameState violates an engine conservation or bounds rule."""


def assert_invariants(state: GameState) -> None:
    """Validate card conservation, resource bounds, and terminal state consistency."""
    seen_uids: list[int] = []

    for player in state.players:
        if player.trade < 0:
            raise InvariantViolation(f"P{player.player_id} negative trade: {player.trade}")
        if player.energy < 0:
            raise InvariantViolation(f"P{player.player_id} negative energy: {player.energy}")
        if player.pending_bonus_trade < 0 or player.pending_bonus_combat < 0:
            raise InvariantViolation(f"P{player.player_id} negative pending bonus")
        for c in player.draw_pile:
            seen_uids.append(c.uid)
        for c in player.hand:
            seen_uids.append(c.uid)
        for c in player.in_play:
            seen_uids.append(c.uid)
        for b in player.bases:
            if b.current_defense <= 0:
                raise InvariantViolation(
                    f"P{player.player_id} base {b.card_id} has non-positive defense"
                )
            seen_uids.append(b.uid)
        for c in player.discard_pile:
            seen_uids.append(c.uid)

    for c in state.market.trade_deck:
        seen_uids.append(c.uid)
    for c in state.market.trade_row:
        seen_uids.append(c.uid)
    for pile in state.market.fixed_piles.values():
        for c in pile:
            seen_uids.append(c.uid)
    for c in state.trash:
        seen_uids.append(c.uid)

    if len(seen_uids) != state.next_uid:
        raise InvariantViolation(
            f"Card conservation failed: found {len(seen_uids)} instances, expected {state.next_uid}"
        )
    if len(set(seen_uids)) != state.next_uid:
        raise InvariantViolation("Duplicate card UID detected across zones")

    if not (0 <= state.team_hp <= state.max_team_hp):
        raise InvariantViolation(f"team_hp out of bounds: {state.team_hp}/{state.max_team_hp}")
    if state.team_shield < 0:
        raise InvariantViolation(f"Negative team_shield: {state.team_shield}")
    if state.shared_trade_pool < 0:
        raise InvariantViolation(f"Negative shared_trade_pool: {state.shared_trade_pool}")
    if state.adversary.hp < 0 or state.adversary.hp > state.adversary.max_hp:
        raise InvariantViolation(
            f"adversary.hp out of bounds: {state.adversary.hp}/{state.adversary.max_hp}"
        )
    if state.adversary.threat < 0:
        raise InvariantViolation(f"Negative threat: {state.adversary.threat}")
    if state.phase_progress < 0 or state.phase_target < 0 or state.phase_round < 1:
        raise InvariantViolation("Phase counters out of bounds")

    is_multi_phase = bool(state.phase_id)
    if state.status == "victory":
        if is_multi_phase and not state.phase_completed_all:
            raise InvariantViolation("Multi-phase victory requires phase_completed_all")
        if not is_multi_phase and state.adversary.hp != 0:
            raise InvariantViolation("Single-stage victory requires adversary.hp == 0")
    if state.status == "ongoing":
        if state.team_hp == 0 or state.phase_completed_all:
            raise InvariantViolation("Ongoing state cannot have 0 team HP or completed all phases")
        if not is_multi_phase and state.adversary.hp == 0:
            raise InvariantViolation("Ongoing single-stage state cannot have 0 adversary HP")
