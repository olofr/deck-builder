"""Tests for the FastAPI web tabletop backend, session lifecycle, Undo, and AI stepping."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from deck_builder.web import create_app


@pytest.fixture()
def client() -> TestClient:
    return TestClient(create_app())


def test_static_assets_and_catalog(client: TestClient) -> None:
    res_html = client.get("/")
    assert res_html.status_code == 200
    assert "Collaborative Deck Builder" in res_html.text

    assert client.get("/static/styles.css").status_code == 200
    assert client.get("/static/js/app.js").status_code == 200

    res_cat = client.get("/api/catalog")
    assert res_cat.status_code == 200
    cat = res_cat.json()
    ruleset_ids = {r["id"] for r in cat["rulesets"]}
    assert {
        "baseline_coop",
        "fixed_supply_coop",
        "shared_pool_coop",
        "energy_gated_coop",
        "asymmetric_roles_coop",
        "asymmetric_gifting_coop",
        "grand_heist_coop",
        "grand_heist_pool_coop",
    } <= ruleset_ids
    role_ids = {r["id"] for r in cat["roles"]}
    assert {"role_striker", "role_safecracker", "role_fixer", "role_grifter", "role_wheelman"} <= (
        role_ids
    )
    assert "offense_skirmish" in cat["cards"]
    assert "tech_thermal_lance" in cat["cards"]
    assert "heist" in cat["cards"]["tech_thermal_lance"]["phase_texts"]
    adv_ids = {a["id"] for a in cat["adversaries"]}
    assert {"sentinel_alpha", "grand_vault_security", "high_roller_syndicate"} <= adv_ids


@pytest.mark.parametrize(
    "ruleset",
    [
        "baseline_coop",
        "fixed_supply_coop",
        "shared_pool_coop",
        "energy_gated_coop",
        "asymmetric_roles_coop",
        "asymmetric_gifting_coop",
        "grand_heist_coop",
        "grand_heist_pool_coop",
    ],
)
def test_match_play_and_ai_step_all_rulesets(client: TestClient, ruleset: str) -> None:
    res = client.post(
        "/api/matches",
        json={
            "ruleset": ruleset,
            "players": 2,
            "humans": 1,
            "ai_policy": "coop",
            "seed": 42,
        },
    )
    assert res.status_code == 200, res.text
    view = res.json()
    match_id = view["match_id"]

    # If turn_order_deck started on AI, step until human turn
    guard = 0
    while view["status"] == "ongoing" and not view["is_human_turn"] and guard < 5:
        view = client.post(f"/api/matches/{match_id}/step-ai").json()
        guard += 1

    assert view["status"] == "ongoing"
    assert view["is_human_turn"] is True

    # Play first legal card or play_all under play_whole_hand
    if view["economy_module"] == "play_whole_hand" and view["can_play_all"]:
        r_play = client.post(f"/api/matches/{match_id}/action", json={"play_all": True})
        assert r_play.status_code == 200
        view = r_play.json()
    else:
        play_act = next(a for a in view["legal_actions"] if a["action_type"] == "play_card")
        r_play = client.post(
            f"/api/matches/{match_id}/action", json={"action_index": play_act["index"]}
        )
        assert r_play.status_code == 200
        view = r_play.json()

    # End human turn
    end_act = next(a for a in view["legal_actions"] if a["action_type"] == "end_turn")
    r_end = client.post(f"/api/matches/{match_id}/action", json={"action_index": end_act["index"]})
    assert r_end.status_code == 200
    view = r_end.json()

    # Step AI turn(s) back to human or terminal
    steps = 0
    while view["status"] == "ongoing" and not view["is_human_turn"] and steps < 5:
        r_ai = client.post(f"/api/matches/{match_id}/step-ai")
        assert r_ai.status_code == 200
        view = r_ai.json()
        steps += 1

    assert view["round_num"] >= 1


def test_deterministic_undo_and_restart_seed(client: TestClient) -> None:
    initial = client.post(
        "/api/matches",
        json={"ruleset": "baseline_coop", "players": 2, "humans": 1, "seed": 7},
    ).json()
    match_id = initial["match_id"]
    initial_hash = initial["stats"]["state_hash"]
    assert initial["can_undo"] is False

    # Perform play_all
    after_play = client.post(f"/api/matches/{match_id}/action", json={"play_all": True}).json()
    assert after_play["can_undo"] is True
    assert after_play["stats"]["state_hash"] != initial_hash

    # Undo should restore exact initial state hash
    after_undo = client.post(f"/api/matches/{match_id}/undo").json()
    assert after_undo["stats"]["state_hash"] == initial_hash
    assert after_undo["can_undo"] is False

    # Play, end turn, step AI, then restart seed -> exact initial hash
    v = client.post(f"/api/matches/{match_id}/action", json={"play_all": True}).json()
    end_act = next(a for a in v["legal_actions"] if a["action_type"] == "end_turn")
    client.post(f"/api/matches/{match_id}/action", json={"action_index": end_act["index"]})
    client.post(f"/api/matches/{match_id}/step-ai")

    restarted = client.post(f"/api/matches/{match_id}/restart").json()
    assert restarted["stats"]["state_hash"] == initial_hash
    assert restarted["round_num"] == 1


def test_hotseat_two_human_seats(client: TestClient) -> None:
    view = client.post(
        "/api/matches",
        json={"ruleset": "baseline_coop", "players": 2, "humans": 2, "seed": 9},
    ).json()
    match_id = view["match_id"]
    assert view["active_player_id"] == 0
    assert view["is_human_turn"] is True

    end_act = next(a for a in view["legal_actions"] if a["action_type"] == "end_turn")
    next_view = client.post(
        f"/api/matches/{match_id}/action", json={"action_index": end_act["index"]}
    ).json()
    assert next_view["active_player_id"] == 1
    assert next_view["is_human_turn"] is True
    assert len(next_view["players"][1]["hand"]) == 5


def test_error_handling(client: TestClient) -> None:
    assert client.get("/api/matches/missing").status_code == 404

    view = client.post(
        "/api/matches",
        json={"ruleset": "energy_gated_coop", "players": 2, "humans": 1, "seed": 1},
    ).json()
    mid = view["match_id"]

    # play_all rejected in energy_gated mode
    assert client.post(f"/api/matches/{mid}/action", json={"play_all": True}).status_code == 400
    # out-of-range action index rejected
    assert client.post(f"/api/matches/{mid}/action", json={"action_index": 999}).status_code == 400


def test_web_roles_and_card_gifting_with_undo(client: TestClient) -> None:
    view = client.post(
        "/api/matches",
        json={
            "ruleset": "asymmetric_gifting_coop",
            "adversary": "sentinel_alpha",
            "players": 2,
            "humans": 1,
            "seed": 42,
        },
    ).json()
    mid = view["match_id"]
    assert view["identity_module"] == "asymmetric_roles"
    assert view["coop_module"] == "card_gifting"
    assert view["players"][0]["role_name"] == "Striker"
    assert view["players"][1]["role_name"] == "Quartermaster"

    # Play opening hand so P0 has Trade to gift a market card to P1
    after_play = client.post(f"/api/matches/{mid}/action", json={"play_all": True}).json()
    before_gift_hash = after_play["stats"]["state_hash"]
    gift_act = next(a for a in after_play["legal_actions"] if a["action_type"] == "buy_for_ally")
    after_gift = client.post(
        f"/api/matches/{mid}/action", json={"action_index": gift_act["index"]}
    ).json()
    assert after_gift["stats"]["gifts_given"] == 1
    assert (
        after_gift["players"][1]["discard_count"] == after_play["players"][1]["discard_count"] + 1
    )

    # Undo should revert the gift cleanly to the exact pre-gift state hash
    undone = client.post(f"/api/matches/{mid}/undo").json()
    assert undone["stats"]["state_hash"] == before_gift_hash
    assert undone["stats"]["gifts_given"] == 0


def test_web_three_phase_heist_lifecycle(client: TestClient) -> None:
    view = client.post(
        "/api/matches",
        json={
            "ruleset": "grand_heist_coop",
            "adversary": "grand_vault_security",
            "players": 2,
            "humans": 1,
            "ai_policy": "coop",
            "seed": 7,
        },
    ).json()
    mid = view["match_id"]
    assert view["theme_id"] == "heist"
    assert view["phase_module"] == "multi_phase"
    assert view["phase_id"] == "prepare"
    assert view["allows_market_buy"] is True
    assert [p["id"] for p in view["phases"]] == ["prepare", "heist", "escape"]
    assert [p["status"] for p in view["phases"]] == ["active", "upcoming", "upcoming"]
    assert view["players"][0]["role_name"] == "The Safecracker"
    assert view["players"][1]["role_name"] == "The Fixer"

    # Advance through 4 Prepare rounds into Act II: The Heist
    guard = 0
    while view["status"] == "ongoing" and view["phase_id"] == "prepare" and guard < 20:
        if view["is_human_turn"]:
            if view["can_play_all"]:
                view = client.post(f"/api/matches/{mid}/action", json={"play_all": True}).json()
            end_act = next(a for a in view["legal_actions"] if a["action_type"] == "end_turn")
            view = client.post(
                f"/api/matches/{mid}/action", json={"action_index": end_act["index"]}
            ).json()
        else:
            view = client.post(f"/api/matches/{mid}/step-ai").json()
        guard += 1

    assert view["status"] == "ongoing"
    assert view["phase_id"] == "heist"
    assert view["allows_market_buy"] is False
    assert [p["status"] for p in view["phases"]] == ["completed", "active", "upcoming"]

    # Play hand in Act II and verify Undo works cleanly across phase state
    if view["is_human_turn"] and view["can_play_all"]:
        pre_hash = view["stats"]["state_hash"]
        played = client.post(f"/api/matches/{mid}/action", json={"play_all": True}).json()
        assert played["stats"]["state_hash"] != pre_hash
        undone = client.post(f"/api/matches/{mid}/undo").json()
        assert undone["stats"]["state_hash"] == pre_hash
        assert undone["phase_id"] == "heist"
