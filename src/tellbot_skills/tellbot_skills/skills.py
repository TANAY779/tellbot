"""Skill registry: the tools the LLM may call, defined as Pydantic models (plan section 5.5).

One model per skill. The same model does two jobs, so they can never drift apart:
  - its JSON Schema (`model_json_schema()`) becomes the tool's `parameters` that the LLM
    sees, sent to llm_agent through /skill_server/describe_skills;
  - it validates the arguments of every call that arrives at /skill_server/execute_skill.

Tool descriptions are part of the prompt: the model reads them to decide what to call and
with which arguments, so they say exactly what a skill does, what it returns and what it
refuses (Phase 0 showed a vague description gets "turn around" read as 360 degrees).

Schemas stay in the subset every provider accepts: type, description, required, and later
minimum/maximum (from `ge`/`le`, never `gt`/`lt`, which emit exclusiveMinimum) and enum.

Phase 1 skills: navigate_to (motion), list_places (read), get_robot_state (read, pose only).
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator


class SkillKind(str, Enum):
    MOTION = 'motion'   # moves the robot; one at a time, validated against robot state
    READ = 'read'       # only reads state; may run while a motion is in progress


class SkillArgs(BaseModel):
    """Base for all skill argument models.

    extra='forbid': an argument the schema doesn't define (say `speed` on navigate_to)
    is an INVALID_ARGS refusal, never silently ignored.
    """

    model_config = ConfigDict(extra='forbid')


class NavigateTo(SkillArgs):
    """Drive the robot to a named place and wait until it arrives.

    `place` is a place id or another name for it that the operator used, for example
    'kitchen' or 'break room'. The robot checks the name against its own map: unknown
    names are refused (UNKNOWN_PLACE) and names that fit several places are refused
    (AMBIGUOUS_PLACE). The robot plans its own path; never pass coordinates. Returns when
    the robot arrives, fails or is cancelled. Only one motion runs at a time.
    """

    place: str = Field(description="Place id or name, e.g. 'kitchen' or 'break room'. "
                                   'Use the name the operator said; do not invent places.')

    @field_validator('place')
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError('place must not be empty')
        return value


class ListPlaces(SkillArgs):
    """List the places the robot can drive to: ids, other names (aliases) and short
    descriptions. Takes no arguments and does not move the robot. Use it when you are
    unsure which place the operator means.
    """


class GetRobotState(SkillArgs):
    """Read where the robot is now: x and y in metres and yaw in degrees in the map frame
    (yaw 0 faces +x, counter-clockwise is positive), plus the nearest known place and
    its distance. Takes no arguments and does not move the robot.
    """


@dataclass(frozen=True)
class SkillSpec:
    name: str
    kind: SkillKind
    args_model: type[SkillArgs]

    @property
    def description(self) -> str:
        """The model's docstring, folded into one paragraph for the LLM."""
        return ' '.join((self.args_model.__doc__ or '').split())

    def parameters_schema(self) -> dict:
        """JSON Schema of the arguments, reduced to the portable subset."""
        return simplify_schema(self.args_model.model_json_schema())

    def describe(self) -> dict:
        return {'name': self.name, 'kind': self.kind.value,
                'description': self.description, 'parameters': self.parameters_schema()}


def simplify_schema(schema: dict) -> dict:
    """Drop what providers don't need: Pydantic's 'title' keys and the model docstring
    (it is sent once, as the tool description). Nested models ($defs/$ref) are not
    used in Phase 1; Phase 4's submit_plan must inline them before publishing.
    """
    if '$defs' in schema or '$ref' in schema:
        raise ValueError('nested models must be inlined before publishing a tool schema')

    def strip(node):
        if isinstance(node, dict):
            out = {}
            for key, value in node.items():
                if key == 'properties' and isinstance(value, dict):
                    # Keys here are argument names, not schema keywords: an argument may
                    # be called "title". Clean their schemas, keep the names.
                    out[key] = {name: strip(schema) for name, schema in value.items()}
                elif key != 'title':
                    out[key] = strip(value)
            return out
        if isinstance(node, list):
            return [strip(v) for v in node]
        return node

    out = strip(schema)
    out.pop('description', None)
    out.setdefault('properties', {})
    return out


REGISTRY: dict[str, SkillSpec] = {
    spec.name: spec for spec in (
        SkillSpec('navigate_to', SkillKind.MOTION, NavigateTo),
        SkillSpec('list_places', SkillKind.READ, ListPlaces),
        SkillSpec('get_robot_state', SkillKind.READ, GetRobotState),
    )
}
