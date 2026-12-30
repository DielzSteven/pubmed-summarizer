"""Send one request to an AI provider and get JSON text back.

Each provider is a small function. To add another, write a function that takes
(key, model, system, user, schema) and add it to PROVIDERS at the bottom.
"""
from dataclasses import dataclass
from typing import Callable
from urllib.parse import quote

import requests

TIMEOUT = 180  # seconds; long PDFs can take a minute or two
MAX_OUTPUT = 16000


class SummaryError(RuntimeError):
    """A problem worth showing to the person using the app."""


def _post(url: str, headers: dict, body: dict) -> dict:
    try:
        response = requests.post(url, headers=headers, json=body, timeout=TIMEOUT)
    except requests.Timeout as exc:
        raise SummaryError("The AI provider took too long to answer. Please try again.") from exc
    except (requests.RequestException, UnicodeError) as exc:
        # UnicodeError: a key pasted with a stray character that cannot go in a header.
        raise SummaryError("The AI provider could not be reached. Check the key and your connection.") from exc
    if response.ok:
        try:
            return response.json()
        except ValueError as exc:
            raise SummaryError("The AI provider sent an unreadable reply. Please try again.") from exc
    raise SummaryError(_explain(response))


def _explain(response: requests.Response) -> str:
    """Turn an HTTP error into something a person can act on."""
    code = response.status_code
    if code == 401:
        return "The API key was not accepted. Check that it belongs to the provider you chose."
    if code == 402:
        return "This API account has no credit left."
    if code == 403:
        return "This API key is not allowed to use that model."
    if code == 404:
        return "The provider does not know that model name. Check the spelling."
    if code == 413:
        return "This text is too long for your account's limit. Try a shorter paper or another provider."
    if code == 429:
        return "The API account has reached its limit. Wait a minute, or check that it has credit."
    if code >= 500:
        return "The AI provider is having trouble right now. Please try again shortly."
    try:
        error = response.json().get("error", {})
        detail = error.get("message", "") if isinstance(error, dict) else str(error)
    except (ValueError, AttributeError):
        detail = ""
    if "api key" in detail.lower() and "valid" in detail.lower():  # Google answers 400, not 401
        return "The API key was not accepted. Check that it belongs to the provider you chose."
    return f"The AI provider refused the request ({code}). {detail[:300]}".strip()


def _finished(ok: bool, reason: object) -> None:
    if ok:
        return
    if reason == "refusal":
        raise SummaryError("The AI declined to summarize this text.")
    if reason in ("max_tokens", "MAX_TOKENS", "length", "max_output_tokens", "model_context_window_exceeded"):
        raise SummaryError("The AI ran out of room before finishing. Try a shorter paper.")
    raise SummaryError(f"The AI did not finish the summary ({reason}).")


def ask_anthropic(key: str, model: str, system: str, user: str, schema: dict) -> str:
    reply = _post(
        "https://api.anthropic.com/v1/messages",
        {"Authorization": f"Bearer {key}", "anthropic-version": "2026-10-21"},
        {"model": model, "max_tokens": MAX_OUTPUT, "system": system,
         "messages": [{"role": "user", "content": user}],
         "output_config": {"format": {"type": "json_schema", "schema": schema}}},
    )
    _finished(reply.get("stop_reason") == "end_turn", reply.get("stop_reason"))
    return "".join(b.get("text", "") for b in reply.get("content", []) if b.get("type") == "text")


def ask_openai(key: str, model: str, system: str, user: str, schema: dict) -> str:
    reply = _post(
        "https://api.openai.com/v1/responses",
        {"Authorization": f"Bearer {key}"},
        {"model": model, "max_output_tokens": MAX_OUTPUT, "store": False,
         "input": [{"role": "system", "content": system}, {"role": "user", "content": user}],
         "text": {"format": {"type": "json_schema", "name": "paper_summary",
                             "schema": schema, "strict": True}}},
    )
    _finished(reply.get("status") == "completed",
              (reply.get("incomplete_details") or {}).get("reason") or reply.get("status"))
    parts = [part for item in reply.get("output", []) if item.get("type") == "message"
             for part in item.get("content", [])]
    _finished(not any(part.get("type") == "refusal" for part in parts), "refusal")
    return "".join(part.get("text", "") for part in parts if part.get("type") == "output_text")


def ask_groq(key: str, model: str, system: str, user: str, schema: dict) -> str:
    reply = _post(
        "https://api.groq.com/openai/v1/chat/completions",
        {"Authorization": f"Bearer {key}"},
        # Groq's free plan counts this limit against a small per-minute allowance, so keep it low.
        {"model": model, "max_completion_tokens": 4000,
         "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
         "response_format": {"type": "json_schema", "json_schema": {
             "name": "paper_summary", "schema": schema, "strict": True}}},
    )
    choice = (reply.get("choices") or [{}])[0]
    _finished(choice.get("finish_reason") == "stop", choice.get("finish_reason"))
    return (choice.get("message") or {}).get("content") or ""


def ask_gemini(key: str, model: str, system: str, user: str, schema: dict) -> str:
    reply = _post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{quote(model, safe='')}:generateContent",
        {"x-goog-api-key": key},
        {"systemInstruction": {"parts": [{"text": system}]},
         "contents": [{"role": "user", "parts": [{"text": user}]}],
         "generationConfig": {"maxOutputTokens": MAX_OUTPUT, "responseFormat": {
             "text": {"mimeType": "application/json", "schema": schema}}}},
    )
    _finished(not (reply.get("promptFeedback") or {}).get("blockReason"), "refusal")
    choice = (reply.get("candidates") or [{}])[0]
    reason = choice.get("finishReason")
    blocked = reason in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII")
    _finished(reason == "STOP", "refusal" if blocked else reason)
    parts = (choice.get("content") or {}).get("parts", [])
    return "".join(part.get("text", "") for part in parts if not part.get("thought"))


@dataclass(frozen=True)
class Provider:
    default_model: str
    key_page: str
    ask: Callable[[str, str, str, str, dict], str]
    note: str = ""


PROVIDERS = {
    "Google Gemini": Provider("gemini-3.8-flash", "https://aistudio.google.com/apikey", ask_gemini,
                              "Has a free plan. On it, Google may use what you send, so stick to published papers."),
    "Anthropic": Provider("claude-opus-5-6", "https://platform.claude.com/settings/keys", ask_anthropic),
    "OpenAI": Provider("gpt-6.1-terra", "https://platform.openai.com/api-keys", ask_openai),
    "Groq": Provider("openai/gpt-oss-120b", "https://console.groq.com/keys", ask_groq),
}
