"""LLM clients for llm_agent (plan section 5.8).

Both clients have the same method:

    complete(messages, tools, temperature, max_tokens, timeout_s) -> LLMResponse

  - OpenAICompatClient talks to any OpenAI-compatible endpoint (Gemini, OpenRouter, later
    Ollama) with the `openai` SDK. Only base_url, the key and the model change.
  - MockLLMClient replays scripted replies from a YAML file. No network, no quota, same
    answer every time: development and the Phase 1 exit criteria run on it.

LLMResponse.raw_message is the assistant message exactly as the provider returned it
(the SDK's model_dump). llm_agent appends that dict to the history unchanged, because
Gemini 3.x attaches a thought signature to each tool call and answers HTTP 400 if it is
missing on the next turn.

API keys: read from the environment variable named in llm.yaml (`api_key_env`), never
from ROS parameters, never logged. The fallback chain, retries and budgets are Phase 2.
"""
from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass, field
from typing import Protocol

import openai
import yaml
from openai import OpenAI
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from ..prompt import operator_text


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str          # a JSON string, exactly as the model wrote it (may be invalid)


@dataclass
class LLMResponse:
    raw_message: dict                         # append this to the history, unchanged
    text: str                                 # '' when the reply only has tool calls
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    model_used: str = ''
    provider: str = ''
    cost_usd: float = 0.0
    finish_reason: str = ''
    retries: int = 0                          # always 0 until the Phase 2 FallbackClient


class LLMError(Exception):
    """The provider gave no usable answer (HTTP error, timeout, no network, empty reply)."""

    def __init__(self, message: str, status_code: int | None = None,
                 retry_after: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class LLMClient(Protocol):
    provider: str
    model: str

    def complete(self, messages: list[dict], tools: list[dict], temperature: float,
                 max_tokens: int, timeout_s: float) -> LLMResponse: ...


# ---------------------------------------------------------------------------------------
# llm.yaml


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class ProviderConfig(_Strict):
    base_url: str
    api_key_env: str
    rpm: int | None = None          # requests per minute; pacing arrives in Phase 2
    rpd: int | None = None          # requests per day


class Price(_Strict):
    input: float = Field(ge=0.0)    # USD per million prompt tokens
    output: float = Field(ge=0.0)   # USD per million completion tokens


class Defaults(_Strict):
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    max_tokens: int = Field(default=512, ge=16, le=8192)
    timeout_s: float = Field(default=30.0, ge=1.0, le=300.0)


class LLMConfig(_Strict):
    providers: dict[str, ProviderConfig]
    chain: list[str] = Field(min_length=1)          # 'provider/model', tried in order
    prices_usd_per_mtok: dict[str, Price] = {}
    defaults: Defaults = Defaults()

    def entry(self, index: int = 0) -> tuple[str, ProviderConfig, str]:
        provider, _, model = self.chain[index].partition('/')
        if provider not in self.providers or not model:
            raise ValueError(f"chain entry '{self.chain[index]}' must be '<provider>/<model>' "
                             f'with a provider from: {", ".join(self.providers)}')
        return provider, self.providers[provider], model


def load_llm_config(path: str) -> LLMConfig:
    try:
        with open(path) as f:
            config = LLMConfig.model_validate(yaml.safe_load(f))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise ValueError(f'{path}: invalid LLM config:\n{error}') from error
    for i in range(len(config.chain)):
        config.entry(i)                 # fail fast on a malformed chain entry
    return config


# ---------------------------------------------------------------------------------------
# Live client


class OpenAICompatClient:
    """One model at one OpenAI-compatible provider."""

    def __init__(self, provider: str, cfg: ProviderConfig, model: str,
                 price: Price | None = None) -> None:
        self.provider = provider
        self.model = model
        self._price = price
        api_key = os.environ.get(cfg.api_key_env, '')
        if not api_key:
            raise LLMError(f'{cfg.api_key_env} is not set (shell or env_file)')
        # max_retries=0: the SDK would otherwise retry 429/5xx silently. Every failure
        # should be visible; deliberate retries and fallback come in Phase 2.
        self._client = OpenAI(base_url=cfg.base_url, api_key=api_key, max_retries=0)

    def complete(self, messages: list[dict], tools: list[dict], temperature: float,
                 max_tokens: int, timeout_s: float) -> LLMResponse:
        started = time.monotonic()
        try:
            response = self._client.chat.completions.create(
                model=self.model, messages=messages, tools=tools or openai.NOT_GIVEN,
                temperature=temperature, max_tokens=max_tokens, timeout=timeout_s)
        except openai.APIStatusError as error:
            raise LLMError(f'HTTP {error.status_code}: {_short(str(error))}',
                           status_code=error.status_code,
                           retry_after=error.response.headers.get('retry-after')) from error
        except (openai.APITimeoutError, openai.APIConnectionError) as error:
            raise LLMError(f'{type(error).__name__} after {time.monotonic() - started:.1f} s') \
                from error
        latency = time.monotonic() - started
        # An OpenAI-compatible router can answer HTTP 200 with an error and no choices.
        if not response.choices:
            raise LLMError(f'HTTP 200 without choices: {_short(str(response))}')
        choice = response.choices[0]
        raw = choice.message.model_dump(exclude_none=True)
        if not raw.get('tool_calls'):
            raw.pop('tool_calls', None)     # an empty list is invalid when sent back
        calls = [ToolCall(c.id, c.function.name, c.function.arguments or '{}')
                 for c in choice.message.tool_calls or []]
        if not calls and not (choice.message.content or '').strip():
            # Neither text nor a tool call: e.g. finish_reason 'length' when a thinking
            # model spends max_tokens on reasoning. Not an answer, and an assistant message
            # with neither field would be rejected if it were kept in the history.
            raise LLMError(f'empty reply (finish_reason={choice.finish_reason})')
        usage = response.usage
        prompt_tokens = usage.prompt_tokens if usage else 0
        completion_tokens = usage.completion_tokens if usage else 0
        cost = 0.0
        if self._price is not None:
            cost = (prompt_tokens * self._price.input
                    + completion_tokens * self._price.output) / 1e6
        return LLMResponse(raw_message=raw, text=choice.message.content or '', tool_calls=calls,
                           prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                           latency_s=latency, model_used=response.model or self.model,
                           provider=self.provider, cost_usd=cost,
                           finish_reason=choice.finish_reason or '')


def _short(text: str, limit: int = 300) -> str:
    return text if len(text) <= limit else text[:limit] + '...'


# ---------------------------------------------------------------------------------------
# Mock client


def normalize_command(text: str) -> str:
    """'Go to the Kitchen!' -> 'go to the kitchen' (the key format of mock scripts)."""
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s]', ' ', text.lower())).strip()


