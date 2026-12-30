"""The three AI providers, tested with replies in the shape their documentation gives."""
import json
import sys
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).parents[1]))
import providers
import summarize
from test_core import make_summary

GOOD = make_summary().model_dump_json()
WRAP = {
    "Anthropic": lambda text: {"stop_reason": "end_turn", "content": [
        {"type": "thinking", "thinking": "..."}, {"type": "text", "text": text}]},
    "OpenAI": lambda text: {"status": "completed", "incomplete_details": None, "output": [
        {"type": "reasoning", "summary": []},
        {"type": "message", "content": [{"type": "output_text", "text": text}]}]},
    "Google Gemini": lambda text: {"candidates": [{"finishReason": "STOP", "content": {"parts": [
        {"thought": True, "text": "..."}, {"text": text}]}}]},
    "Groq": lambda text: {"choices": [{"finish_reason": "stop", "message": {"content": text}}]},
}
CUT_SHORT = {
    "Anthropic": {"stop_reason": "max_tokens", "content": []},
    "OpenAI": {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []},
    "Google Gemini": {"candidates": [{"finishReason": "MAX_TOKENS"}]},
    "Groq": {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]},
}
REFUSED = {
    "Google Gemini": {"promptFeedback": {"blockReason": "SAFETY"}},
    "Anthropic": {"stop_reason": "refusal", "content": []},
    "OpenAI": {"status": "completed", "output": [
        {"type": "message", "content": [{"type": "refusal", "refusal": "No."}]}]},
}


@pytest.fixture
def web(monkeypatch):
    """Answer requests from a list and keep what was sent."""
    class Web:
        replies, sent = [], []
    web = Web()
    web.replies, web.sent = [], []

    def post(url, headers, json, timeout):
        web.sent.append((url, headers, json))
        status, body = web.replies.pop(0)
        response = requests.Response()
        response.status_code = status
        response._content = body if isinstance(body, bytes) else globals()["json"].dumps(body).encode()
        return response
    monkeypatch.setattr(providers.requests, "post", post)
    return web


def run(provider):
    return summarize.summarize_with_ai("Paper text", provider, "my-key", "some-model")


@pytest.mark.parametrize("name", providers.PROVIDERS)
def test_summary_comes_back(web, name):
    web.replies = [(200, WRAP[name](GOOD))]
    assert run(name).metrics[0].value == "80%"
    url, headers, body = web.sent[0]
    if name == "Google Gemini":
        assert url.endswith("/models/some-model:generateContent") and headers == {"x-goog-api-key": "my-key"}
    else:
        assert headers["Authorization"] == "Bearer my-key" and body["model"] == "some-model"
    assert "Paper text" in json.dumps(body)
    assert "additionalProperties" in json.dumps(body)


@pytest.mark.parametrize("name", providers.PROVIDERS)
def test_cut_short(web, name):
    web.replies = [(200, CUT_SHORT[name])]
    with pytest.raises(summarize.SummaryError, match="ran out of room"):
        run(name)


@pytest.mark.parametrize("name", REFUSED)
def test_refused(web, name):
    web.replies = [(200, REFUSED[name])]
    with pytest.raises(summarize.SummaryError, match="declined"):
        run(name)


@pytest.mark.parametrize("status,words", [
    (401, "not accepted"), (404, "model name"), (413, "too long"), (429, "limit"), (503, "trouble")])
def test_errors_are_plain_and_never_show_the_key(web, status, words):
    web.replies = [(status, {"error": {"message": "bad my-key"}})]
    with pytest.raises(summarize.SummaryError, match=words) as error:
        run("Anthropic")
    assert "my-key" not in str(error.value)


def test_other_errors_repeat_the_providers_reason(web):
    web.replies = [(400, {"error": {"message": "Schema is too complex"}})]
    with pytest.raises(summarize.SummaryError, match="Schema is too complex"):
        run("Groq")


def test_gemini_reports_a_bad_key_as_400(web):
    web.replies = [(400, {"error": {"message": "API key not valid. Please pass a valid API key."}})]
    with pytest.raises(summarize.SummaryError, match="not accepted"):
        run("Google Gemini")


def test_offline(monkeypatch):
    def fail(*args, **kwargs):
        raise requests.ConnectionError
    monkeypatch.setattr(providers.requests, "post", fail)
    with pytest.raises(summarize.SummaryError, match="could not be reached"):
        run("OpenAI")


def test_unusable_reply_gets_one_more_try(web):
    web.replies = [(200, WRAP["Groq"]("not json")), (200, WRAP["Groq"](GOOD))]
    assert run("Groq").sample_size.value == "1,204 women"
    web.replies = [(200, WRAP["Groq"]("not json"))] * 2
    with pytest.raises(summarize.SummaryError, match="expected format"):
        run("Groq")


def test_always_three_takeaways_when_the_ai_gives_enough(web):
    short = make_summary(takeaways=["one"]).model_dump_json()
    long = make_summary(takeaways=list("abcde"), caveats=list("abc")).model_dump_json()
    web.replies = [(200, WRAP["OpenAI"](short)), (200, WRAP["OpenAI"](long))]
    summary = run("OpenAI")
    assert summary.takeaways == ["a", "b", "c"] and summary.caveats == ["a", "b"]
