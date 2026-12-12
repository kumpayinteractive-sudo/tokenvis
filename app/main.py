"""TokenVis — AI-visibility agent for Solana tokens (Long Tail hackathon).

Endpoints:
  GET  /                        single-page UI
  GET  /api/health              config status (which keys are set, never values)
  GET  /api/token/{address}     CoinGecko market snapshot for a token address
  POST /api/visibility          {address, num_prompts?} -> visibility memo
  GET  /api/wallet/{address}    wallet holdings (needs Pro key; else reports so)
"""
from __future__ import annotations

import os
from functools import partial

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .coingecko import CoinGecko, TokenNotFound
from .llm import LLMError, complete as llm_complete
from .settings import settings
from .visibility import run_visibility

app = FastAPI(title="TokenVis", version="0.1.0")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")


def _cg() -> CoinGecko:
    return CoinGecko(
        settings.coingecko_base_url,
        api_key=settings.coingecko_api_key,
        key_header=settings.coingecko_key_header,
    )


class VisibilityRequest(BaseModel):
    address: str
    num_prompts: int = 5


@app.get("/api/health")
def health() -> dict:
    return {
        "status": "ok",
        "coingecko_base_url": settings.coingecko_base_url,
        "coingecko_key_set": bool(settings.coingecko_api_key),
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model,
        "llm_key_set": bool(settings.llm_api_key),
    }


@app.get("/api/token/{address}")
def token_snapshot(address: str) -> dict:
    try:
        return _cg().snapshot(address)
    except TokenNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001 - surface upstream errors plainly
        raise HTTPException(status_code=502, detail=f"CoinGecko error: {exc}") from exc


@app.post("/api/visibility")
def visibility(req: VisibilityRequest) -> dict:
    if not settings.llm_api_key:
        raise HTTPException(
            status_code=503,
            detail="LLM_API_KEY is not configured. Set it to a TokenHarbor key "
            "(free model deepseek-v4.1-flash:free works) and restart.",
        )
    cg = _cg()
    try:
        snapshot = cg.snapshot(req.address)
    except TokenNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"CoinGecko error: {exc}") from exc

    def complete_fn(prompt: str) -> dict:
        try:
            return llm_complete(
                settings.llm_base_url,
                settings.llm_model,
                [{"role": "user", "content": prompt}],
                api_key=settings.llm_api_key,
            )
        except LLMError as exc:
            raise HTTPException(status_code=502, detail=f"LLM error: {exc}") from exc

    return run_visibility(snapshot, complete_fn, num_prompts=req.num_prompts)


@app.get("/api/wallet/{address}")
def wallet(address: str) -> dict:
    return _cg().wallet_holdings(address)


@app.get("/")
def index() -> FileResponse:
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
