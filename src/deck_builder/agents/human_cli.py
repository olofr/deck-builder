"""Interactive Rich CLI human playtest agent."""

from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from deck_builder.agents.base import Agent
from deck_builder.engine.rng import DeterministicRNG
from deck_builder.engine.state import GameState
from deck_builder.schemas.actions import Action, ActionType
from deck_builder.schemas.adversary import AdversaryDef
from deck_builder.schemas.cards import CardDef


class HumanCLIAgent(Agent):
    """Interactive terminal player displaying full co-op board state and numbered actions."""

    name = "human_cli"

    def __init__(
        self,
        adversary_def: AdversaryDef,
        console: Console | None = None,
    ) -> None:
        self.adversary_def = adversary_def
        self.intents_by_id = {i.id: i for i in adversary_def.intents}
        self.console = console or Console()

    def choose_action(
        self,
        state: GameState,
        legal_actions: list[Action],
        cards_by_id: dict[str, CardDef],
        rng: DeterministicRNG,
    ) -> Action:
        self._render_state(state, cards_by_id)
        self._render_actions(legal_actions, cards_by_id)

        play_actions = [a for a in legal_actions if a.action_type == ActionType.PLAY_CARD]
        while True:
            prompt = (
                "Choose action # (or 'p' to play first hand card, 'e' to end turn, 'q' to quit): "
            )
            raw = self.console.input(f"[bold cyan]{prompt}[/bold cyan]").strip().lower()
            if raw in ("q", "quit"):
                raise KeyboardInterrupt("Player exited game")
            if raw == "e":
                for act in legal_actions:
                    if act.action_type == ActionType.END_TURN:
                        return act
            if raw == "p" and play_actions:
                return play_actions[0]
            if raw.isdigit():
                idx = int(raw)
                if 0 <= idx < len(legal_actions):
                    return legal_actions[idx]
            self.console.print("[red]Invalid selection. Try again.[/red]")

    def _render_state(self, state: GameState, cards_by_id: dict[str, CardDef]) -> None:
        player = state.active_player()
        intent = self.intents_by_id[state.adversary.next_intent_id]
        escalation = (
            (state.round_num - 1) // self.adversary_def.escalation_interval
        ) * self.adversary_def.escalation_damage + (state.adversary.threat // 3)

        phase_line = ""
        if state.phase_id:
            if state.phase_target > 0:
                phase_line = (
                    f"Phase: [bold yellow]{state.phase_id.upper()}[/bold yellow] "
                    f"(Progress {state.phase_progress}/{state.phase_target}, Phase Round {state.phase_round})\n"
                )
            else:
                phase_line = (
                    f"Phase: [bold yellow]{state.phase_id.upper()}[/bold yellow] "
                    f"(Prep Intel {state.phase_progress}, Phase Round {state.phase_round})\n"
                )

        header = (
            f"{phase_line}"
            f"[bold]Round {state.round_num}[/bold] | Active: [bold green]P{player.player_id}[/bold green] | "
            f"Team HP: [bold red]{state.team_hp}/{state.max_team_hp}[/bold red] | "
            f"Shield: [cyan]{state.team_shield}[/cyan] | Shared Trade Pool: [yellow]{state.shared_trade_pool}[/yellow]\n"
            f"Adversary [bold magenta]{self.adversary_def.name}[/bold magenta]: "
            f"HP [bold]{state.adversary.hp}/{state.adversary.max_hp}[/bold] | "
            f"Threat: {state.adversary.threat} | "
            f"Next Intent: [yellow]{intent.name}[/yellow] ({intent.summary_text()}, esc +{escalation})"
        )
        self.console.print(Panel(header, title="Collaborative Deck Builder"))

        # Active player info & allies
        p_lines = [
            f"Trade: [yellow]{player.trade}[/yellow] | Energy: [cyan]{player.energy}[/cyan] | "
            f"Draw: {len(player.draw_pile)} | Discard: {len(player.discard_pile)}"
        ]
        for other in state.players:
            bases_str = (
                ", ".join(
                    f"{cards_by_id[b.card_id].name}(Def {b.current_defense})" for b in other.bases
                )
                or "none"
            )
            tag = " (YOU)" if other.player_id == player.player_id else ""
            p_lines.append(
                f"  P{other.player_id}{tag}: Hand {len(other.hand)} | "
                f"Pending +Trade:{other.pending_bonus_trade} +Combat:{other.pending_bonus_combat} | "
                f"Bases: {bases_str}"
            )
        self.console.print("\n".join(p_lines))

        # Market table
        market_tbl = Table(title="Market", show_lines=False)
        market_tbl.add_column("Slot")
        market_tbl.add_column("Card")
        market_tbl.add_column("Faction")
        market_tbl.add_column("Cost", justify="right")
        market_tbl.add_column("Effects")

        if state.market.trade_row:
            for idx, inst in enumerate(state.market.trade_row):
                cdef = cards_by_id[inst.card_id]
                market_tbl.add_row(
                    f"[{idx}]", cdef.name, cdef.faction.value, str(cdef.cost), cdef.summary_text()
                )
        else:
            for cid, pile in state.market.fixed_piles.items():
                if pile:
                    cdef = cards_by_id[cid]
                    market_tbl.add_row(
                        f"x{len(pile)}",
                        cdef.name,
                        cdef.faction.value,
                        str(cdef.cost),
                        cdef.summary_text(),
                    )
        if state.market.always_available_id:
            cdef = cards_by_id[state.market.always_available_id]
            market_tbl.add_row(
                "Basic", cdef.name, cdef.faction.value, str(cdef.cost), cdef.summary_text()
            )
        self.console.print(market_tbl)

        # Hand display
        hand_str = (
            ", ".join(
                f"{cards_by_id[c.card_id].name}[{cards_by_id[c.card_id].faction.value}]"
                for c in player.hand
            )
            or "(empty)"
        )
        in_play_str = ", ".join(cards_by_id[c.card_id].name for c in player.in_play) or "(none)"
        self.console.print(f"[bold]Hand:[/bold] {hand_str}")
        self.console.print(f"[bold]In Play:[/bold] {in_play_str}")

    def _render_actions(self, legal_actions: list[Action], cards_by_id: dict[str, CardDef]) -> None:
        self.console.print("\n[bold]Legal Actions:[/bold]")
        for idx, act in enumerate(legal_actions):
            extra = ""
            if act.card_id and act.card_id in cards_by_id:
                cdef = cards_by_id[act.card_id]
                extra = f" — [dim]{cdef.summary_text()}[/dim]"
            self.console.print(f"  [bold]{idx}[/bold]: {act.label()}{extra}")
