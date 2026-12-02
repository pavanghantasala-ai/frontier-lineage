import hashlib
import json
import os
import random
import re
import time
from dataclasses import dataclass

import httpx

from .paths import MODELS


class ProviderError(RuntimeError):
    pass


@dataclass
class Chat:
    text: str
    tool_calls: list  # [{"id", "name", "arguments": dict}]
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float


@dataclass
class Completion:
    text: str
    input_tokens: int
    output_tokens: int
    latency_ms: float
    cost_usd: float


class Model:
    def __init__(self, spec):
        self.spec = spec
        self.id = spec["id"]
        self.provider = spec["provider"]
        self.model = spec["model"]
        self.price_in = spec.get("price_in", 0.0)
        self.price_out = spec.get("price_out", 0.0)

    @property
    def is_mock(self):
        return self.provider == "mock"

    @property
    def fingerprint(self):
        """Identity of the deployment answering, so cached scores never cross endpoints."""
        return f"{self.provider}:{self.model}:{getattr(self, 'base_url', '')}"

    def cost(self, tin, tout):
        return (tin * self.price_in + tout * self.price_out) / 1_000_000

    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        raise NotImplementedError

    def chat(self, messages, tools=None, temperature=0.0, max_tokens=600, seed_key=""):
        """messages: [{"role": "system"|"user"|"assistant"|"tool", "content", "tool_calls"?, "tool_call_id"?}]"""
        raise NotImplementedError

    def info(self):
        return {"id": self.id, "provider": self.provider, "model": self.model, "mock": self.is_mock}


def _post(url, headers, body, tries=4, timeout=120):
    for attempt in range(tries):
        try:
            r = httpx.post(url, headers=headers, json=body, timeout=timeout)
            if r.status_code in (429, 500, 502, 503, 529) and attempt < tries - 1:
                time.sleep(2 ** attempt * 2)
                continue
            if r.status_code >= 400:
                raise ProviderError(f"{r.status_code}: {r.text[:300]}")
            return r.json()
        except httpx.TransportError:
            if attempt == tries - 1:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("unreachable")


