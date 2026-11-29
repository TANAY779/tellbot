"""llm_agent: turns one operator command into skill calls through an LLM (plan section 5.4).

Serves /llm_agent/execute_command (tellbot_interfaces/action/ExecuteCommand). Per command:

  1. Ask skill_server what it offers (/skill_server/describe_skills): tool schemas, place
     names, rule summary. Build the messages: system prompt + session history + the
     operator text.
  2. Call the LLM with those tools.
  3. For each tool call in the reply, in order: check only that the arguments are JSON,
     send it to /skill_server/execute_skill and wait (cancellably), append the result.
     After a refused or failed call, the rest of that reply is SKIPPED: the model planned
     them before it knew the result.
  4. Append the raw assistant message exactly as returned (Gemini thought signatures) and
     go back to 2, until the model answers in plain text or a guard stops the command.

This node never talks to the robot directly. Everything goes through skill_server, which
validates every call; the LLM's arguments are untrusted data here.

Threads (MultiThreadedExecutor, plan 5.11): the action server runs in a
ReentrantCallbackGroup (a cancel or a new command is handled while a command executes);
the ExecuteSkill client and the DescribeSkills client each have their own
MutuallyExclusiveCallbackGroup, so their responses arrive on other threads while the
command's thread waits. LLM time is measured with time.monotonic(), never the ROS clock.

Run (normally via `ros2 launch tellbot_bringup bringup.launch.py llm_mode:=mock|live`):
  ros2 run tellbot_agent llm_agent --ros-args -p llm.mode:=mock
Send a command:
  ros2 run tellbot_agent ask "go to the kitchen"
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatus
from ament_index_python.packages import get_package_share_directory
from dotenv import load_dotenv
from rcl_interfaces.msg import FloatingPointRange, IntegerRange, ParameterDescriptor
from rclpy.action import ActionClient, ActionServer, CancelResponse, GoalResponse
from rclpy.action.server import ServerGoalHandle
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.exceptions import ParameterException
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.task import Future

from tellbot_interfaces.action import ExecuteCommand, ExecuteSkill
from tellbot_interfaces.srv import DescribeSkills

from .llm.client import LLMClient, LLMError, MockLLMClient, OpenAICompatClient, load_llm_config
from .prompt import operator_message, render_system_prompt
from .trace import Tracer, new_session_id, prompt_hash

Outcome = ExecuteCommand.Result
OUTCOME_NAMES = {Outcome.SUCCEEDED: 'SUCCEEDED', Outcome.REFUSED: 'REFUSED',
                 Outcome.NEEDS_CLARIFICATION: 'NEEDS_CLARIFICATION',
                 Outcome.NEEDS_CONFIRMATION: 'NEEDS_CONFIRMATION', Outcome.FAILED: 'FAILED',
                 Outcome.CANCELED: 'CANCELED'}
SKILL_STATUS = {ExecuteSkill.Result.SUCCEEDED: 'SUCCEEDED', ExecuteSkill.Result.REFUSED: 'REFUSED',
                ExecuteSkill.Result.FAILED: 'FAILED', ExecuteSkill.Result.CANCELED: 'CANCELED',
                ExecuteSkill.Result.NEEDS_CONFIRMATION: 'NEEDS_CONFIRMATION'}
POLL_S = 0.05            # how often a waiting command thread re-checks cancel and deadlines
MAX_SESSIONS = 100       # session histories kept in memory (oldest dropped first)
# A session id becomes a folder name under runs/, and any DDS client can send one.
SESSION_ID = re.compile(r'[A-Za-z0-9_-]{1,64}')


def resolve_path(spec: str) -> str:
    """'~/x', an absolute path, or '<package>/<path>' inside that package's share dir."""
    spec = os.path.expanduser(spec)
    if os.path.isabs(spec):
        return spec
    package, _, relative = spec.partition('/')
    if not package or not relative:
        raise ValueError(f"path '{spec}' must be absolute or '<package>/<path>'")
    return os.path.join(get_package_share_directory(package), relative)


