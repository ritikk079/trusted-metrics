"""A small Gemini API client (standard library only) with function calling.

The key is read from the GEMINI_API_KEY environment variable. GEMINI_MODEL changes the model.
"""
import json
import os
import time
import urllib.error
import urllib.request
from types import SimpleNamespace as NS

MODEL = os.environ.get("GEMINI_MODEL") or "gemini-4-hydrogen"
URL = "https://generativelanguage.googleapis.com/v1beta/models/{}:generateContent"
DECLINED = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"}


class GeminiError(Exception):
    """The request failed. It is not an answer and must never be scored as a refusal."""


class Content(list):
    """The reply blocks, plus the model's own message so it can be sent back unchanged."""
    def __init__(self, blocks, raw):
        super().__init__(blocks)
        self.raw = raw


def to_contents(messages):
    contents, calls = [], {}
    for m in messages:
        if m["role"] == "assistant":
            contents.append(m["content"].raw)
            calls = {b.id: b for b in m["content"] if b.type == "tool_use"}
        elif isinstance(m["content"], str):
            contents.append({"role": "user", "parts": [{"text": m["content"]}]})
        else:
            parts = []
            for r in m["content"]:
                call = calls[r["tool_use_id"]]
                key = "error" if r.get("is_error") else "result"
                reply = {"name": call.name, "response": {key: r["content"]}}
                if call.sent_id:
                    reply["id"] = call.sent_id
                parts.append({"functionResponse": reply})
            contents.append({"role": "user", "parts": parts})
    return contents


def parse(data):
    candidate = (data.get("candidates") or [None])[0]
    if candidate is None:
        if data.get("promptFeedback", {}).get("blockReason"):
            return NS(stop_reason="refusal", content=[])
        raise GeminiError(f"No reply in the response: {json.dumps(data)[:300]}")
    reason = candidate.get("finishReason")
    if reason in DECLINED:
        return NS(stop_reason="refusal", content=[])
    if reason != "STOP":
        raise GeminiError(f"The reply did not finish normally: {reason}")
    raw = candidate.get("content", {})
    blocks = []
    for n, part in enumerate(raw.get("parts", [])):
        if "functionCall" in part:
            call = part["functionCall"]
            blocks.append(NS(type="tool_use", id=call.get("id") or f"call-{n}", sent_id=call.get("id"),
                             name=call["name"], input=call.get("args") or {}))
        elif "text" in part and not part.get("thought"):
            blocks.append(NS(type="text", text=part["text"]))
    used_tool = any(b.type == "tool_use" for b in blocks)
    return NS(stop_reason="tool_use" if used_tool else "end_turn", content=Content(blocks, raw))


class Client:
    def __init__(self, model=MODEL, key=None, opener=urllib.request.urlopen, sleep=time.sleep):
        self.model = model
        self.key = key or os.environ.get("GEMINI_API_KEY")
        if not self.key:
            raise GeminiError("Set the GEMINI_API_KEY environment variable first.")
        self.opener, self.sleep = opener, sleep

    def create(self, system, tools, messages):
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": to_contents(messages),
            "tools": [{"functionDeclarations": [
                {"name": t["name"], "description": t["description"],
                 "parametersJsonSchema": t["input_schema"]} for t in tools]}],
        }
        request = urllib.request.Request(
            URL.format(self.model), data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "x-goog-api-key": self.key})
        busy = False
        for wait in (10, 30, 60, 120, None):
            try:
                with self.opener(request, timeout=120) as response:
                    return parse(json.load(response))
            except urllib.error.HTTPError as e:
                if e.code == 503:  # busy: one more try a minute later, as failures seem to use the daily limit
                    wait, busy = None if busy or wait is None else 60, True
                if e.code not in (429, 500, 503) or wait is None:
                    detail = e.read().decode(errors="replace")[:500]
                    raise GeminiError(f"HTTP {e.code} from Gemini: {detail}") from None
            except (urllib.error.URLError, TimeoutError) as e:
                if wait is None:
                    raise GeminiError(f"Could not reach Gemini: {e}") from None
            self.sleep(wait)
