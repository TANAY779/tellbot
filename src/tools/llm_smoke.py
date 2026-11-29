#!/usr/bin/env python3
"""LLM smoke test: can each model in the chain call our `rotate` tool?

Plain Python, no ROS. For every chain entry it:
  1. checks the model ID is in the provider's model list,
  2. sends "turn around" with one tool, `rotate(degrees)`,
  3. prints HTTP status, latency, tokens and the tool call the model asked for,
  4. reports whether the provider accepted our JSON Schema.
For OpenRouter it also prints the key's quota info from GET /api/v1/key.

Run:  python3 src/tools/llm_smoke.py            (whole chain)
      python3 src/tools/llm_smoke.py gemini     (only entries containing "gemini")
Use plain `python3`, not `python3 -I`: -I hides ~/.local, where openai lives.
Exit code 0 if at least one model returned rotate(degrees=+-180).
"""
import json
import os
import sys
import time
from pathlib import Path

import httpx
import openai
from dotenv import load_dotenv  # apt: python3-dotenv
from openai import OpenAI

# API keys live in <workspace>/.env (git-ignored). override=False means a key
# already exported in the shell wins over the file. Non-interactive shells
# (scripts, agents, systemd) never read ~/.bashrc, so the file is the reliable source.
WORKSPACE = Path(__file__).resolve().parents[2]
load_dotenv(WORKSPACE / ".env", override=False)

# Same shape as the planned tellbot_bringup/config/llm.yaml (plan section 5.8).
# "OpenAI-compatible" means: same request/response format, different base_url.
# So one SDK (openai) talks to Gemini and OpenRouter alike.
PROVIDERS = {
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "api_key_env": "GEMINI_API_KEY",
    },
    "openrouter": {
        "base_url": "https://openrouter.ai/api/v1",
        "api_key_env": "OPENROUTER_API_KEY",
    },
}
CHAIN = [  # tried in order by the real agent; here we just test each one
    "gemini/gemini-3.5-flash-lite",
    "openrouter/nvidia/nemotron-3.5-lightning:free",
    "openrouter/google/gemma-4-31b-it:free",
]

# A "tool" is a function description in JSON Schema. The model never runs it:
# it only replies "please call rotate with {degrees: 180}". Our code would run it.
ROTATE_TOOL = {
    "type": "function",
    "function": {
        "name": "rotate",
        "description": "Rotate the robot in place. Positive = counter-clockwise (left).",
        "parameters": {
            "type": "object",
            "properties": {
                "degrees": {
                    "type": "number",
                    "minimum": -360,
                    "maximum": 360,
                    "description": "Angle to turn in degrees.",
                }
            },
            "required": ["degrees"],
            "additionalProperties": False,
        },
    },
}
# A request is a list of messages with roles: system (rules), user (the command).
MESSAGES = [
    {"role": "system", "content": "You control a mobile robot. Use the tools to act. Do not ask questions."},
    {"role": "user", "content": "turn around"},
]

_model_lists = {}  # provider -> set of model IDs (one list request per provider)


def short(value, keep=12):
    """Shorten long opaque strings (e.g. Gemini thought signatures) for printing."""
    return value if len(value) <= keep * 2 else f"{value[:keep]}...({len(value)} chars)"


def print_message_json(message):
    """Print the assistant message as the SDK sees it. We keep model_dump(),
    not a rebuilt dict, because Gemini 3.x needs its thought signatures resent."""
    raw = message.model_dump(exclude_none=True)
    for call in raw.get("tool_calls", []):
        sig = call.get("extra_content", {}).get("google", {}).get("thought_signature")
        if sig:
            call["extra_content"]["google"]["thought_signature"] = short(sig)
    print("    assistant message (model_dump):")
    print("      " + json.dumps(raw, indent=2).replace("\n", "\n      "))


def check_model_listed(client, provider, model):
    if provider not in _model_lists:
        try:
            # Gemini lists IDs as "models/<name>"; strip that prefix.
            _model_lists[provider] = {m.id.removeprefix("models/") for m in client.models.list()}
        except openai.APIError as e:
            print(f"    model list: failed ({type(e).__name__}: {e})")
            _model_lists[provider] = None
    ids = _model_lists[provider]
    if ids is not None:
        print(f"    model list: {len(ids)} models, '{model}' listed: {model in ids}")