def tools_from_skills(skills: list[dict]) -> list[dict]:
    """skill_server's skill list -> OpenAI-format tools.

    A tool without arguments gets no `parameters` key at all: OpenAI reads that as "no
    arguments", and Gemini's native API rejects an OBJECT schema with empty properties.
    """
    tools = []
    for skill in skills:
        function = {'name': skill['name'], 'description': skill['description']}
        parameters = skill.get('parameters') or {}
        if parameters.get('properties'):
            function['parameters'] = parameters
        tools.append({'type': 'function', 'function': function})
    return tools


class _Command:
    """One ExecuteCommand goal, shared by its execute thread, the cancel callback and the
    next command (which preempts it)."""

    def __init__(self, goal_handle: ServerGoalHandle, previous: _Command | None,
                 shutdown: threading.Event) -> None:
        self.goal_handle = goal_handle
        self.previous = previous            # the command this one preempts, if any
        self.shutdown = shutdown            # set once for the whole node by stop_goals()
        self.wake = threading.Event()       # set to wake this command's thread early
        self.finished = threading.Event()   # set when this command's thread is done
        self.cancel_flag = False            # set by the cancel callback
        self.preempted = False              # set when a newer command arrives
        self.last_progress = 0.0            # throttles relayed skill feedback

    def stop_reason(self) -> str | None:
        if self.cancel_flag or self.goal_handle.is_cancel_requested:
            return 'canceled'
        if self.preempted:
            return 'preempted'
        if self.shutdown.is_set():
            return 'shutdown'
        return None

    def wait(self, timeout_s: float) -> None:
        self.wake.wait(timeout_s)
        self.wake.clear()


class _Stop(Exception):
    """Ends a command early with an outcome, a reason code and an agent-written reply."""

    def __init__(self, outcome: int, code: str, reply: str) -> None:
        super().__init__(reply)
        self.outcome = outcome
        self.code = code
        self.reply = reply


@dataclass
class _Stats:
    llm_calls: int = 0
    skill_calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    llm_time_s: float = 0.0
    cost_usd: float = 0.0


