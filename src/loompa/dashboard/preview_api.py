"""The panel's Testar menu (ADR-0047): the product on localhost from the main checkout or from a
delivery waiting for the founder, and the staging link. Starting a server calls no model."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException

from loompa.previews import PreviewError, Previews


def register(app: FastAPI, hub: Any) -> None:
    @app.get("/api/factories/{slug}/preview")
    def preview_state(slug: str) -> dict[str, Any]:
        return Previews(hub.get(slug).ctx).overview()

    @app.post("/api/factories/{slug}/preview/{target}")
    async def preview_start(slug: str, target: str) -> dict[str, Any]:
        try:
            return await Previews(hub.get(slug).ctx).start(target)
        except PreviewError as exc:
            raise HTTPException(409, str(exc)) from None
        except KeyError:
            raise HTTPException(404, "história não encontrada") from None

    @app.delete("/api/factories/{slug}/preview/{target}")
    def preview_stop(slug: str, target: str) -> dict[str, Any]:
        return {"stopped": Previews(hub.get(slug).ctx).stop(target)}
