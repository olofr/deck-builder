"""Content loading, validation, overrides, and deterministic content hashing."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from deck_builder.schemas import (
    AdversaryDef,
    AdversarySetDef,
    CardSetDef,
    PhaseSetDef,
    RoleSetDef,
    RulesetConfig,
)

DEFAULT_CONTENT_DIR = Path(__file__).resolve().parents[3] / "content"


@dataclass(frozen=True)
class ContentBundle:
    """Validated bundle of cards, adversary, roles, phases, and ruleset ready for simulation."""

    card_set: CardSetDef
    adversary: AdversaryDef
    ruleset: RulesetConfig
    content_hash: str
    role_set: RoleSetDef | None = None
    phase_set: PhaseSetDef | None = None


def _load_yaml(path: Path) -> dict:
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    if not isinstance(data, dict):
        raise ValueError(f"Expected YAML mapping in {path}")
    return data


def _resolve_content_path(
    explicit: Path | None, subdir: str, filename_from_ruleset: str | None, default_filename: str
) -> Path:
    if explicit is not None:
        return explicit
    fname = filename_from_ruleset or default_filename
    candidate = Path(fname)
    if candidate.exists():
        return candidate
    return DEFAULT_CONTENT_DIR / subdir / fname


def load_card_set(path: Path | None = None) -> CardSetDef:
    target = path or (DEFAULT_CONTENT_DIR / "cards" / "core_set.yaml")
    return CardSetDef.model_validate(_load_yaml(target))


def load_adversary_set(path: Path | None = None) -> AdversarySetDef:
    target = path or (DEFAULT_CONTENT_DIR / "adversaries" / "core_bosses.yaml")
    return AdversarySetDef.model_validate(_load_yaml(target))


def load_role_set(path: Path | None = None) -> RoleSetDef:
    target = path or (DEFAULT_CONTENT_DIR / "roles" / "core_roles.yaml")
    return RoleSetDef.model_validate(_load_yaml(target))


def load_phase_set(path: Path | None = None) -> PhaseSetDef:
    target = path or (DEFAULT_CONTENT_DIR / "phases" / "grand_heist_phases.yaml")
    return PhaseSetDef.model_validate(_load_yaml(target))


def load_ruleset(path_or_name: str | Path | None = None) -> RulesetConfig:
    if path_or_name is None:
        target = DEFAULT_CONTENT_DIR / "rulesets" / "baseline_coop.yaml"
    else:
        candidate = Path(path_or_name)
        if candidate.exists():
            target = candidate
        else:
            name = str(path_or_name)
            if not name.endswith(".yaml"):
                name = f"{name}.yaml"
            target = DEFAULT_CONTENT_DIR / "rulesets" / name
    return RulesetConfig.model_validate(_load_yaml(target))


def compute_content_hash(
    card_set: CardSetDef,
    adversary: AdversaryDef,
    ruleset: RulesetConfig,
    role_set: RoleSetDef | None = None,
    phase_set: PhaseSetDef | None = None,
) -> str:
    payload = {
        "card_set": card_set.model_dump(mode="json"),
        "adversary": adversary.model_dump(mode="json"),
        "ruleset": ruleset.model_dump(mode="json"),
        "role_set": role_set.model_dump(mode="json") if role_set is not None else None,
        "phase_set": phase_set.model_dump(mode="json") if phase_set is not None else None,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:12]


def apply_card_overrides(card_set: CardSetDef, overrides: list[str]) -> CardSetDef:
    """Apply inline tuning overrides like 'offense_skirmish:cost=2' or 'offense_skirmish:primary.0=4'.

    Supported fields:
      - cost=<int>
      - play_cost=<int>
      - defense=<int>
      - copies_in_market=<int>
      - primary.<idx>=<int>   (sets amount of primary_effects[idx])
      - ally.<idx>=<int>      (sets amount of ally_effects[idx])
      - scrap.<idx>=<int>     (sets amount of scrap_effects[idx])
    """
    if not overrides:
        return card_set
    data = card_set.model_dump(mode="python")
    cards_by_id = {c["id"]: c for c in data["cards"]}

    for spec in overrides:
        if ":" not in spec or "=" not in spec:
            raise ValueError(f"Invalid override '{spec}'. Expected '<card_id>:<field>=<int>'")
        card_id, expr = spec.split(":", 1)
        field, raw_val = expr.split("=", 1)
        if card_id not in cards_by_id:
            raise ValueError(f"Override references unknown card_id '{card_id}'")
        val = int(raw_val)
        card = cards_by_id[card_id]

        if field in ("cost", "play_cost", "defense", "copies_in_market"):
            card[field] = val
        elif field.startswith(("primary.", "ally.", "scrap.")):
            group, idx_str = field.split(".", 1)
            key = f"{group}_effects"
            idx = int(idx_str)
            if idx < 0 or idx >= len(card[key]):
                raise ValueError(f"Override index out of range: {spec}")
            card[key][idx]["amount"] = val
        else:
            raise ValueError(f"Unsupported override field '{field}' in '{spec}'")

    return CardSetDef.model_validate(data)


def load_bundle(
    cards_path: Path | None = None,
    adversaries_path: Path | None = None,
    adversary_id: str | None = None,
    ruleset: str | Path | None = None,
    num_players: int | None = None,
    overrides: list[str] | None = None,
    roles_path: Path | None = None,
    phases_path: Path | None = None,
) -> ContentBundle:
    ruleset_cfg = load_ruleset(ruleset)
    if num_players is not None:
        ruleset_cfg = ruleset_cfg.model_copy(update={"num_players": num_players})

    resolved_cards = _resolve_content_path(
        cards_path, "cards", ruleset_cfg.cards_file, "core_set.yaml"
    )
    resolved_advs = _resolve_content_path(
        adversaries_path, "adversaries", ruleset_cfg.adversaries_file, "core_bosses.yaml"
    )
    resolved_roles = _resolve_content_path(
        roles_path, "roles", ruleset_cfg.roles_file, "core_roles.yaml"
    )

    card_set = load_card_set(resolved_cards)
    if overrides:
        card_set = apply_card_overrides(card_set, overrides)

    cards_by_id = card_set.by_id()
    adv_set = load_adversary_set(resolved_advs)
    chosen_adv_id = adversary_id or ruleset_cfg.default_adversary_id
    if chosen_adv_id is None:
        adversary = adv_set.adversaries[0]
    else:
        by_id = adv_set.by_id()
        if chosen_adv_id not in by_id:
            raise ValueError(
                f"Unknown adversary '{chosen_adv_id}'. Available: {', '.join(by_id.keys())}"
            )
        adversary = by_id[chosen_adv_id]

    if adversary.clutter_card_id and adversary.clutter_card_id not in cards_by_id:
        raise ValueError(
            f"Adversary '{adversary.id}' references unknown clutter card "
            f"'{adversary.clutter_card_id}'"
        )

    role_set = load_role_set(resolved_roles)
    for role in role_set.roles:
        for cid in role.starter_deck:
            if cid not in cards_by_id:
                raise ValueError(
                    f"Role '{role.id}' starter_deck references unknown card_id '{cid}'"
                )

    role_order = ruleset_cfg.identity_params.get("role_order", [])
    roles_by_id = role_set.by_id()
    for rid in role_order:
        if rid not in roles_by_id:
            raise ValueError(f"Ruleset '{ruleset_cfg.name}' references unknown role_id '{rid}'")

    phase_set: PhaseSetDef | None = None
    if phases_path is not None or ruleset_cfg.phases_file is not None:
        resolved_phases = _resolve_content_path(
            phases_path, "phases", ruleset_cfg.phases_file, "grand_heist_phases.yaml"
        )
        phase_set = load_phase_set(resolved_phases)
        valid_phase_ids = set(phase_set.by_id().keys())
        for card in card_set.cards:
            for pid in card.phase_effects:
                if pid not in valid_phase_ids:
                    raise ValueError(
                        f"Card '{card.id}' phase_effects references unknown phase '{pid}'"
                    )
        for intent in adversary.intents:
            for pid in intent.phases:
                if pid not in valid_phase_ids:
                    raise ValueError(f"Intent '{intent.id}' references unknown phase '{pid}'")
    elif ruleset_cfg.phase_module == "multi_phase":
        raise ValueError(
            f"Ruleset '{ruleset_cfg.name}' uses phase_module='multi_phase' but sets no phases_file"
        )

    content_hash = compute_content_hash(card_set, adversary, ruleset_cfg, role_set, phase_set)
    return ContentBundle(
        card_set=card_set,
        adversary=adversary,
        ruleset=ruleset_cfg,
        content_hash=content_hash,
        role_set=role_set,
        phase_set=phase_set,
    )
