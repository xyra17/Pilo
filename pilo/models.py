"""Model transport. The cloud adapter is opt-in and never used as a fallback."""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

from .store import Settings, check

OLLAMA = "http://127.0.0.1:11434"
DEFAULT = os.getenv("PILO_MODEL", "qwen3:14b")
CLOUD_MODEL = os.getenv("PILO_CLOUD_MODEL", "").strip()
CLOUD_URL = os.getenv("PILO_CLOUD_BASE_URL", "").rstrip("/")
CLOUD_KEY = os.getenv("PILO_CLOUD_KEY", "")
CLOUD_ID = f"cloud:{CLOUD_MODEL}" if CLOUD_MODEL else ""


def cloud_available():
    target = urlsplit(CLOUD_URL)
    return bool(
        CLOUD_MODEL
        and CLOUD_KEY
        and target.scheme == "https"
        and target.hostname
        and not target.username
        and not target.password
        and not target.query
        and not target.fragment
    )


async def catalog(settings: Settings):
    names = []
    try:
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            data = (await client.get(OLLAMA + "/api/tags")).raise_for_status().json()
            names = [x["name"] for x in data["models"] if "embed" not in x["name"].lower()]
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        pass
    if settings.cloud and cloud_available():
        names.append(CLOUD_ID)
    current = settings.model or DEFAULT
    return {
        "ready": current in names,
        "model": current,
        "models": names,
        "cloud_available": cloud_available(),
        "cloud_host": urlsplit(CLOUD_URL).hostname if cloud_available() else "",
        "default": DEFAULT,
        "version": "2.3",
    }


def pick(settings, private=False, requested=None):
    model = requested or settings.model or DEFAULT
    if model.startswith("cloud:"):
        check(not private, "临时对话只使用本机模型", 403)
        check(
            model == CLOUD_ID and settings.cloud and cloud_available(),
            "请先在设置中启用已配置的云端模型",
            403,
        )
    return model


def billing(inp, out):
    try:
        price = (
            inp * float(os.environ["PILO_CLOUD_INPUT_USD"])
            + out * float(os.environ["PILO_CLOUD_OUTPUT_USD"])
        ) / 1e6
        if math.isfinite(price) and price >= 0:
            return round(price, 8)
    except (KeyError, ValueError):
        pass
    return None


@dataclass
class Stats:
    input: int = 0
    output: int = 0
    cost: float | None = 0


async def completion(dialog, model, cfg, stats):
    cloud = model.startswith("cloud:")
    if cloud:
        check(model == CLOUD_ID and cfg.cloud and cloud_available(), "云端模型未授权", 403)
        url = CLOUD_URL + "/chat/completions"
        headers = {"Authorization": "Bearer " + CLOUD_KEY}
        body = {
            "model": CLOUD_MODEL,
            "messages": dialog,
            "stream": True,
            "stream_options": {"include_usage": True},
            "temperature": cfg.temperature,
            "max_tokens": cfg.max_tokens,
        }
        stats.cost = None
    else:
        url = OLLAMA + "/api/chat"
        headers = {}
        body = {
            "model": model,
            "messages": dialog,
            "stream": True,
            "think": False,
            "options": {"temperature": cfg.temperature, "num_ctx": 16384, "num_predict": cfg.max_tokens},
        }
    finished = False
    async with (
        httpx.AsyncClient(timeout=httpx.Timeout(180, connect=6), trust_env=False) as client,
        client.stream("POST", url, json=body, headers=headers) as res,
    ):
        res.raise_for_status()
        async for line in res.aiter_lines():
            if not line.strip() or (cloud and not line.startswith("data:")):
                continue
            if cloud:
                line = line[5:].lstrip()
                if line == "[DONE]":
                    finished = True
                    break
            event = json.loads(line)
            if event.get("error"):
                raise ValueError("model error")
            if cloud:
                choices = event.get("choices") or []
                piece = (choices[0].get("delta") or {}).get("content") if choices else ""
                if use := event.get("usage"):
                    stats.input = use.get("prompt_tokens", 0)
                    stats.output = use.get("completion_tokens", 0)
                    stats.cost = billing(stats.input, stats.output)
                if choices and choices[0].get("finish_reason"):
                    finished = True
            else:
                piece = event.get("message", {}).get("content")
                if event.get("done"):
                    stats.input = event.get("prompt_eval_count", 0)
                    stats.output = event.get("eval_count", 0)
                    finished = True
            if piece:
                yield piece
    if not finished:
        raise ValueError("incomplete response")


async def answer(dialog, cfg=None, model=None):
    cfg = cfg or Settings()
    value = "".join([part async for part in completion(dialog, model or DEFAULT, cfg, Stats())]).strip()
    if not value:
        raise ValueError("empty")
    return value