def openrouter_key_info(api_key):
    """GET /api/v1/key: usage and limits for this key. Free and does not use quota."""
    try:
        r = httpx.get("https://openrouter.ai/api/v1/key",
                      headers={"Authorization": f"Bearer {api_key}"}, timeout=15)
        data = r.json().get("data", {})
    except (httpx.HTTPError, ValueError) as e:
        print(f"  openrouter /key: failed ({type(e).__name__})")
        return
    # label is a fragment of the key itself; the IDs identify the account. Never print them.
    for field in ("label", "creator_user_id", "workspace_id", "organization_id"):
        data.pop(field, None)
    # Look for free_model_daily_requests; print every field so we see what the API really returns.
    print(f"  openrouter /key: HTTP {r.status_code}, "
          f"free_model_daily_requests={data.get('free_model_daily_requests', 'not in response')}")
    print(f"  openrouter /key fields: {json.dumps(data)}")


def smoke(entry):
    """Test one chain entry. Returns True if it produced rotate(+-180)."""
    provider, model = entry.split("/", 1)
    cfg = PROVIDERS[provider]
    print(f"\n== {entry}")
    api_key = os.environ.get(cfg["api_key_env"])
    if not api_key:
        print(f"    SKIP: {cfg['api_key_env']} not set (in shell or .env)")
        return False

    # max_retries=0: the SDK would otherwise silently retry 429s/5xx.
    # We want every failure visible; the real FallbackClient will retry on purpose.
    client = OpenAI(base_url=cfg["base_url"], api_key=api_key, max_retries=0, timeout=30)
    check_model_listed(client, provider, model)

    t0 = time.monotonic()
    try:
        # with_raw_response gives us the HTTP status and headers as well as the parsed body.
        raw = client.chat.completions.with_raw_response.create(
            model=model, messages=MESSAGES, tools=[ROTATE_TOOL],
            temperature=0.0,  # least random; still not perfectly repeatable
            max_tokens=512,
        )
    except openai.APIStatusError as e:
        latency = time.monotonic() - t0
        # 429 = rate limited (per-minute or per-day quota, or upstream provider busy).
        hint = {429: "rate limited, retry later or fall back",
                400: "bad request; if it mentions the schema, the tool schema was rejected",
                404: "model not available for this key"}.get(e.status_code, "")
        retry_after = e.response.headers.get("retry-after")
        print(f"    HTTP {e.status_code} after {latency:.2f}s: {hint}"
              + (f" (Retry-After: {retry_after}s)" if retry_after else ""))
        print(f"    error: {str(e)[:300]}")
        return False
    except (openai.APITimeoutError, openai.APIConnectionError) as e:
        print(f"    {type(e).__name__} after {time.monotonic() - t0:.2f}s")
        return False
    latency = time.monotonic() - t0

    resp = raw.parse()
    # An OpenAI-compatible router can return HTTP 200 with an error object in the body.
    if not resp.choices:
        print(f"    HTTP {raw.http_response.status_code} but no choices: {short(str(resp), 150)}")
        return False
    choice = resp.choices[0]
    usage = resp.usage
    # Tokens: prompt = what we sent (system + user + tool schema), completion = the reply.
    print(f"    HTTP {raw.http_response.status_code}, latency {latency:.2f}s, "
          f"tokens prompt={usage.prompt_tokens if usage else '?'} "
          f"completion={usage.completion_tokens if usage else '?'}, "
          f"finish_reason={choice.finish_reason}, model_used={resp.model}")
    # HTTP 200 with our tools attached means the provider accepted the JSON Schema
    # (a rejected schema comes back as HTTP 400 before the model runs).
    print("    schema accepted: yes")

    ok = False
    for call in choice.message.tool_calls or []:
        args = json.loads(call.function.arguments or "{}")
        print(f"    tool call: {call.function.name}({args})  id={call.id}")
        if call.function.name == "rotate" and abs(float(args.get("degrees", 0))) == 180:
            ok = True
    if not choice.message.tool_calls:
        print(f"    no tool call; text: {short(choice.message.content or '', 100)!r}")
    print_message_json(choice.message)
    print(f"    RESULT: {'PASS rotate(+-180)' if ok else 'FAIL'}")
    return ok


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    entries = [e for e in CHAIN if only in e]
    passed = [e for e in entries if smoke(e)]
    if any(e.startswith("openrouter/") for e in entries) and os.environ.get("OPENROUTER_API_KEY"):
        print()
        openrouter_key_info(os.environ["OPENROUTER_API_KEY"])
    print(f"\nSummary: {len(passed)}/{len(entries)} entries returned rotate(+-180): {passed}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
