"""Find OpenRouter's free models and call them.

Free models come and go, so the list is fetched on every run from
OpenRouter's public models endpoint (no key needed) rather than kept in
code. A model counts as free when its id ends in ":free" or its prompt and
completion prices are both zero.

Chat requests use OpenRouter's OpenAI-compatible endpoint and need an API
key. Free accounts get 50 requests a day, and failed requests count, so
`Client` stops at a fixed request budget.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from typing import Any

MODELS_URL = "https://openrouter.ai/api/v1/models"
CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"
MAX_OUTPUT_TOKENS = 600
"""Paragraphs are under 150 words; this leaves room for models that think aloud first."""


class ModelError(RuntimeError):
    """Raised when a model request fails or returns nothing usable."""


class BudgetExhaustedError(ModelError):
    """Raised when the run's request budget is used up."""


def is_free(model: dict[str, Any]) -> bool:
    """Check whether a model from the models list costs nothing.

    Args:
        model: One item of the endpoint's "data" list.

    Returns:
        True for free models.

    Examples:
        >>> is_free({"id": "x/y:free", "pricing": {"prompt": "0.0001"}})
        True
        >>> is_free({"id": "x/y", "pricing": {"prompt": "0", "completion": "0"}})
        True
    """
    if str(model.get("id", "")).endswith(":free"):
        return True
    pricing = model.get("pricing") or {}
    try:
        return all(float(pricing.get(k, "1")) == 0 for k in ("prompt", "completion"))
    except (TypeError, ValueError):
        return False


def _outputs_text(model: dict[str, Any]) -> bool:
    """True unless the model says it outputs no text (image models, for example)."""
    outputs = (model.get("architecture") or {}).get("output_modalities")
    return not outputs or "text" in outputs


def choose_free_models(models: list[dict[str, Any]], preferred: tuple[str, ...], min_context: int) -> list[str]:
    """Order the free text models to try.

    Args:
        models: The endpoint's "data" list.
        preferred: Ids to put first, in this order, when free.
        min_context: Smallest context window to accept.

    Returns:
        Model ids: preferred ones first, then the rest by context window,
        largest first, then newest.
    """
    usable = [
        m
        for m in models
        if is_free(m) and _outputs_text(m) and int(m.get("context_length") or 0) >= min_context and m.get("id")
    ]
    ids = {m["id"] for m in usable}
    first = [m for m in preferred if m in ids]
    rest = sorted(
        (m for m in usable if m["id"] not in first),
        key=lambda m: (int(m.get("context_length") or 0), int(m.get("created") or 0)),
        reverse=True,
    )
    return first + [m["id"] for m in rest]


def _post_json(url: str, body: dict, headers: dict[str, str], timeout: float) -> dict:
    """POST JSON and decode the JSON reply."""
    request = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json", **headers}
    )
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def fetch_models(timeout: float = 30) -> list[dict[str, Any]]:
    """Download OpenRouter's model list.

    Args:
        timeout: Seconds to wait.

    Returns:
        The "data" list.
    """
    with urllib.request.urlopen(MODELS_URL, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8")).get("data", [])


@dataclass
class Client:
    """Sends chat requests within a fixed budget.

    Attributes:
        api_key: OpenRouter API key.
        site_url: Sent as HTTP-Referer, which OpenRouter uses to attribute apps.
        app_name: Sent as X-Title.
        max_requests: Requests allowed this run.
        timeout: Seconds per request.
        temperature: Sampling temperature.
        requests_made: Requests sent so far.
        log: One line per request, for the draft's notes.
    """

    api_key: str
    site_url: str
    app_name: str
    max_requests: int = 30
    timeout: float = 90
    temperature: float = 0.3
    requests_made: int = 0
    log: list[str] = field(default_factory=list)

    def chat(self, model: str, system: str, user: str) -> str:
        """Ask one model for a reply.

        Args:
            model: Model id.
            system: System prompt.
            user: User prompt.

        Returns:
            The reply text.

        Raises:
            BudgetExhaustedError: If the request budget is used up.
            ModelError: If the request fails or the reply is empty.
        """
        if self.requests_made >= self.max_requests:
            raise BudgetExhaustedError(f"Request budget of {self.max_requests} used up.")
        self.requests_made += 1
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": self.temperature,
            "max_tokens": MAX_OUTPUT_TOKENS,
        }
        headers = {"Authorization": f"Bearer {self.api_key}", "HTTP-Referer": self.site_url, "X-Title": self.app_name}
        try:
            reply = _post_json(CHAT_URL, body, headers, self.timeout)
        except urllib.error.HTTPError as e:
            self.log.append(f"{model}: HTTP {e.code}")
            raise ModelError(f"{model}: HTTP {e.code}") from e
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            self.log.append(f"{model}: {type(e).__name__}")
            raise ModelError(f"{model}: {e}") from e
        return self._content(model, reply)

    def _content(self, model: str, reply: dict) -> str:
        """Pull the text out of a chat reply, or raise ModelError."""
        if "error" in reply:
            message = (reply["error"] or {}).get("message", "error")
            self.log.append(f"{model}: {message}")
            raise ModelError(f"{model}: {message}")
        try:
            content = reply["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            self.log.append(f"{model}: unexpected reply")
            raise ModelError(f"{model}: unexpected reply") from e
        if not content.strip():
            self.log.append(f"{model}: empty reply")
            raise ModelError(f"{model}: empty reply")
        self.log.append(f"{model}: ok")
        return content.strip()
