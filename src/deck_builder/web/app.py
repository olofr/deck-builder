"""FastAPI application serving the tabletop REST API and static frontend."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from deck_builder.web.schemas import (
    ActionRequest,
    CatalogResponse,
    CreateMatchRequest,
    MatchView,
)
from deck_builder.web.sessions import SessionManager, build_catalog

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(session_manager: SessionManager | None = None) -> FastAPI:
    """Create a configured FastAPI app bound to a SessionManager."""
    app = FastAPI(
        title="Collaborative Deck Builder",
        version="0.1.0",
        description="Interactive web tabletop UI backed by the deterministic Python GameEngine.",
    )
    sessions = session_manager or SessionManager()

    @app.get("/api/catalog", response_model=CatalogResponse)
    def get_catalog() -> CatalogResponse:
        return build_catalog()

    @app.post("/api/matches", response_model=MatchView)
    def create_match(req: CreateMatchRequest) -> MatchView:
        try:
            return sessions.create_match(req)
        except (ValueError, FileNotFoundError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/matches/{match_id}", response_model=MatchView)
    def get_match(match_id: str) -> MatchView:
        try:
            return sessions.get_match(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/matches/{match_id}/action", response_model=MatchView)
    def post_action(match_id: str, req: ActionRequest) -> MatchView:
        try:
            return sessions.apply_human_action(
                match_id, action_index=req.action_index, play_all=req.play_all
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/matches/{match_id}/step-ai", response_model=MatchView)
    def post_step_ai(match_id: str) -> MatchView:
        try:
            return sessions.step_ai_turn(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/matches/{match_id}/undo", response_model=MatchView)
    def post_undo(match_id: str) -> MatchView:
        try:
            return sessions.undo(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.post("/api/matches/{match_id}/restart", response_model=MatchView)
    def post_restart(match_id: str) -> MatchView:
        try:
            return sessions.restart(match_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    return app
