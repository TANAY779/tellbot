"""Validator v1: the safety checks every skill call passes before anything moves (plan 5.6).

Pure functions: no ROS, no network, no LLM. The same call, world and robot state always
give the same Decision, which makes refusals repeatable and measurable.

Phase 1 checks, in order (the first that fails decides):
  1. the skill exists                          -> UNKNOWN_SKILL
  2. args_json is a JSON object                -> INVALID_ARGS
  3. the arguments fit the skill's model       -> INVALID_ARGS, or OUT_OF_LIMITS for ranges
  4. a place name grounds to exactly one place -> UNKNOWN_PLACE / AMBIGUOUS_PLACE
  5. motion skills: no other motion is running -> PRECONDITION_FAILED
Later phases add NO_GO_ZONE, GEOFENCE, LOW_BATTERY, docked and stop-latch preconditions,
per-command budgets and confirmation.

Refuse, don't clamp: a refusal says what was wrong and what is allowed, plus a `hint`
telling the LLM the safe next step, so it can recover or explain instead of guessing.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .skills import REGISTRY, NavigateTo, SkillArgs, SkillKind
from .world import Place, World

# Pydantic error types that mean "a number outside its allowed range".
_RANGE_ERRORS = {'greater_than', 'greater_than_equal', 'less_than', 'less_than_equal'}


# ---------------------------------------------------------------------------------------
# rules.yaml. Loaded and checked at start-up so a typo fails fast. Phase 1 enforces none
# of these numbers yet (its only skills are named-place navigation and reads); Phase 2's
# move_forward/rotate/battery checks read them, and the schema bounds come from them.


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class Limits(_Strict):
    max_linear_speed: float = Field(ge=0.0, le=1.0)
    max_angular_speed: float = Field(ge=0.0, le=3.0)
    max_move_distance: float = Field(ge=0.0, le=10.0)
    max_open_loop_per_command: float = Field(ge=0.0, le=20.0)
    max_rotate_deg: float = Field(ge=0.0, le=720.0)
    max_wait_s: float = Field(ge=0.0, le=3600.0)


class BatteryRules(_Strict):
    min_to_start: float = Field(ge=0.0, le=1.0)
    warn_below: float = Field(ge=0.0, le=1.0)


class GeofenceRules(_Strict):
    use_map_bounds: bool
    margin_m: float = Field(ge=0.0, le=5.0)


class Rules(_Strict):
    limits: Limits
    battery: BatteryRules
    geofence: GeofenceRules


def load_rules(path: str) -> Rules:
    """Load rules.yaml. Raises ValueError with the path on any problem."""
    try:
        with open(path) as f:
            return Rules.model_validate(yaml.safe_load(f))
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise ValueError(f'{path}: invalid rules file:\n{error}') from error


def rules_summary(rules: Rules) -> str:
    """Plain-text list of the checks enforced NOW, for the system prompt.

    Only what the validator really enforces in this phase, so the LLM is never told about
    a limit that isn't checked. (`rules` is unused until Phase 2 adds numeric limits.)
    """
    del rules
    return '\n'.join([
        '- Places: only known place ids or their aliases. Unknown names are refused '
        '(UNKNOWN_PLACE); a name that fits several places is refused (AMBIGUOUS_PLACE).',
        '- Arguments must match the tool schema exactly; extra or missing arguments are '
        'refused (INVALID_ARGS).',
        '- One motion at a time: a motion requested while the robot is moving is refused '
        '(PRECONDITION_FAILED).',
    ])


# ---------------------------------------------------------------------------------------
# Decisions


@dataclass(frozen=True)
class RobotState:
    """The part of robot state the Phase 1 checks need."""

    busy_with: str | None = None    # name of the motion skill running now, if any


@dataclass(frozen=True)
class Decision:
    approved: bool
    reason_code: str = ''           # '' when approved
    rule: str = ''                  # which check decided, for the log
    message: str = ''               # safe to show the LLM and the operator
    data: dict = field(default_factory=dict)   # extra facts for the LLM (known places, hint)
    args: SkillArgs | None = None   # parsed arguments, when approved
    place: Place | None = None      # grounded place, for navigate_to


def _refuse(reason_code: str, rule: str, message: str, **data) -> Decision:
    return Decision(False, reason_code, rule, message, data)


def check(skill: str, args_json: str, world: World, state: RobotState) -> Decision:
    """Decide whether one skill call may run now. See the module docstring for the order."""
    spec = REGISTRY.get(skill)
    if spec is None:
        return _refuse('UNKNOWN_SKILL', 'skill_known', f"No skill named '{skill}'.",
                       skills=sorted(REGISTRY), hint='Use only the tools you were given.')

    try:
        raw = json.loads(args_json) if args_json.strip() else {}
    except json.JSONDecodeError as error:
        return _refuse('INVALID_ARGS', 'args_json', f'Arguments are not valid JSON: {error.msg}.',
                       hint='Send the arguments as a JSON object that matches the tool schema.')
    if not isinstance(raw, dict):
        return _refuse('INVALID_ARGS', 'args_json', 'Arguments must be a JSON object.',
                       hint='Send the arguments as a JSON object that matches the tool schema.')

    try:
        args = spec.args_model.model_validate(raw)
    except ValidationError as error:
        problems = [f"{'.'.join(str(p) for p in e['loc']) or 'arguments'}: {e['msg']}"
                    for e in error.errors()]
        code = ('OUT_OF_LIMITS' if any(e['type'] in _RANGE_ERRORS for e in error.errors())
                else 'INVALID_ARGS')
        return _refuse(code, 'args_schema', f'{skill}: ' + '; '.join(problems) + '.',
                       errors=problems,
                       hint='Fix the arguments to match the tool schema, or tell the operator '
                            'what is not possible.')

    place = None
    if isinstance(args, NavigateTo):
        resolution = world.resolve(args.place)
        known = world.visible_ids()
        if resolution.candidates:
            options = ' or '.join(resolution.candidates)
            return _refuse('AMBIGUOUS_PLACE', 'place_unique',
                           f"'{args.place}' could be {options}.",
                           candidates=list(resolution.candidates),
                           hint='Ask the operator which one they mean; do not pick one yourself.')
        if resolution.place is None:
            message = f"Unknown place '{args.place}'. Known places: {', '.join(known)}."
            if resolution.suggestion:
                message += f" Did you mean '{resolution.suggestion}'?"
            return _refuse('UNKNOWN_PLACE', 'place_known', message,
                           known_places=known, suggestion=resolution.suggestion,
                           hint='Do not guess another place. Tell the operator the place is '
                                'unknown and which places exist.')
        place = resolution.place

    if spec.kind is SkillKind.MOTION and state.busy_with is not None:
        return _refuse('PRECONDITION_FAILED', 'one_motion_at_a_time',
                       f'The robot is busy with {state.busy_with}.',
                       busy_with=state.busy_with,
                       hint='Wait until the current motion has finished.')

    return Decision(True, rule='approved', args=args, place=place)
