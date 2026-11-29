"""How llm_agent words things for the LLM: the system prompt and the operator message.

The system prompt is rendered from prompts/system.md.j2 (Jinja2) with the places and the
rule summary that skill_server reports, so the prompt always matches what the validator
enforces. The operator's text is sent marked as operator input (plan 5.4, step 3).
"""
from __future__ import annotations

import jinja2

OPERATOR_PREFIX = 'Operator command: '


def render_system_prompt(template_path: str, places: list[dict], rules_summary: str) -> str:
    """Render the system prompt. StrictUndefined: a typo in the template is an error."""
    with open(template_path) as f:
        source = f.read()
    env = jinja2.Environment(trim_blocks=True, lstrip_blocks=True,
                             undefined=jinja2.StrictUndefined, autoescape=False)
    return env.from_string(source).render(places=places, rules_summary=rules_summary).strip()


def operator_message(text: str) -> dict:
    """The user message for one command."""
    return {'role': 'user', 'content': OPERATOR_PREFIX + text.strip()}


def operator_text(content: str) -> str:
    """Inverse of operator_message (used by the mock LLM to find its script)."""
    return content[len(OPERATOR_PREFIX):] if content.startswith(OPERATOR_PREFIX) else content