class LlmAgent(Node):

    def __init__(self) -> None:
        super().__init__('llm_agent')
        self._declare_parameters()

        # API keys come from the shell or from env_file (for non-interactive starts such as
        # ros2 launch). override=False: a key already exported in the shell wins. Keys are
        # never put in parameters (anyone on the DDS domain can read those) or logged.
        env_file = os.path.expanduser(self._param('env_file'))
        if os.path.isfile(env_file):
            load_dotenv(env_file, override=False)
            self.get_logger().info(f'env_file loaded: {env_file}')
        else:
            self.get_logger().warning(f'env_file not found: {env_file}; keys must come from '
                                      'the shell')

        self._mode = self._param('llm.mode')
        if self._mode not in ('mock', 'live'):
            raise ValueError(f"llm.mode must be 'mock' or 'live', not '{self._mode}'")
        self._llm_config = load_llm_config(resolve_path(self._param('llm.config_file')))
        self._template = resolve_path(self._param('llm.prompt_template'))
        self._runs_dir = Path(os.path.expanduser(self._param('trace.dir')))
        self._client, self._client_error = self._make_client()

        self._lock = threading.Lock()       # guards _commands, _active, _sessions
        self._commands: dict[bytes, _Command] = {}
        self._active: _Command | None = None
        self._sessions: OrderedDict[str, list[list[dict]]] = OrderedDict()
        self._skills_cache: tuple[list[dict], list[dict], str] | None = None
        self._shutting_down = threading.Event()

        self._skill_client = ActionClient(self, ExecuteSkill, 'skill_server/execute_skill',
                                          callback_group=MutuallyExclusiveCallbackGroup())
        self._describe_client = self.create_client(
            DescribeSkills, 'skill_server/describe_skills',
            callback_group=MutuallyExclusiveCallbackGroup())
        self._server = ActionServer(
            self, ExecuteCommand, '~/execute_command',
            execute_callback=self._execute,
            goal_callback=lambda _goal: GoalResponse.ACCEPT,
            handle_accepted_callback=self._on_accepted,
            cancel_callback=self._on_cancel,
            callback_group=ReentrantCallbackGroup())

        problem = f' ({self._client_error})' if self._client_error else ''
        self.get_logger().info(f'llm_agent ready: mode {self._mode}, model '
                               f'{self._model_name()}{problem}; traces in {self._runs_dir}')

    # -- set-up -------------------------------------------------------------------------

    def _declare_parameters(self) -> None:
        def text(name: str, default: str, description: str) -> None:
            self.declare_parameter(name, default, ParameterDescriptor(
                description=description, read_only=True))

        def integer(name: str, default: int, low: int, high: int, description: str) -> None:
            self.declare_parameter(name, default, ParameterDescriptor(
                description=description, read_only=True,
                integer_range=[IntegerRange(from_value=low, to_value=high, step=1)]))

        def real(name: str, default: float, low: float, high: float, description: str) -> None:
            self.declare_parameter(name, default, ParameterDescriptor(
                description=description, read_only=True,
                floating_point_range=[FloatingPointRange(from_value=low, to_value=high)]))

        text('env_file', '~/tellbot/.env',
             'KEY=VALUE file with API keys; shell variables win. Keys never go in parameters.')
        text('llm.mode', 'mock', "'mock' (scripted, no network) or 'live' (first chain entry).")
        text('llm.config_file', 'tellbot_bringup/config/llm.yaml',
             "Providers, chain and defaults: absolute path or '<package>/<path>'.")
        text('llm.mock_script', 'tellbot_agent/mock/phase1.yaml', 'Script for llm.mode mock.')
        text('llm.prompt_template', 'tellbot_agent/prompts/system.md.j2',
             'Jinja2 template of the system prompt.')
        text('trace.dir', '~/tellbot/runs', 'Root folder for JSONL traces.')
        integer('agent.max_steps', 8, 1, 50, 'LLM calls allowed per command.')
        integer('agent.max_invalid_tool_calls', 2, 0, 10,
                'Malformed tool calls (bad JSON or INVALID_ARGS) tolerated per command.')
        real('agent.llm_budget_s', 90.0, 1.0, 3600.0, 'Total LLM time per command, seconds.')
        real('agent.command_timeout_s', 600.0, 1.0, 7200.0,
             'Whole command including robot motion, seconds.')
        integer('agent.history_turns', 6, 0, 50, 'Earlier exchanges kept per session.')

    def _param(self, name: str):
        return self.get_parameter(name).value

    def _make_client(self) -> tuple[LLMClient | None, str]:
        if self._mode == 'mock':
            return MockLLMClient(resolve_path(self._param('llm.mock_script'))), ''
        # Phase 1: only the first chain entry; the fallback chain arrives in Phase 2.
        provider, cfg, model = self._llm_config.entry(0)
        try:
            price = self._llm_config.prices_usd_per_mtok.get(model)
            return OpenAICompatClient(provider, cfg, model, price), ''
        except LLMError as error:
            return None, str(error)

    def _model_name(self) -> str:
        if self._client is None:
            return 'none'
        return f'{self._client.provider}/{self._client.model}'

    # -- action server callbacks --------------------------------------------------------

    def _on_accepted(self, goal_handle: ServerGoalHandle) -> None:
        # rclpy has no built-in preemption, so we do it by hand: flag the running
        # command (its thread cancels its skill and ends), then start the new one, which
        # waits in _execute until the old one has finished.
        with self._lock:
            previous = self._active
            command = _Command(goal_handle, previous, self._shutting_down)
            self._commands[bytes(goal_handle.goal_id.uuid)] = command
            self._active = command
        if previous is not None:
            previous.preempted = True
            previous.wake.set()
            self.get_logger().info('new command preempts the running one')
        goal_handle.execute()

    def _on_cancel(self, goal_handle: ServerGoalHandle) -> CancelResponse:
        # The default cancel callback REJECTS every cancel. Accept, and wake the thread.
        with self._lock:
            command = self._commands.get(bytes(goal_handle.goal_id.uuid))
        if command is not None:
            command.cancel_flag = True
            command.wake.set()
        return CancelResponse.ACCEPT

    def _execute(self, goal_handle: ServerGoalHandle) -> ExecuteCommand.Result:
        key = bytes(goal_handle.goal_id.uuid)
        with self._lock:
            command = self._commands[key]
        if command.previous is not None and not command.previous.finished.wait(timeout=5.0):
            self.get_logger().warning('the preempted command did not finish within 5 s')
        try:
            result = self._run(command)
        except Exception as error:  # noqa: BLE001  a bug must still give an explicit FAILED
            # An empty ExecuteCommand.Result would read as outcome 0 = SUCCEEDED.
            self.get_logger().error(f'command crashed: {error!r}\n{traceback.format_exc()}')
            result = ExecuteCommand.Result(outcome=Outcome.FAILED,
                                           reply=f'Internal error (INTERNAL_ERROR): {error}')
        finally:
            command.finished.set()
            with self._lock:
                self._commands.pop(key, None)
                if self._active is command:
                    self._active = None
        try:
            self._set_final_state(command, result.outcome)
        except Exception as error:  # noqa: BLE001  e.g. an illegal state transition
            # At shutdown the ROS context may be gone already: expected, not an error.
            # Otherwise rclpy sends an EMPTY result; clients check the goal status for that.
            if self._shutting_down.is_set():
                self.get_logger().info('final goal status not sent: shutting down')
            else:
                self.get_logger().error(f'could not set the final goal state: {error!r}')
        return result

    def stop_goals(self) -> None:
        """Make running commands stop and return, so the executor's threads can end.

        MultiThreadedExecutor.shutdown() joins its worker threads, and a command holds one
        while it waits for a skill. Each running command also cancels its skill (best
        effort: the ROS context may already be shutting down).
        """
        self._shutting_down.set()
        with self._lock:
            running = list(self._commands.values())
        for command in running:
            command.wake.set()
        for command in running:
            command.finished.wait(1.5)

    def _set_final_state(self, command: _Command, outcome: int) -> None:
        """SUCCEEDED -> succeed; CANCELED after a cancel request -> canceled; else abort.
        (A preempted command was not asked to cancel, so it is aborted.)"""
        goal_handle = command.goal_handle
        if outcome == Outcome.SUCCEEDED:
            goal_handle.succeed()
        elif outcome == Outcome.CANCELED and command.stop_reason() == 'canceled':
            # canceled() is legal only once rclpy has moved the goal to CANCELING, which
            # happens right after our cancel callback returns.
            deadline = time.monotonic() + 1.0
            while not goal_handle.is_cancel_requested and time.monotonic() < deadline:
                command.wait(0.01)
            if goal_handle.is_cancel_requested:
                goal_handle.canceled()
            else:
                goal_handle.abort()
        else:
            goal_handle.abort()

    # -- one command --------------------------------------------------------------------

    def _run(self, command: _Command) -> ExecuteCommand.Result:
        request = command.goal_handle.request
        started = time.monotonic()
        if request.session_id and not SESSION_ID.fullmatch(request.session_id):
            # Checked before it is used as a folder name for the trace.
            self.get_logger().warning(f'rejected session id {request.session_id!r}')
            return ExecuteCommand.Result(
                outcome=Outcome.FAILED,
                reply='Invalid session id (INVALID_SESSION): use letters, digits, _ and - '
                      'only, at most 64 characters.')
        session_id = request.session_id or new_session_id()
        tracer = Tracer(self._runs_dir, session_id)
        stats = _Stats()
        code = ''
        try:
            reply, outcome = self._loop(command, request, session_id, tracer, stats, started)
        except _Stop as stop:
            reply, outcome, code = stop.reply, stop.outcome, stop.code
        total = time.monotonic() - started
        tracer.record('outcome', outcome=OUTCOME_NAMES[outcome], code=code, reply=reply,
                      llm_calls=stats.llm_calls, skill_calls=stats.skill_calls,
                      prompt_tokens=stats.prompt_tokens,
                      completion_tokens=stats.completion_tokens,
                      llm_time_s=round(stats.llm_time_s, 3), total_time_s=round(total, 3),
                      cost_usd=stats.cost_usd)
        self.get_logger().info(
            f'[{tracer.trace_id}] {OUTCOME_NAMES[outcome]}{" " + code if code else ""}: '
            f'{reply!r} ({stats.llm_calls} LLM calls, {stats.skill_calls} skill calls, '
            f'{total:.1f} s)')
        return ExecuteCommand.Result(
            outcome=outcome, reply=reply, session_id=session_id, trace_id=tracer.trace_id,
            llm_calls=stats.llm_calls, skill_calls=stats.skill_calls,
            prompt_tokens=stats.prompt_tokens, completion_tokens=stats.completion_tokens,
            llm_time_s=stats.llm_time_s, total_time_s=total, cost_usd=stats.cost_usd)

    def _loop(self, command: _Command, request: ExecuteCommand.Goal, session_id: str,
              tracer: Tracer, stats: _Stats, started: float) -> tuple[str, int]:
        """The agent loop. Returns (reply, outcome) or raises _Stop."""
        tracer.record('command', text=request.text, session_id=session_id,
                      dry_run=request.dry_run, llm_mode=self._mode, model=self._model_name())
        if request.dry_run:
            raise _Stop(Outcome.FAILED, 'NOT_SUPPORTED',
                        'Dry run is not supported yet (NOT_SUPPORTED). Nothing was done.')
        if not request.text.strip():
            raise _Stop(Outcome.FAILED, 'EMPTY_COMMAND', 'The command was empty (EMPTY_COMMAND).')
        if self._client is None:
            raise _Stop(Outcome.FAILED, 'LLM_UNAVAILABLE',
                        f'I cannot reach the language model (LLM_UNAVAILABLE): '
                        f'{self._client_error}. The robot did not move.')

        skills, places, rules = self._describe_skills(command)
        tools = tools_from_skills(skills)
        system = render_system_prompt(self._template, places, rules)
        tracer.record('prompt', system_prompt=system,
                      tools=[t['function']['name'] for t in tools])

        defaults = self._llm_config.defaults
        max_steps = self._param('agent.max_steps')
        max_invalid = self._param('agent.max_invalid_tool_calls')
        history = self._history(session_id)
        exchange = [operator_message(request.text)]
        seen_calls: dict[str, int] = {}
        attempted = refused = invalid = 0
        replanning = False
        while True:
            self._check_stop(command)
            if stats.llm_calls >= max_steps:
                raise _Stop(Outcome.FAILED, 'STEP_LIMIT',
                            f'I stopped without finishing (STEP_LIMIT): {max_steps} LLM calls '
                            'used.')
            if stats.llm_time_s >= self._param('agent.llm_budget_s'):
                raise _Stop(Outcome.FAILED, 'TIMEOUT',
                            f'I stopped (TIMEOUT): the LLM time budget of '
                            f"{self._param('agent.llm_budget_s'):.0f} s is used up.")
            if time.monotonic() - started >= self._param('agent.command_timeout_s'):
                raise _Stop(Outcome.FAILED, 'TIMEOUT',
                            'I stopped (TIMEOUT): the command took too long.')

            step = stats.llm_calls + 1
            self._feedback(command, 'REPLANNING' if replanning else 'THINKING',
                           f'step {step}: asking the LLM', '', step)
            messages = [{'role': 'system', 'content': system}, *history, *exchange]
            tracer.record('llm_request', step=step, provider=self._client.provider,
                          model=self._client.model, messages=len(messages),
                          tools=[t['function']['name'] for t in tools],
                          prompt_hash=prompt_hash(messages, tools))
            try:
                response = self._client.complete(messages, tools, defaults.temperature,
                                                 defaults.max_tokens, defaults.timeout_s)
            except LLMError as error:
                tracer.record('llm_error', step=step, error=str(error),
                              status_code=error.status_code, retry_after=error.retry_after)
                raise _Stop(Outcome.FAILED, 'LLM_UNAVAILABLE',
                            f'I cannot reach the language model right now (LLM_UNAVAILABLE: '
                            f'{error}). The robot is not moving.') from None
            stats.llm_calls += 1
            stats.prompt_tokens += response.prompt_tokens
            stats.completion_tokens += response.completion_tokens
            stats.llm_time_s += response.latency_s
            stats.cost_usd += response.cost_usd
            tracer.record('llm_response', step=step, provider=response.provider,
                          model_used=response.model_used, latency_s=round(response.latency_s, 3),
                          prompt_tokens=response.prompt_tokens,
                          completion_tokens=response.completion_tokens,
                          cost_usd=response.cost_usd, finish_reason=response.finish_reason,
                          retries=response.retries, text=response.text,
                          tool_calls=[{'id': c.id, 'name': c.name, 'arguments': c.arguments}
                                      for c in response.tool_calls])
            # A cancel that arrived during the HTTP call wins: the answer is discarded.
            self._check_stop(command)
            exchange.append(response.raw_message)      # exactly as returned (signatures)

            if not response.tool_calls:
                reply = response.text.strip() or '(no reply text)'
                outcome = (Outcome.REFUSED if attempted and refused == attempted
                           else Outcome.SUCCEEDED)
                self._remember(session_id, exchange)
                return reply, outcome

            replanning = False
            for index, call in enumerate(response.tool_calls):
                if replanning:
                    result = {'status': 'SKIPPED',
                              'message': 'Not run: an earlier call in this reply was refused '
                                         'or failed.'}
                    tracer.record('tool_call', step=step, id=call.id, name=call.name,
                                  arguments=call.arguments, skipped=True)
                else:
                    key = f'{call.name}:{_canonical(call.arguments)}'
                    seen_calls[key] = seen_calls.get(key, 0) + 1
                    if seen_calls[key] >= 3:
                        raise _Stop(Outcome.FAILED, 'LOOP_DETECTED',
                                    f'I stopped (LOOP_DETECTED): the same call {call.name} '
                                    f'{call.arguments} was requested 3 times.')
                    attempted += 1
                    result = self._run_tool_call(command, tracer, stats, call, step, index,
                                                 started)
                    self._check_stop(command)
                    if result['status'] != 'SUCCEEDED':
                        replanning = True
                    if result['status'] == 'REFUSED':
                        refused += 1
                    if result.get('reason_code') == 'INVALID_ARGS':
                        invalid += 1
                exchange.append({'role': 'tool', 'tool_call_id': call.id,
                                 'content': json.dumps(result)})
                if invalid > max_invalid:
                    raise _Stop(Outcome.FAILED, 'INVALID_TOOL_CALLS',
                                f'I stopped (INVALID_TOOL_CALLS): {invalid} malformed tool '
                                'calls in one command.')
                if refused >= 3:
                    raise _Stop(Outcome.FAILED, 'REFUSAL_LOOP',
                                'I stopped (REFUSAL_LOOP): 3 calls were refused in this '
                                'command.')

    def _check_stop(self, command: _Command) -> None:
        reason = command.stop_reason()
        if reason == 'canceled':
            raise _Stop(Outcome.CANCELED, 'CANCELED',
                        'Cancelled by the operator. Nothing further will run.')
        if reason == 'preempted':
            raise _Stop(Outcome.CANCELED, 'PREEMPTED', 'Replaced by a newer command.')
        if reason == 'shutdown':
            raise _Stop(Outcome.FAILED, 'SHUTDOWN', 'llm_agent is shutting down; the command '
                                                    'was stopped.')

    # -- skills ---------------------------------------------------------------------------

    def _describe_skills(self, command: _Command) -> tuple[list[dict], list[dict], str]:
        """Fetch tools, places and rules from skill_server (cached if it stops answering)."""
        if self._describe_client.wait_for_service(timeout_sec=2.0):
            future = self._describe_client.call_async(DescribeSkills.Request())
            if self._wait_future(command, future, 5.0) and future.result() is not None:
                response = future.result()
                self._skills_cache = (json.loads(response.skills_json),
                                      json.loads(response.places_json),
                                      response.rules_summary)
        if self._skills_cache is None:
            raise _Stop(Outcome.FAILED, 'SKILLS_UNAVAILABLE',
                        'skill_server is not running, so I have no skills '
                        '(SKILLS_UNAVAILABLE). The robot did not move.')
        return self._skills_cache

    def _run_tool_call(self, command: _Command, tracer: Tracer, stats: _Stats, call,
                       step: int, index: int, started: float) -> dict:
        tracer.record('tool_call', step=step, id=call.id, name=call.name,
                      arguments=call.arguments)
        # Only JSON syntax is checked here. skill_server owns the schemas and validates
        # everything else, so there is one authority for what is allowed (plan D15).
        try:
            json.loads(call.arguments or '{}')
        except json.JSONDecodeError as error:
            result = {'status': 'REFUSED', 'reason_code': 'INVALID_ARGS',
                      'message': f'Arguments are not valid JSON ({error.msg}).',
                      'data': {'hint': 'Call the tool again with a JSON object that matches '
                                       'its schema.'}}
            tracer.record('skill_result', step=step, id=call.id, name=call.name,
                          source='llm_agent', duration_s=0.0, **result)
            return result
        self._feedback(command, 'EXECUTING', f'step {step}: {call.name} {call.arguments}',
                       call.name, step)
        stats.skill_calls += 1
        t0 = time.monotonic()
        result = self._execute_skill(command, call.name, call.arguments or '{}',
                                     f'{tracer.trace_id}/{step}.{index}', step, started)
        tracer.record('skill_result', step=step, id=call.id, name=call.name,
                      source='skill_server', duration_s=round(time.monotonic() - t0, 2),
                      **result)
        return result

    def _execute_skill(self, command: _Command, name: str, args_json: str, request_id: str,
                       step: int, started: float) -> dict:
        """Send one ExecuteSkill goal and wait for it; cancel it if the command stops."""
        def failed(code: str, message: str) -> dict:
            return {'status': 'FAILED', 'reason_code': code, 'message': message, 'data': {}}

        if not self._skill_client.wait_for_server(timeout_sec=2.0):
            return failed('SKILLS_UNAVAILABLE', 'skill_server is not running.')
        goal = ExecuteSkill.Goal(skill=name, args_json=args_json, request_id=request_id)
        send_future = self._skill_client.send_goal_async(
            goal, feedback_callback=lambda msg: self._on_skill_feedback(command, name, step, msg))
        if not self._wait_future(command, send_future, 5.0):
            # Never drop a goal untracked: if skill_server accepts it late, cancel it.
            send_future.add_done_callback(_cancel_if_accepted)
            return failed('SKILLS_UNAVAILABLE', 'skill_server did not answer within 5 s.')
        handle = send_future.result()
        if handle is None or not handle.accepted:
            return failed('SKILLS_UNAVAILABLE', 'skill_server rejected the goal.')

        result_future = handle.get_result_async()
        result_future.add_done_callback(lambda _f: command.wake.set())
        timeout_s = self._param('agent.command_timeout_s')
        stopping = None
        next_server_check = time.monotonic() + 1.0
        while not result_future.done():
            stopping = command.stop_reason()
            if stopping is None and time.monotonic() - started > timeout_s:
                stopping = 'timeout'
            if stopping is None and time.monotonic() > next_server_check:
                next_server_check = time.monotonic() + 1.0
                if not self._skill_client.server_is_ready():
                    _try_cancel(handle)     # in case it is alive after all
                    return failed('SKILLS_UNAVAILABLE', 'skill_server went away mid-skill.')
            if stopping is not None:
                break
            command.wait(POLL_S)
        if stopping is not None:
            # Cancel the skill. skill_server cancels Nav2 and reports back once the robot
            # has stopped; wait for that (bounded, and short at shutdown, when nothing
            # spins any more).
            _try_cancel(handle)
            if stopping == 'shutdown':
                return failed('SHUTDOWN', 'llm_agent is shutting down; the skill was cancelled.')
            give_up = time.monotonic() + 5.0
            while not result_future.done() and time.monotonic() < give_up:
                command.wait(POLL_S)
            if not result_future.done():
                return failed('TIMEOUT', 'skill_server did not confirm the cancel within 5 s.')
            if stopping == 'timeout':
                return failed('TIMEOUT', 'The command ran longer than agent.command_timeout_s '
                                         'and its skill was cancelled.')

        response = result_future.result()
        skill = response.result
        if skill.status == ExecuteSkill.Result.SUCCEEDED \
                and response.status != GoalStatus.STATUS_SUCCEEDED:
            # rclpy sends an EMPTY result when an execute callback crashes (status ABORTED)
            # or for an unknown goal (STATUS_UNKNOWN), and empty reads as SUCCEEDED.
            return failed('INTERNAL_ERROR', f'skill_server ended the goal with status '
                                            f'{response.status} and no result.')
        try:
            data = json.loads(skill.data_json) if skill.data_json else {}
        except json.JSONDecodeError:
            data = {'raw': skill.data_json}
        result = {'status': SKILL_STATUS.get(skill.status, str(skill.status)),
                  'message': skill.message, 'data': data}
        if skill.reason_code:
            result['reason_code'] = skill.reason_code
        return result

    def _on_skill_feedback(self, command: _Command, name: str, step: int, message) -> None:
        """Relay skill progress (distance, ETA) as command feedback, at most once a second."""
        now = time.monotonic()
        if now - command.last_progress < 1.0:
            return
        command.last_progress = now
        feedback = message.feedback
        try:
            detail = json.loads(feedback.detail_json) if feedback.detail_json else {}
        except json.JSONDecodeError:
            detail = {}
        if 'distance_remaining_m' in detail:
            text = (f"{name}: {detail['distance_remaining_m']:.1f} m to go, about "
                    f"{detail.get('eta_s', 0.0):.0f} s")
        else:
            text = f'{name}: {feedback.phase.lower()}'
        self._feedback(command, 'EXECUTING', text, name, step)

    # -- helpers --------------------------------------------------------------------------

    @staticmethod
    def _feedback(command: _Command, stage: str, message: str, skill: str, step: int) -> None:
        command.goal_handle.publish_feedback(ExecuteCommand.Feedback(
            stage=stage, message=message, skill=skill, step=step))

    @staticmethod
    def _wait_future(command: _Command, future: Future, timeout_s: float) -> bool:
        """Block this thread until `future` is done (False on timeout). The response is
        delivered by another executor thread, so this cannot deadlock the way
        spin_until_future_complete inside a callback would."""
        future.add_done_callback(lambda _f: command.wake.set())
        deadline = time.monotonic() + timeout_s
        while not future.done():
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return False
            command.wait(min(POLL_S, remaining))
        return True

    def _history(self, session_id: str) -> list[dict]:
        with self._lock:
            exchanges = list(self._sessions.get(session_id, []))
        return [message for exchange in exchanges for message in exchange]

    def _remember(self, session_id: str, exchange: list[dict]) -> None:
        """Keep a finished exchange. Only complete ones get here: an exchange cut short by
        a cancel or a guard can end in tool calls without results, which providers reject."""
        keep = self._param('agent.history_turns')
        with self._lock:
            exchanges = self._sessions.setdefault(session_id, [])
            self._sessions.move_to_end(session_id)
            exchanges.append(exchange)
            if keep == 0:
                exchanges.clear()
            else:
                del exchanges[:-keep]
            while len(self._sessions) > MAX_SESSIONS:
                self._sessions.popitem(last=False)


