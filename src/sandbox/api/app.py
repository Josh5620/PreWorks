from fastapi import FastAPI
from pydantic import BaseModel

from sandbox import __version__
from sandbox.settings import get_settings


class Health(BaseModel):
    status: str
    version: str
    sim_model: str | None
    openrouter_key_set: bool
    gemini_key_set: bool


def create_app() -> FastAPI:
    app = FastAPI(title="Agent Sandbox API", version=__version__)

    @app.get("/api/health", response_model=Health)
    def health() -> Health:
        settings = get_settings()
        return Health(
            status="ok",
            version=__version__,
            sim_model=settings.sim_model,
            openrouter_key_set=settings.openrouter_api_key is not None,
            gemini_key_set=settings.gemini_api_key is not None,
        )

    return app


app = create_app()