def _openai_messages(messages):
    out = []
    for m in messages:
        if m["role"] == "assistant" and m.get("tool_calls"):
            out.append({"role": "assistant", "content": m.get("content") or None, "tool_calls": [
                {"id": c["id"], "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                for c in m["tool_calls"]]})
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m.get("content") or ""})
    return out


def _openai_chat(data, model, t0):
    msg = data["choices"][0]["message"]
    calls = []
    for i, c in enumerate(msg.get("tool_calls") or []):
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except json.JSONDecodeError:
            args = {"_unparsed": c["function"].get("arguments")}
        calls.append({"id": c.get("id") or f"call_{i}", "name": c["function"]["name"], "arguments": args if isinstance(args, dict) else {}})
    u = data.get("usage") or {}
    tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
    return Chat(msg.get("content") or "", calls, tin, tout, (time.time() - t0) * 1000, model.cost(tin, tout))


def _openai_tools(tools):
    return [{"type": "function", "function": t} for t in tools] if tools else None


class AnthropicModel(Model):
    def chat(self, messages, tools=None, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        out = []
        for m in messages:
            if m["role"] == "system":
                continue
            if m["role"] == "tool":
                block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
                if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                    out[-1]["content"].append(block)
                else:
                    out.append({"role": "user", "content": [block]})
            elif m["role"] == "assistant":
                blocks = ([{"type": "text", "text": m["content"]}] if m.get("content") else []) + [
                    {"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]} for c in m.get("tool_calls") or []]
                out.append({"role": "assistant", "content": blocks or [{"type": "text", "text": "..."}]})
            else:
                out.append({"role": "user", "content": m["content"]})
        body = {"model": self.model, "max_tokens": max_tokens, "temperature": temperature, "system": system, "messages": out}
        if tools:
            body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]} for t in tools]
        data = _post("https://api.anthropic.com/v1/messages",
                     {"x-api-key": os.environ[self.spec["env"]], "anthropic-version": "2023-06-01"}, body)
        text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
        calls = [{"id": b["id"], "name": b["name"], "arguments": b.get("input") or {}} for b in data["content"] if b.get("type") == "tool_use"]
        u = data["usage"]
        return Chat(text, calls, u["input_tokens"], u["output_tokens"], (time.time() - t0) * 1000, self.cost(u["input_tokens"], u["output_tokens"]))

    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        data = _post(
            "https://api.anthropic.com/v1/messages",
            {"x-api-key": os.environ[self.spec["env"]], "anthropic-version": "2023-06-01"},
            {"model": self.model, "max_tokens": max_tokens, "temperature": temperature, "system": system,
             "messages": [{"role": "user", "content": user}]},
        )
        text = "".join(b.get("text", "") for b in data["content"] if b.get("type") == "text")
        u = data["usage"]
        return Completion(text, u["input_tokens"], u["output_tokens"], (time.time() - t0) * 1000, self.cost(u["input_tokens"], u["output_tokens"]))


class OpenAIModel(Model):
    def chat(self, messages, tools=None, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        body = {"model": self.model, "temperature": temperature, "max_completion_tokens": max_tokens,
                "messages": _openai_messages(messages)}
        if tools:
            body["tools"] = _openai_tools(tools)
        data = _post("https://api.openai.com/v1/chat/completions", {"Authorization": f"Bearer {os.environ[self.spec['env']]}"}, body)
        return _openai_chat(data, self, t0)

    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        data = _post(
            "https://api.openai.com/v1/chat/completions",
            {"Authorization": f"Bearer {os.environ[self.spec['env']]}"},
            {"model": self.model, "temperature": temperature, "max_completion_tokens": max_tokens,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        )
        u = data["usage"]
        return Completion(data["choices"][0]["message"]["content"] or "", u["prompt_tokens"], u["completion_tokens"],
                          (time.time() - t0) * 1000, self.cost(u["prompt_tokens"], u["completion_tokens"]))


class OpenAICompatModel(Model):
    """Any OpenAI-compatible chat endpoint: Ollama, vLLM, Groq, Together, OpenRouter."""

    @property
    def base_url(self):
        return os.environ.get(self.spec.get("base_url_env", ""), self.spec["base_url"]).rstrip("/")

    def headers(self):
        key = os.environ.get(self.spec.get("env", ""), "")
        return {"Authorization": f"Bearer {key}"} if key else {}

    def reachable(self):
        if self.spec.get("env"):
            return bool(os.environ.get(self.spec["env"]))
        try:
            r = httpx.get(f"{self.base_url}/models", headers=self.headers(), timeout=1.5)
            return r.status_code == 200 and any(m.get("id") == self.model for m in r.json().get("data", []))
        except Exception:
            return False

    def chat(self, messages, tools=None, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        body = {"model": self.model, "temperature": temperature, "max_tokens": max_tokens, "messages": _openai_messages(messages)}
        if tools:
            body["tools"] = _openai_tools(tools)
        data = _post(f"{self.base_url}/chat/completions", self.headers(), body, timeout=self.spec.get("timeout", 120))
        return _openai_chat(data, self, t0)

    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        data = _post(
            f"{self.base_url}/chat/completions", self.headers(),
            {"model": self.model, "temperature": temperature, "max_tokens": max_tokens,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
            timeout=self.spec.get("timeout", 120),
        )
        u = data.get("usage") or {}
        tin, tout = u.get("prompt_tokens", 0), u.get("completion_tokens", 0)
        return Completion(data["choices"][0]["message"]["content"] or "", tin, tout, (time.time() - t0) * 1000,
                          self.cost(tin, tout))


class GeminiModel(Model):
    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        t0 = time.time()
        data = _post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
            {"x-goog-api-key": os.environ[self.spec["env"]]},
            {"systemInstruction": {"parts": [{"text": system}]},
             "contents": [{"role": "user", "parts": [{"text": user}]}],
             "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}},
        )
        parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
        u = data.get("usageMetadata", {})
        tin, tout = u.get("promptTokenCount", 0), u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)
        return Completion(text, tin, tout, (time.time() - t0) * 1000, self.cost(tin, tout))


from .mock_agent import MockModel  # noqa: E402


def load_specs():
    return json.loads(MODELS.read_text())["models"]


def make_model(spec):
    cls = {"anthropic": AnthropicModel, "openai": OpenAIModel, "gemini": GeminiModel, "openai_compat": OpenAICompatModel,
           "mock": MockModel}[spec["provider"]]
    return cls(spec)


def available_models():
    out = []
    for spec in load_specs():
        if spec["provider"] == "mock":
            out.append(make_model(spec))
        elif spec["provider"] == "openai_compat":
            m = make_model(spec)
            if m.reachable():
                out.append(m)
        elif os.environ.get(spec.get("env", "")):
            out.append(make_model(spec))
    return out


def get_models(ids):
    by_id = {m.id: m for m in available_models()}
    missing = [i for i in ids if i not in by_id]
    if missing:
        raise ValueError(f"models not available (missing API key?): {missing}")
    return [by_id[i] for i in ids]


def default_eval_models():
    real = [m for m in available_models() if not m.is_mock]
    return real if real else [m for m in available_models() if m.is_mock]


def healthy(models, log=print):
    """Drop real models whose API call fails (bad key, no credit) so they don't skew verdicts."""
    ok = []
    for m in models:
        if m.is_mock:
            ok.append(m)
            continue
        try:
            m.complete("Reply with OK.", "OK?", 0.0, 50)
            ok.append(m)
        except Exception as e:
            log(f"models: {m.id} unavailable, skipping it: {str(e)[:160]}")
    return ok


def get_model(model_id):
    spec = next((s for s in load_specs() if s["id"] == model_id), None)
    if spec is None:
        raise KeyError(model_id)
    if spec["provider"] not in ("mock", "openai_compat") and not os.environ.get(spec.get("env", "")):
        raise RuntimeError(f"{model_id}: {spec.get('env')} is not set")
    return make_model(spec)
