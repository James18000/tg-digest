"""
Minimal client for ILMU (YTL AI Labs, Malaysia) through its OpenAI-compatible Chat Completions API.
Docs: https://docs.ilmu.ai  (base URL https://api.ilmu.ai/v1, keys start with "sk-")

The reply is streamed, because ILMU ends non-streaming requests after about 110 seconds.
"""

from __future__ import annotations

import base64
import json

import aiohttp

DEFAULT_BASE_URL = "https://api.ilmu.ai/v1"


class IlmuError(Exception):
    """An error reply from ILMU. `code` is the HTTP status (503 for network problems),
    `error_code` the value of ILMU's x-ilmu-error-code header, e.g. "rate_limit.exceeded"."""

    def __init__(self, code: int, message: str, error_code: str = "", retry_after: float | None = None):
        super().__init__(f"{code} {error_code} {message}".strip())
        self.code, self.message, self.error_code, self.retry_after = code, message, error_code, retry_after


def inline_refs(schema: dict) -> dict:
    """Pydantic puts nested models under $defs and points to them with $ref; inline them."""
    defs = schema.get("$defs", {})

    def walk(node):
        if isinstance(node, dict):
            if "$ref" in node:
                return walk(defs[node["$ref"].split("/")[-1]])
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title")}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


class IlmuClient:
    name = "ILMU"

    def __init__(self, api_key: str, base_url: str = "", timeout: float = 240):
        self.api_key = api_key
        self.base_url = (base_url or DEFAULT_BASE_URL).rstrip("/")
        self.timeout = aiohttp.ClientTimeout(total=timeout, sock_read=120)

    async def complete(self, model: str, system: str, user: str, schema: dict | None = None,
                       max_tokens: int = 32000, images: list[bytes] | None = None) -> str:
        """Send one chat request and return the reply text. JSON mode is used when `schema` is given:
        a JSON schema for ilmu-* models, plain JSON mode for the GLM models (which only document that).
        `images` (JPEG bytes) are attached after the text, in order."""
        content: str | list = user
        if images:
            content = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(b).decode()}}
                for b in images]
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
            "max_tokens": max_tokens,
            "temperature": 0.3,
            "stream": True,
        }
        if schema is not None:
            if model.startswith("ilmu-glm"):
                body["response_format"] = {"type": "json_object"}
            else:
                body["response_format"] = {"type": "json_schema",
                                           "json_schema": {"name": "digest", "schema": inline_refs(schema)}}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            async with aiohttp.ClientSession(timeout=self.timeout) as http:
                async with http.post(f"{self.base_url}/chat/completions", json=body, headers=headers) as r:
                    if r.status != 200:
                        raise await self._error(r)
                    return await self._read_stream(r)
        except IlmuError:
            raise
        except (aiohttp.ClientError, TimeoutError) as e:   # network trouble or no reply in time
            raise IlmuError(503, f"couldn't reach ILMU ({type(e).__name__})", "network") from e

    @staticmethod
    async def _error(r: aiohttp.ClientResponse) -> IlmuError:
        text = await r.text()
        message = text[:300]
        try:
            err = json.loads(text).get("error", {})
            message = (err.get("message") if isinstance(err, dict) else str(err)) or message
        except (ValueError, AttributeError):
            pass
        retry = r.headers.get("Retry-After")
        try:
            retry_after = float(retry) if retry else None
        except ValueError:
            retry_after = None
        return IlmuError(r.status, message, r.headers.get("x-ilmu-error-code", ""), retry_after)

    @staticmethod
    async def _read_stream(r: aiohttp.ClientResponse) -> str:
        if "text/event-stream" not in r.headers.get("Content-Type", ""):   # a plain JSON reply after all
            data = await r.json(content_type=None)
            return ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
        parts, finish = [], None
        async for raw in r.content:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            try:
                chunk = json.loads(data)
            except ValueError:
                continue
            if chunk.get("error"):
                e = chunk["error"]
                raise IlmuError(503, e.get("message", str(e)) if isinstance(e, dict) else str(e), "stream")
            for choice in chunk.get("choices") or []:
                parts.append((choice.get("delta") or {}).get("content") or "")
                finish = choice.get("finish_reason") or finish
        if finish == "length":
            raise IlmuError(413, "the reply was cut off because it got too long", "length")
        return "".join(parts)
