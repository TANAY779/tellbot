"""ask: send one command to llm_agent and print what happens (plan section 5.9).

    ros2 run tellbot_agent ask "go to the kitchen"
    ros2 run tellbot_agent ask --session s-20261129-170102-a1b2 "now go to the office"

Prints the agent's feedback as it arrives, then the outcome, the reply, the counters and
the trace file. Exit code 0 when the outcome is SUCCEEDED, 1 otherwise, 2 if llm_agent
is not running.

Ctrl-C cancels the command: llm_agent cancels its running skill, skill_server cancels the
Nav2 goal and the robot stops. ask then waits up to 5 s for the CANCELED result. A second
Ctrl-C quits at once.
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
from pathlib import Path

import rclpy
from action_msgs.msg import GoalStatus
from rclpy.action import ActionClient
from rclpy.node import Node
from rclpy.signals import SignalHandlerOptions
from rclpy.task import Future

from tellbot_interfaces.action import ExecuteCommand

OUTCOMES = {0: 'SUCCEEDED', 1: 'REFUSED', 2: 'NEEDS_CLARIFICATION', 3: 'NEEDS_CONFIRMATION',
            4: 'FAILED', 5: 'CANCELED'}


def _parse(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog='ask', description='Send one command to llm_agent.')
    parser.add_argument('text', nargs='+', help='the command, e.g. "go to the kitchen"')
    parser.add_argument('--session', default='', help='continue this session (default: new)')
    parser.add_argument('--dry-run', action='store_true', help='plan only (later phase)')
    parser.add_argument('--timeout', type=float, default=900.0,
                        help='seconds to wait for the result (default 900)')
    parser.add_argument('--runs-dir', default='~/tellbot/runs',
                        help='where llm_agent writes traces, to print the trace file path')
    return parser.parse_args(argv)


def _spin_until(node: Node, future: Future, deadline: float) -> bool:
    """Spin until the future is done. False if past the deadline."""
    while not future.done():
        if time.monotonic() > deadline:
            return False
        rclpy.spin_once(node, timeout_sec=0.05)
    return True


def main() -> int:
    args = _parse(rclpy.utilities.remove_ros_args(sys.argv)[1:])
    # Our own SIGINT handling. rclpy's default handler would shut the ROS context down on
    # Ctrl-C, and then the cancel request could not be sent any more.
    rclpy.init(signal_handler_options=SignalHandlerOptions.NO)
    interrupted: list[int] = []

    def on_sigint(_signum, _frame) -> None:
        interrupted.append(1)
        if len(interrupted) > 1:
            print('\nsecond Ctrl-C: quitting without waiting', flush=True)
            raise SystemExit(130)

    # Installed explicitly, so it also works when the shell started us with SIGINT ignored
    # (background jobs of a non-interactive shell inherit "ignore SIGINT").
    signal.signal(signal.SIGINT, on_sigint)

    node = rclpy.create_node('tellbot_ask')
    client = ActionClient(node, ExecuteCommand, 'llm_agent/execute_command')
    try:
        return _ask(node, client, args, interrupted)
    finally:
        client.destroy()
        node.destroy_node()
        rclpy.try_shutdown()


def _ask(node: Node, client: ActionClient, args: argparse.Namespace,
         interrupted: list[int]) -> int:
    if not client.wait_for_server(timeout_sec=5.0):
        print('llm_agent is not running (no /llm_agent/execute_command action).')
        return 2

    def on_feedback(message) -> None:
        feedback = message.feedback
        print(f'[{feedback.stage}] {feedback.message}', flush=True)

    if interrupted:
        print('interrupted before the command was sent; nothing was sent.')
        return 130
    goal = ExecuteCommand.Goal(text=' '.join(args.text), session_id=args.session,
                               dry_run=args.dry_run)
    deadline = time.monotonic() + args.timeout
    send_future = client.send_goal_async(goal, feedback_callback=on_feedback)
    # Wait for the acceptance even if Ctrl-C comes now: the goal is already on its way,
    # and only an accepted goal handle can be cancelled.
    if not _spin_until(node, send_future, time.monotonic() + 10.0):
        print('llm_agent did not answer the goal request within 10 s.')
        return 1
    handle = send_future.result()
    if not handle.accepted:
        print('llm_agent rejected the command.')
        return 1

    result_future = handle.get_result_async()
    cancel_deadline = None
    next_server_check = time.monotonic() + 1.0
    while not result_future.done():
        if time.monotonic() > next_server_check:
            next_server_check = time.monotonic() + 1.0
            if not client.server_is_ready():
                # llm_agent stopped (e.g. its launch was shut down) and can't answer any more.
                print('\nllm_agent went away before answering; the outcome is unknown.')
                return 1
        if cancel_deadline is None and (interrupted or time.monotonic() > deadline):
            print('\n^C: cancelling the command...' if interrupted else
                  f'\nno result after {args.timeout:.0f} s: cancelling the command...',
                  flush=True)
            handle.cancel_goal_async()
            cancel_deadline = time.monotonic() + 5.0
        if cancel_deadline is not None and time.monotonic() > cancel_deadline:
            print('llm_agent did not confirm the cancel within 5 s.')
            return 1
        rclpy.spin_once(node, timeout_sec=0.05)

    response = result_future.result()
    result = response.result
    outcome = OUTCOMES.get(result.outcome, str(result.outcome))
    if result.outcome == ExecuteCommand.Result.SUCCEEDED \
            and response.status != GoalStatus.STATUS_SUCCEEDED:
        # rclpy sends an EMPTY result when the server crashes, and empty reads as
        # outcome 0 = SUCCEEDED. The goal status tells the truth.
        print(f'outcome: FAILED (llm_agent ended the goal with status {response.status} '
              'and no result)')
        return 1
    print(f'outcome: {outcome}')
    print(f'reply:   {result.reply}')
    print(f'stats:   {_count(result.llm_calls, "LLM call")}, '
          f'{_count(result.skill_calls, "skill call")}, tokens '
          f'{result.prompt_tokens} in / {result.completion_tokens} out, LLM '
          f'{result.llm_time_s:.2f} s, total {result.total_time_s:.1f} s, '
          f'cost ${result.cost_usd:.4f}')
    print(f'session: {result.session_id}   trace: {result.trace_id}')
    runs = Path(args.runs_dir).expanduser()
    matches = sorted(runs.glob(f'*/{result.session_id}/{result.trace_id}.jsonl'))
    if matches:
        print(f'trace file: {matches[-1]}')
    return 0 if result.outcome == ExecuteCommand.Result.SUCCEEDED else 1


def _count(n: int, noun: str) -> str:
    return f'{n} {noun}' + ('' if n == 1 else 's')


def entry() -> None:
    sys.exit(main())


if __name__ == '__main__':
    entry()