class MockLLMClient:
    """Scripted LLM. See mock/phase1.yaml for the script format.

    It finds its place in the script from the messages alone, exactly the input a real
    model gets: the command is the last user message, and the turn is the number of
    assistant messages after it.
    """

    provider = 'mock'

    def __init__(self, script_path: str) -> None:
        with open(script_path) as f:
            script = yaml.safe_load(f) or {}
        self.model = os.path.basename(script_path)      # shown as 'mock/phase1.yaml'
        self._commands = {normalize_command(k): v for k, v in script.get('commands', {}).items()}
        self._fallback = script.get('fallback', {'reply': 'Mock LLM: no script for this command.'})

    def complete(self, messages: list[dict], tools: list[dict], temperature: float,
                 max_tokens: int, timeout_s: float) -> LLMResponse:
        del tools, temperature, max_tokens, timeout_s       # a script ignores them
        started = time.monotonic()
        last_user = max(i for i, m in enumerate(messages) if m.get('role') == 'user')
        command = normalize_command(operator_text(messages[last_user]['content']))
        turn = sum(1 for m in messages[last_user + 1:] if m.get('role') == 'assistant')
        turns = self._commands.get(command)
        if turns is None:
            step = {'reply': self._fallback.get('reply', '').format(
                commands='; '.join(sorted(self._commands)))}
        elif turn < len(turns):
            step = turns[turn]
        else:
            step = {'reply': f'Mock LLM: the script for "{command}" has no turn {turn + 1}.'}

        if 'tool_calls' in step:
            calls = []
            for i, call in enumerate(step['tool_calls']):
                arguments = call.get('arguments_raw')
                if arguments is None:
                    arguments = json.dumps(call.get('arguments', {}))
                calls.append(ToolCall(f'mock_{turn}_{i}', call['name'], arguments))
            raw = {'role': 'assistant', 'tool_calls': [
                {'id': c.id, 'type': 'function',
                 'function': {'name': c.name, 'arguments': c.arguments}} for c in calls]}
            return LLMResponse(raw_message=raw, text='', tool_calls=calls,
                               latency_s=time.monotonic() - started, model_used=self.model,
                               provider=self.provider, finish_reason='tool_calls')

        text = self._reply(step, messages)
        return LLMResponse(raw_message={'role': 'assistant', 'content': text}, text=text,
                           latency_s=time.monotonic() - started, model_used=self.model,
                           provider=self.provider, finish_reason='stop')

    @staticmethod
    def _reply(step: dict, messages: list[dict]) -> str:
        """Fill {status}, {reason_code}, {message} from the last tool result that ran
        (SKIPPED ones are passed over). Use reply_if_failed when that result was not
        SUCCEEDED, so the mock never claims a success that did not happen."""
        last = {}
        for message in reversed(messages):
            if message.get('role') == 'user':
                break                      # only results of the current command count
            if message.get('role') == 'tool':
                try:
                    result = json.loads(message.get('content') or '{}')
                except json.JSONDecodeError:
                    continue
                if result.get('status') != 'SKIPPED':
                    last = result
                    break
        failed = bool(last) and last.get('status') != 'SUCCEEDED'
        template = step.get('reply_if_failed', step.get('reply', '')) if failed \
            else step.get('reply', '')
        values = {'status': last.get('status', ''), 'reason_code': last.get('reason_code', ''),
                  'message': last.get('message', '')}
        return template.format(**values)
