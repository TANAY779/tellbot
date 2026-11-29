"""Basic JSONL tracing: one file per command (plan section 5.10).

    <runs_dir>/<YYYY-MM-DD>/<session_id>/<trace_id>.jsonl

One JSON object per line, each with `type`, wall-clock `time` and `t` (seconds since the
command started, from time.monotonic()). Phase 1 record types:

    command        operator text, session, LLM mode and model, the rendered system prompt
    llm_request    provider, model, message count, tool names, prompt hash
    llm_response   latency, tokens, cost, finish reason, tool calls, text
    tool_call      tool call id, name, arguments (as the model wrote them)
    skill_result   status, reason code, message, data, duration: the validator's or the
                   skill's verdict as llm_agent received it
    outcome        final outcome, reply and counters

Read one with:  jq -c '{type, t}' <file>    or    grep -c '"type": "llm_request"' <file>
No API key ever reaches these files: requests are summarized (hash, count, tool names),
not dumped with headers.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import secrets
import time
from pathlib import Path


def new_session_id() -> str:
    return dt.datetime.now().strftime('s-%Y%m%d-%H%M%S-') + secrets.token_hex(2)


def prompt_hash(messages: list[dict], tools: list[dict]) -> str:
    """Short stable fingerprint of a request, to spot identical prompts across runs."""
    blob = json.dumps({'messages': messages, 'tools': tools}, sort_keys=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()[:12]


class Tracer:
    def __init__(self, runs_dir: Path, session_id: str) -> None:
        now = dt.datetime.now()
        self.trace_id = now.strftime('t-%H%M%S-') + secrets.token_hex(3)
        self.path = runs_dir / now.strftime('%Y-%m-%d') / session_id / f'{self.trace_id}.jsonl'
        # Defence in depth (llm_agent validates session ids): never write outside runs_dir.
        if runs_dir.resolve() not in self.path.resolve().parents:
            raise ValueError(f'trace path {self.path} is outside {runs_dir}')
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._started = time.monotonic()

    def record(self, kind: str, **fields) -> None:
        line = {'type': kind,
                'time': dt.datetime.now().isoformat(timespec='milliseconds'),
                't': round(time.monotonic() - self._started, 3), **fields}
        with self.path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(line, ensure_ascii=False, default=str) + '\n')
