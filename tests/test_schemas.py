"""Tests for YAML content schemas, validation rules, and tuning overrides."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from deck_builder.content.loader import (
    DEFAULT_CONTENT_DIR,
    apply_card_overrides,
    load_adversary_set,
    load_bundle,
    load_card_set,
    load_phase_set,
    load_role_set,
    load_ruleset,
)
from deck_builder.schemas import (
    CardDef,
    CardSetDef,
    CardType,
    Faction,
    PhaseDef,
    PhaseSetDef,
    PhaseTransitionKind,
    RoleDef,
    RoleSetDef,
    RoleTrigger,
)


def test_load_default_content_packs() -> None:
    card_set = load_card_set()
    adv_set = load_adversary_set()
    ruleset = load_ruleset("baseline_coop")

    assert len(card_set.cards) >= 20
    assert card_set.always_available_card_id == "basic_trader"
    assert sum(card_set.starter_deck.values()) == 10
    assert len(adv_set.adversaries) >= 2
    assert ruleset.economy_module == "play_whole_hand"
    assert ruleset.market_module == "trade_row"


def test_card_type_defense_validation() -> None:
    with pytest.raises(ValidationError):
        CardDef(id="bad_base", name="Bad Base", card_type=CardType.BASE, defense=0)
    with pytest.raises(ValidationError):
        CardDef(id="bad_action", name="Bad Action", card_type=CardType.ACTION, defense=3)


def test_card_set_rejects_unknown_starter_reference() -> None:
    with pytest.raises(ValidationError):
        CardSetDef(
            name="Bad",
            starter_deck={"missing_card": 5},
            cards=[CardDef(id="real_card", name="Real", faction=Faction.NEUTRAL)],
        )


def test_apply_card_overrides_changes_cost_and_effect() -> None:
    base = load_card_set()
    modified = apply_card_overrides(
        base,
        ["offense_skirmish:cost=3", "offense_skirmish:primary.0=5", "offense_skirmish:ally.0=4"],
    )
    skirmish = modified.by_id()["offense_skirmish"]
    assert skirmish.cost == 3
    assert skirmish.primary_effects[0].amount == 5
    assert skirmish.ally_effects[0].amount == 4


def test_content_hash_changes_with_overrides() -> None:
    b1 = load_bundle(ruleset="baseline_coop")
    b2 = load_bundle(ruleset="baseline_coop")
    b3 = load_bundle(ruleset="baseline_coop", overrides=["offense_skirmish:cost=2"])
    assert b1.content_hash == b2.content_hash
    assert b1.content_hash != b3.content_hash


def test_load_role_set_and_constraints() -> None:
    role_set = load_role_set()
    assert len(role_set.roles) == 4
    assert {"role_striker", "role_quartermaster", "role_tactician", "role_guardian"} == set(
        role_set.by_id().keys()
    )
    for role in role_set.roles:
        assert sum(role.starter_deck.values()) == 10

    # on_first_faction_play requires passive_faction
    with pytest.raises(ValidationError):
        RoleDef(
            id="bad_role",
            name="Bad",
            preferred_faction=Faction.OFFENSE,
            starter_deck={"starter_trade": 10},
            passive_trigger=RoleTrigger.ON_FIRST_FACTION_PLAY,
            passive_faction=None,
        )

    # duplicate role IDs rejected
    sample = role_set.roles[0]
    with pytest.raises(ValidationError):
        RoleSetDef(name="Dup", roles=[sample, sample])


def test_phase_set_and_heist_bundle_loading() -> None:
    phase_set = load_phase_set(DEFAULT_CONTENT_DIR / "phases" / "grand_heist_phases.yaml")
    assert [p.id for p in phase_set.phases] == ["prepare", "heist", "escape"]
    assert phase_set.phases[0].transition_kind == PhaseTransitionKind.FIXED_ROUNDS
    assert phase_set.phases[0].allow_market_buy is True
    assert phase_set.phases[1].allow_market_buy is False
    assert phase_set.phases[2].allow_market_buy is False

    # fixed_rounds phase without duration_rounds must fail
    with pytest.raises(ValidationError):
        PhaseDef(id="bad_fixed", name="Bad", transition_kind=PhaseTransitionKind.FIXED_ROUNDS)
    # progress_target phase without positive target must fail
    with pytest.raises(ValidationError):
        PhaseDef(id="bad_prog", name="Bad", transition_kind=PhaseTransitionKind.PROGRESS_TARGET)
    # duplicate phase IDs must fail
    p0 = phase_set.phases[0]
    with pytest.raises(ValidationError):
        PhaseSetDef(name="Dup", phases=[p0, p0])

    bundle = load_bundle(ruleset="grand_heist_coop", num_players=2)
    assert bundle.ruleset.phase_module == "multi_phase"
    assert bundle.ruleset.theme_id == "heist"
    assert bundle.adversary.id == "grand_vault_security"
    assert bundle.phase_set is not None
    assert len(bundle.card_set.cards) >= 25
    assert bundle.role_set is not None
    assert {"role_safecracker", "role_fixer", "role_grifter", "role_wheelman"} == set(
        bundle.role_set.by_id().keys()
    )
