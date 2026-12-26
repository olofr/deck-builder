"""Plugin registries for all swappable rule subsystems."""

from __future__ import annotations

from dataclasses import dataclass

from deck_builder.engine.modules.coop import (
    CardGiftingCoop,
    CoopModule,
    DirectAssistCoop,
    SharedPoolCoop,
)
from deck_builder.engine.modules.cycling import (
    CyclingModule,
    NoShuffleStackCycling,
    StandardReshuffleCycling,
)
from deck_builder.engine.modules.economy import (
    EconomyModule,
    EnergyGatedEconomy,
    PlayWholeHandEconomy,
)
from deck_builder.engine.modules.identity import (
    AsymmetricRolesIdentity,
    IdentityModule,
    SymmetricIdentity,
)
from deck_builder.engine.modules.market import FixedSupplyMarket, MarketModule, TradeRowMarket
from deck_builder.engine.modules.phase import (
    MultiPhaseProgression,
    PhaseModule,
    SingleStagePhase,
)
from deck_builder.engine.modules.turn_order import (
    SequentialTurnOrder,
    TurnOrderDeck,
    TurnOrderModule,
)
from deck_builder.schemas.ruleset import RulesetConfig

ECONOMY_REGISTRY: dict[str, EconomyModule] = {
    "play_whole_hand": PlayWholeHandEconomy(),
    "energy_gated": EnergyGatedEconomy(),
}

MARKET_REGISTRY: dict[str, MarketModule] = {
    "trade_row": TradeRowMarket(),
    "fixed_supply": FixedSupplyMarket(),
}

CYCLING_REGISTRY: dict[str, CyclingModule] = {
    "standard_reshuffle": StandardReshuffleCycling(),
    "no_shuffle_stack": NoShuffleStackCycling(),
}

TURN_ORDER_REGISTRY: dict[str, TurnOrderModule] = {
    "sequential": SequentialTurnOrder(),
    "turn_order_deck": TurnOrderDeck(),
}

COOP_REGISTRY: dict[str, CoopModule] = {
    "direct_assist": DirectAssistCoop(),
    "shared_pool": SharedPoolCoop(),
    "card_gifting": CardGiftingCoop(),
}

IDENTITY_REGISTRY: dict[str, IdentityModule] = {
    "symmetric": SymmetricIdentity(),
    "asymmetric_roles": AsymmetricRolesIdentity(),
}

PHASE_REGISTRY: dict[str, PhaseModule] = {
    "single_stage": SingleStagePhase(),
    "multi_phase": MultiPhaseProgression(),
}


@dataclass(frozen=True, slots=True)
class ModuleSet:
    economy: EconomyModule
    market: MarketModule
    cycling: CyclingModule
    turn_order: TurnOrderModule
    coop: CoopModule
    identity: IdentityModule
    phase: PhaseModule


def resolve_modules(ruleset: RulesetConfig) -> ModuleSet:
    return ModuleSet(
        economy=ECONOMY_REGISTRY[ruleset.economy_module],
        market=MARKET_REGISTRY[ruleset.market_module],
        cycling=CYCLING_REGISTRY[ruleset.cycling_module],
        turn_order=TURN_ORDER_REGISTRY[ruleset.turn_order_module],
        coop=COOP_REGISTRY[ruleset.coop_module],
        identity=IDENTITY_REGISTRY[ruleset.identity_module],
        phase=PHASE_REGISTRY[ruleset.phase_module],
    )
