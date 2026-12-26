"""Swappable rule modules package."""

from deck_builder.engine.modules.registry import (
    COOP_REGISTRY,
    CYCLING_REGISTRY,
    ECONOMY_REGISTRY,
    IDENTITY_REGISTRY,
    MARKET_REGISTRY,
    PHASE_REGISTRY,
    TURN_ORDER_REGISTRY,
    ModuleSet,
    resolve_modules,
)

__all__ = [
    "COOP_REGISTRY",
    "CYCLING_REGISTRY",
    "ECONOMY_REGISTRY",
    "IDENTITY_REGISTRY",
    "MARKET_REGISTRY",
    "PHASE_REGISTRY",
    "TURN_ORDER_REGISTRY",
    "ModuleSet",
    "resolve_modules",
]