def _cancel_if_accepted(future: Future) -> None:
    """Done-callback for a goal request we stopped waiting for: cancel it if accepted."""
    handle = future.result()
    if handle is not None and handle.accepted:
        handle.cancel_goal_async()


def _try_cancel(handle) -> None:
    """Send a cancel; at shutdown the ROS context may already be gone, which is fine."""
    try:
        handle.cancel_goal_async()
    except Exception:  # noqa: BLE001  best effort only
        pass


def _canonical(arguments: str) -> str:
    """Arguments in a canonical form, so {"a":1} and { "a": 1 } count as the same call."""
    try:
        return json.dumps(json.loads(arguments or '{}'), sort_keys=True)
    except json.JSONDecodeError:
        return arguments


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    try:
        node = LlmAgent()
    except (ValueError, OSError, LookupError, ParameterException) as error:
        rclpy.logging.get_logger('llm_agent').fatal(f'Cannot start: {error}')
        rclpy.try_shutdown()
        raise SystemExit(1) from None
    executor = MultiThreadedExecutor(num_threads=8)
    executor.add_node(node)
    try:
        executor.spin()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass                  # Ctrl-C, or the launch system shut the context down
    except Exception:
        # rclpy shutdown race: Ctrl-C can shut the context down between the executor's
        # ok() check and its next wait, which then raises RCLError ("context is not
        # valid") instead of ExternalShutdownException. Only a real error if still ok.
        if rclpy.ok():
            raise
    finally:
        node.stop_goals()     # before shutdown(), which joins the executor's threads
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
