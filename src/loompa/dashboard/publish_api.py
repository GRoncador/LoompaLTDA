"""The panel's publishing endpoints (plan Phase 18, ADR-0044): the state of a published product
and the guided founder steps. A pasted value goes straight to the secrets file or the config;
it is never echoed back, logged or sent to a model."""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from loompa import product_env
from loompa.publishing import Publisher, PublishError


class ValueBody(BaseModel):
    value: str


def register(app: FastAPI, hub: Any) -> None:
    @app.get("/api/factories/{slug}/publish")
    def publish_state(slug: str) -> dict[str, Any]:
        return Publisher(hub.get(slug).ctx).overview()

    @app.post("/api/factories/{slug}/publish/steps/{key}/value")
    def publish_value(slug: str, key: str, body: ValueBody) -> dict[str, Any]:
        if key.startswith(product_env.REF_KEY):  # a key the product reads (plan 27.3.3)
            try:
                product_env.save_value(hub.get(slug).ctx, key, body.value)
            except KeyError:
                raise HTTPException(400, "passo desconhecido") from None
            return {"saved": True}
        pub = Publisher(hub.get(slug).ctx)
        try:
            pub.save_value(key, body.value)
        except (PublishError, KeyError) as exc:
            raise HTTPException(400, str(exc) or "passo desconhecido") from None
        return {"saved": True}

    @app.post("/api/factories/{slug}/publish/steps/{key}/verify")
    async def publish_verify(slug: str, key: str) -> dict[str, Any]:
        if key.startswith(product_env.REF_KEY):
            try:
                ok, missing = product_env.verify_step(hub.get(slug).ctx, key)
            except KeyError:
                raise HTTPException(400, "passo desconhecido") from None
            return {"ok": ok, "missing": missing}
        pub = Publisher(hub.get(slug).ctx)
        try:
            check = await asyncio.to_thread(pub.verify_step, key)
        except (PublishError, KeyError) as exc:
            raise HTTPException(400, str(exc) or "passo desconhecido") from None
        return {"ok": check.ok, "missing": check.missing}
