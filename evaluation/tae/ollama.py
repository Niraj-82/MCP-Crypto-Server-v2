"""Loopback-only Ollama access. No pulling, server startup or credential handling."""

import asyncio
import json
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx

from .oracle import Record
from .schema import digest

TARGETS = ("qwen3:4b", "llama3.2:3b")
OPTIONS = {"temperature": 0, "seed": 42, "num_ctx": 4096, "num_predict": 384, "num_thread": 4}
MAX_BYTES = 262144


def _unique(pairs: list[tuple[str, Any]]) -> Record:
    data: Record = {}
    for key, value in pairs:
        if key in data:
            raise ValueError("duplicate_key")
        data[key] = value
    return data


def decode(raw: bytes) -> Record:
    if len(raw) > MAX_BYTES:
        raise ValueError("response_too_large")

    def reject(value: str) -> None:
        raise ValueError("nonfinite")

    data = json.loads(raw, object_pairs_hook=_unique, parse_constant=reject)
    if not isinstance(data, dict):
        raise ValueError("invalid_object")
    return data


class Ollama:
    def __init__(self, http: httpx.AsyncClient, model: str):
        if model not in TARGETS:
            raise ValueError("unsupported_model")
        self.http = http
        self.model = model

    async def request(self, path: str, body: Record | None = None) -> Record:
        async with self.http.stream(
            "POST" if body is not None else "GET", path, json=body
        ) as response:
            response.raise_for_status()
            raw = bytearray()
            async for chunk in response.aiter_bytes(8192):
                if len(raw) + len(chunk) > MAX_BYTES:
                    raise ValueError("response_too_large")
                raw.extend(chunk)
            return decode(bytes(raw))

    async def identity(self) -> Record:
        runtime = (await self.request("/api/version"))["version"]
        tags = (await self.request("/api/tags"))["models"]
        tag = next((r for r in tags if r["name"] == self.model), None)
        if tag is None:
            raise ValueError("model_unavailable")
        detail = await self.request("/api/show", {"model": self.model})
        if "tools" not in detail.get("capabilities", []) or not detail.get("license"):
            raise ValueError("missing_capability_or_license")
        if not re.fullmatch("[0-9a-f]{64}", tag["digest"]):
            raise ValueError("invalid_digest")
        return {
            "model": self.model,
            "digest": tag["digest"],
            "version": runtime,
            "quantization": detail["details"]["quantization_level"],
            "bytes": tag["size"],
            "license_hash": digest(detail["license"]),
            "options": OPTIONS,
            "thinking": False,
            "keep_alive": "5m",
        }

    async def loaded(self) -> list[Record]:
        models = (await self.request("/api/ps"))["models"]
        return [
            {key: row.get(key) for key in ("name", "size", "size_vram", "context_length")}
            for row in models
        ]

    async def chat(self, messages: list[Record], tools: list[Record]) -> Record:
        payload = {
            "model": self.model,
            "messages": messages,
            "tools": tools,
            "stream": False,
            "options": OPTIONS,
            "keep_alive": "5m",
            "think": False,
        }
        if len(json.dumps(payload).encode()) > 65536:
            raise ValueError("input_too_large")
        reply = await self.request("/api/chat", payload)
        if not reply.get("done") or reply.get("done_reason") == "length":
            raise ValueError("truncated")
        message = reply["message"]
        # Never return a reasoning field to the caller or replay it to the model.
        return {"content": message.get("content", ""), "tool_calls": message.get("tool_calls", [])}

    async def unload(self) -> None:
        async with asyncio.timeout(20):
            await self.request(
                "/api/generate", {"model": self.model, "keep_alive": 0, "stream": False}
            )
            if any(m["name"] == self.model for m in await self.loaded()):
                raise RuntimeError("unload_failed")


@asynccontextmanager
async def local(model: str) -> AsyncIterator[Ollama]:
    async with httpx.AsyncClient(
        base_url="http://127.0.0.1:11434", trust_env=False, follow_redirects=False, timeout=90
    ) as client:
        yield Ollama(client, model)
