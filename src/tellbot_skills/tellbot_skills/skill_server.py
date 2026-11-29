"""skill_server: the only node that can move the robot (plan sections 5.1, 5.5, 5.6, 5.11).

Serves
  /skill_server/execute_skill    tellbot_interfaces/action/ExecuteSkill
  /skill_server/describe_skills  tellbot_interfaces/srv/DescribeSkills
Uses
  /navigate_to_pose              nav2_msgs/action/NavigateToPose (fake_tb4, or real Nav2 later)
  /tf                            map -> base_link, for the robot pose

Every call takes the same path: JSON -> Pydantic model -> validator -> (motion slot) -> run.
The LLM process (llm_agent) can only reach the robot through here, which makes this node a
real trust boundary: whatever the model asks for, only validated skills with grounded,
known places ever reach Nav2.

Threads (MultiThreadedExecutor, plan 5.11):
  - the action server is in a ReentrantCallbackGroup, so a read skill can run while a
    motion is in progress, and a cancel request is handled while a goal executes;
  - the Nav2 action client and the describe service each have their own
    MutuallyExclusiveCallbackGroup, so their responses are delivered on other threads
    while an execute callback blocks waiting for them;
  - waits use futures + threading.Event, never spin_until_future_complete in a callback.

Run (normally via `ros2 launch tellbot_bringup bringup.launch.py`):
  ros2 run tellbot_skills skill_server
Try a skill without any LLM:
  ros2 action send_goal --feedback /skill_server/execute_skill \\
    tellbot_interfaces/action/ExecuteSkill "{skill: navigate_to, args_json: '{\\"place\\": \\"kitchen\\"}'}"
"""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import dataclass, field

import rclpy
from action_msgs.msg import GoalStatus
from geometry_msgs.msg import PoseStamped
from nav2_msgs.action import NavigateToPose
from rcl_interfaces.msg import FloatingPointRange, ParameterDescriptor
from rclpy.action import ActionClient, ActionServer, CancelResponse, GoalResponse
from rclpy.action.server import ServerGoalHandle
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.duration import Duration
from rclpy.exceptions import ParameterException
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.node import Node
from rclpy.task import Future
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

from tellbot_interfaces.action import ExecuteSkill
from tellbot_interfaces.srv import DescribeSkills

from .occupancy import resolve_path
from .skills import REGISTRY, SkillKind
from .validator import Decision, RobotState, check, load_rules, rules_summary
from .world import Place, World, WorldError

Result = ExecuteSkill.Result      # status constants: SUCCEEDED, REFUSED, FAILED, CANCELED
MAP_FRAME = 'map'
BASE_FRAME = 'base_link'
POLL_S = 0.05                     # how often a waiting execute thread re-checks cancel/deadline
STALE_TF_S = 1.0                  # a pose older than this is not reported as current


@dataclass
class Outcome:
    """What a skill run produced; becomes the ExecuteSkill result."""

    status: int
    reason_code: str = ''
    message: str = ''
    data: dict = field(default_factory=dict)


class _GoalContext:
    """Flags shared by one goal's execute thread, the cancel callback and shutdown."""

    def __init__(self, goal_handle: ServerGoalHandle, shutdown: threading.Event) -> None:
        self.goal_handle = goal_handle
        self.shutdown = shutdown          # set once for the whole node by stop_goals()
        self.wake = threading.Event()     # set to wake the execute thread early
        self.done = threading.Event()     # set when the execute thread has finished
        self.cancel_flag = False          # set by our cancel callback

    def cancel_requested(self) -> bool:
        # The flag is set inside the cancel callback; rclpy switches the goal to CANCELING
        # only after that callback returns. Checking both reacts to whichever comes first.
        return self.cancel_flag or self.goal_handle.is_cancel_requested

    def stop_reason(self) -> str | None:
        if self.cancel_requested():
            return 'canceled'
        if self.shutdown.is_set():
            return 'shutdown'
        return None

    def wait(self, timeout_s: float) -> None:
        self.wake.wait(timeout_s)
        self.wake.clear()


def _cancel_if_accepted(future: Future) -> None:
    """Done-callback for a goal request we stopped waiting for: cancel it if accepted."""
    handle = future.result()
    if handle is not None and handle.accepted:
        handle.cancel_goal_async()


def yaw_to_quaternion(yaw: float) -> tuple[float, float, float, float]:
    """(x, y, z, w) of a rotation by `yaw` radians about +z: half-angle sine and cosine."""
    return 0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)


def quaternion_to_yaw(x: float, y: float, z: float, w: float) -> float:
    return math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))


class SkillServer(Node):

    def __init__(self) -> None:
        super().__init__('skill_server')
        self._declare_parameters()
        world_file = resolve_path(self._param('world_file'))
        rules_file = resolve_path(self._param('rules_file'))
        self._world = World.load(world_file)          # raises WorldError on any bad place
        self._rules = load_rules(rules_file)          # raises ValueError on a bad file
        self._rules_summary = rules_summary(self._rules)

        self._lock = threading.Lock()                 # guards _busy_with and _goals
        self._busy_with: str | None = None            # the motion skill running now
        self._goals: dict[bytes, _GoalContext] = {}
        self._shutting_down = threading.Event()

        # TF: the listener's subscriptions live in their own reentrant group (tf2_ros does
        # this), so lookups can wait for data while other callbacks run.
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self)

        self._nav_group = MutuallyExclusiveCallbackGroup()
        self._nav_client = ActionClient(self, NavigateToPose, 'navigate_to_pose',
                                        callback_group=self._nav_group)
        self._describe_service = self.create_service(
            DescribeSkills, '~/describe_skills', self._on_describe,
            callback_group=MutuallyExclusiveCallbackGroup())
        self._action_server = ActionServer(
            self, ExecuteSkill, '~/execute_skill',
            execute_callback=self._execute,
            goal_callback=lambda _goal: GoalResponse.ACCEPT,   # checks happen in _execute,
            cancel_callback=self._on_cancel,                   # so refusals carry a reason
            callback_group=ReentrantCallbackGroup())

        places = ', '.join(self._world.visible_ids())
        self.get_logger().info(
            f'skill_server ready: skills [{", ".join(REGISTRY)}], places [{places}], '
            f'world {world_file}')

    # -- parameters ------------------------------------------------------------------

    def _declare_parameters(self) -> None:
        def floats(name, default, low, high, text):
            self.declare_parameter(name, default, ParameterDescriptor(
                description=text, read_only=True,
                floating_point_range=[FloatingPointRange(from_value=low, to_value=high)]))

        self.declare_parameter('world_file', 'tellbot_bringup/config/world_depot.yaml',
                               ParameterDescriptor(read_only=True, description=(
                                   "World model yaml: absolute path or '<package>/<path>'.")))
        self.declare_parameter('rules_file', 'tellbot_bringup/config/rules.yaml',
                               ParameterDescriptor(read_only=True, description=(
                                   "Validator rules yaml: absolute path or '<package>/<path>'.")))
        floats('nav.server_wait_s', 2.0, 0.0, 30.0,
               'Seconds to wait for /navigate_to_pose to appear before NAV2_UNAVAILABLE.')
        floats('nav.timeout_min_s', 60.0, 5.0, 3600.0,
               'Shortest navigation timeout, seconds.')
        floats('nav.timeout_factor', 3.0, 1.0, 20.0,
               'Timeout = max(timeout_min_s, factor * straight-line distance / nominal speed).')
        floats('nav.nominal_speed_mps', 0.26, 0.01, 2.0,
               'Expected cruise speed for the timeout estimate (TB4 cap 0.26 m/s).')

    def _param(self, name: str):
        return self.get_parameter(name).value

    # -- DescribeSkills -------------------------------------------------------------------

    def _on_describe(self, _request: DescribeSkills.Request,
                     response: DescribeSkills.Response) -> DescribeSkills.Response:
        response.skills_json = json.dumps([spec.describe() for spec in REGISTRY.values()])
        response.places_json = json.dumps(self._world.describe_places())
        response.place_ids = self._world.visible_ids()
        response.rules_summary = self._rules_summary
        return response

    # -- ExecuteSkill ---------------------------------------------------------------------

    def _on_cancel(self, goal_handle: ServerGoalHandle) -> CancelResponse:
        # rclpy's default cancel callback REJECTS every cancel; accepting is opt-in.
        with self._lock:
            ctx = self._goals.get(bytes(goal_handle.goal_id.uuid))
        if ctx is not None:
            ctx.cancel_flag = True
            ctx.wake.set()                 # wake the execute thread now, not at its next poll
        return CancelResponse.ACCEPT

    def _execute(self, goal_handle: ServerGoalHandle) -> ExecuteSkill.Result:
        request = goal_handle.request
        key = bytes(goal_handle.goal_id.uuid)
        ctx = _GoalContext(goal_handle, self._shutting_down)
        started = time.monotonic()
        claimed_motion = False
        with self._lock:
            self._goals[key] = ctx
        try:
            goal_handle.publish_feedback(ExecuteSkill.Feedback(phase='VALIDATING'))
            with self._lock:
                # Check and claim the motion slot under one lock, so two motions that
                # arrive together can't both pass the "not busy" check.
                decision = check(request.skill, request.args_json, self._world,
                                 RobotState(busy_with=self._busy_with))
                if decision.approved and REGISTRY[request.skill].kind is SkillKind.MOTION:
                    self._busy_with = request.skill
                    claimed_motion = True
            self._log_decision(request, decision)
            if not decision.approved:
                outcome = Outcome(Result.REFUSED, decision.reason_code, decision.message,
                                  decision.data)
            else:
                goal_handle.publish_feedback(ExecuteSkill.Feedback(phase='EXECUTING'))
                outcome = self._run(ctx, request.skill, decision)
        except Exception as error:  # noqa: BLE001  any bug must still yield an explicit FAILED
            # Without this, rclpy would abort the goal with an EMPTY result, and an empty
            # ExecuteSkill.Result reads as status 0 = SUCCEEDED.
            self.get_logger().error(f'{request.skill} crashed: {error!r}')
            outcome = Outcome(Result.FAILED, 'INTERNAL_ERROR', f'skill_server error: {error}')
        finally:
            with self._lock:
                if claimed_motion:
                    self._busy_with = None
                self._goals.pop(key, None)
        try:
            return self._finish(ctx, request, outcome, time.monotonic() - started)
        finally:
            ctx.done.set()

    def stop_goals(self) -> None:
        """Make running skills stop and return, so the executor's threads can end.

        MultiThreadedExecutor.shutdown() joins its worker threads, and a navigate_to holds
        one for the whole drive. Without this, Ctrl-C would wait for the navigation
        timeout. Each running navigate_to also sends Nav2 a cancel (best effort: the ROS
        context may already be shutting down).
        """
        self._shutting_down.set()
        with self._lock:
            running = list(self._goals.values())
        for ctx in running:
            ctx.wake.set()
        for ctx in running:
            ctx.done.wait(1.5)

    def _log_decision(self, request: ExecuteSkill.Goal, decision: Decision) -> None:
        verdict = 'APPROVED' if decision.approved else f'REFUSED {decision.reason_code}'
        self.get_logger().info(
            f'decision [{request.request_id or "-"}] {request.skill} {request.args_json or "{}"}'
            f' -> {verdict} (rule {decision.rule})')

    def _finish(self, ctx: _GoalContext, request: ExecuteSkill.Goal, outcome: Outcome,
                elapsed_s: float) -> ExecuteSkill.Result:
        """Set the goal's final state and build the result (the return value is what the
        client receives). SUCCEEDED -> succeed; CANCELED after a cancel request -> canceled;
        everything else (refused, failed, cancelled by someone else) -> abort."""
        goal_handle = ctx.goal_handle
        try:
            if outcome.status == Result.SUCCEEDED:
                goal_handle.succeed()
            elif outcome.status == Result.CANCELED and ctx.cancel_requested():
                # canceled() is only legal once rclpy has moved the goal to CANCELING, which
                # happens right after our cancel callback returns. Wait briefly for it.
                deadline = time.monotonic() + 1.0
                while not goal_handle.is_cancel_requested and time.monotonic() < deadline:
                    ctx.wait(0.01)
                if goal_handle.is_cancel_requested:
                    goal_handle.canceled()
                else:
                    goal_handle.abort()
            else:
                goal_handle.abort()
        except Exception:  # noqa: BLE001
            # At shutdown the ROS context may already be gone, so the new goal status
            # cannot be published. Anything else is a real bug: let it surface.
            if not self._shutting_down.is_set():
                raise
            outcome.message += ' (status not sent: shutting down)'
        status_name = {Result.SUCCEEDED: 'SUCCEEDED', Result.REFUSED: 'REFUSED',
                       Result.FAILED: 'FAILED', Result.CANCELED: 'CANCELED'}[outcome.status]
        self.get_logger().info(
            f'result [{request.request_id or "-"}] {request.skill}: {status_name}'
            f'{" " + outcome.reason_code if outcome.reason_code else ""} in {elapsed_s:.1f} s:'
            f' {outcome.message}')
        return Result(status=outcome.status, reason_code=outcome.reason_code,
                      message=outcome.message, data_json=json.dumps(outcome.data))

    def _run(self, ctx: _GoalContext, skill: str, decision: Decision) -> Outcome:
        if skill == 'navigate_to':
            return self._navigate_to(ctx, decision.place)
        if skill == 'list_places':
            places = self._world.describe_places()
            return Outcome(Result.SUCCEEDED, '',
                           'Known places: ' + ', '.join(p['id'] for p in places) + '.',
                           {'places': places})
        if skill == 'get_robot_state':
            return self._get_robot_state()
        raise RuntimeError(f'skill {skill} is registered but has no runner')

    # -- skills ---------------------------------------------------------------------------

    def _robot_pose(self) -> tuple[float, float, float] | None:
        """(x, y, yaw) of base_link in map from TF, or None if TF has no answer.

        Asks TF for the pose at the current time and waits up to 0.3 s for it, instead of
        taking whatever is newest in the buffer: "newest" can be old if TF delivery lagged
        (seen once in Phase 1: a navigate_to result reported a yaw about 0.8 s old).
        Falls back to the newest transform if no fresh one arrives, e.g. TF stopped.
        """
        try:
            tf = self._tf_buffer.lookup_transform(MAP_FRAME, BASE_FRAME, self.get_clock().now(),
                                                  timeout=Duration(seconds=0.3))
        except TransformException:
            try:
                tf = self._tf_buffer.lookup_transform(MAP_FRAME, BASE_FRAME, Time())
            except TransformException as error:
                self.get_logger().warning(f'No transform {MAP_FRAME} -> {BASE_FRAME}: {error}')
                return None
            # tf2 keeps the last sample forever: refuse to call an old one "current".
            age = (self.get_clock().now() - Time.from_msg(tf.header.stamp)).nanoseconds / 1e9
            if age > STALE_TF_S:
                self.get_logger().warning(
                    f'Newest {MAP_FRAME} -> {BASE_FRAME} transform is {age:.1f} s old; '
                    'treating the pose as unknown')
                return None
        t, q = tf.transform.translation, tf.transform.rotation
        return t.x, t.y, quaternion_to_yaw(q.x, q.y, q.z, q.w)

    def _pose_data(self) -> dict | None:
        pose = self._robot_pose()
        if pose is None:
            return None
        x, y, yaw = pose
        return {'frame': MAP_FRAME, 'x': round(x, 2), 'y': round(y, 2),
                'yaw_deg': round(math.degrees(yaw), 1)}

    def _get_robot_state(self) -> Outcome:
        pose = self._pose_data()
        if pose is None:
            return Outcome(Result.FAILED, 'TF_UNAVAILABLE',
                           f'The robot pose is unknown: no recent transform {MAP_FRAME} -> '
                           f'{BASE_FRAME}.',
                           {'hint': 'Tell the operator the robot is not localized.'})
        near, distance = self._world.nearest_place(pose['x'], pose['y'])
        data = dict(pose, nearest_place=near.id, nearest_place_distance_m=round(distance, 2))
        return Outcome(Result.SUCCEEDED, '',
                       f"Robot at x={pose['x']:.2f} m, y={pose['y']:.2f} m, yaw "
                       f"{pose['yaw_deg']:.0f} deg in the map frame; nearest place "
                       f'{near.id}, {distance:.1f} m away.', data)

    def _navigate_to(self, ctx: _GoalContext, place: Place) -> Outcome:
        if not self._nav_client.wait_for_server(timeout_sec=self._param('nav.server_wait_s')):
            return Outcome(Result.FAILED, 'NAV2_UNAVAILABLE',
                           'The navigation action /navigate_to_pose is not available, so the '
                           'robot cannot drive.',
                           {'hint': 'Tell the operator that navigation is not running.'})
        start = self._robot_pose()
        distance = (math.hypot(place.pose.x - start[0], place.pose.y - start[1])
                    if start is not None else None)
        timeout_s = self._nav_timeout(distance)

        goal = NavigateToPose.Goal()
        goal.pose = PoseStamped()
        goal.pose.header.frame_id = MAP_FRAME
        goal.pose.header.stamp = self.get_clock().now().to_msg()
        goal.pose.pose.position.x = place.pose.x
        goal.pose.pose.position.y = place.pose.y
        (goal.pose.pose.orientation.x, goal.pose.pose.orientation.y,
         goal.pose.pose.orientation.z, goal.pose.pose.orientation.w) = yaw_to_quaternion(
             place.pose.yaw)
        self.get_logger().info(
            f'navigate_to {place.id}: goal ({place.pose.x:.2f}, {place.pose.y:.2f}, '
            f'{place.pose.yaw_deg:.0f} deg), {distance if distance is not None else float("nan"):.1f} m '
            f'away, timeout {timeout_s:.0f} s')

        if ctx.stop_reason() is not None:      # cancelled while we were getting ready
            return Outcome(Result.CANCELED, 'CANCELED',
                           f'Cancelled before the robot started moving to {place.id}.',
                           {'place': place.id})
        progress = {'initial': distance}
        send_future = self._nav_client.send_goal_async(
            goal, feedback_callback=lambda msg: self._on_nav_feedback(ctx, place, progress, msg))
        if not self._wait_future(send_future, ctx, timeout_s=5.0):
            # Never drop a goal untracked: if Nav2 accepts it late, cancel it at once, or
            # the robot would drive while we report failure and free the motion slot.
            send_future.add_done_callback(_cancel_if_accepted)
            return Outcome(Result.FAILED, 'NAV2_UNAVAILABLE',
                           'Navigation did not answer the goal request within 5 s.')
        nav_handle = send_future.result()
        if nav_handle is None or not nav_handle.accepted:
            return Outcome(Result.FAILED, 'NAV2_REJECTED',
                           f'Navigation rejected the goal to {place.id}.')

        result_future = nav_handle.get_result_async()
        result_future.add_done_callback(lambda _f: ctx.wake.set())
        # Skill timeouts use the node clock (plan 5.11), so they stay right under sim time.
        deadline = self.get_clock().now() + Duration(seconds=timeout_s)
        stop_reason = None
        while not result_future.done():
            stop_reason = ctx.stop_reason()
            if stop_reason is None and self.get_clock().now() > deadline:
                stop_reason = 'timeout'
            if stop_reason is not None:
                break
            ctx.wait(POLL_S)

        if stop_reason is not None:
            # Cancel the Nav2 goal, then wait (bounded) for Nav2 to confirm the goal has
            # ended, so we only say "stopped" when it is true. A dead server must not hang
            # us, and at shutdown nobody spins any more, so the wait is short there.
            try:
                nav_handle.cancel_goal_async()
            except Exception as error:  # noqa: BLE001  shutdown: the context may be gone
                self.get_logger().warning(f'could not send the Nav2 cancel: {error!r}')
            give_up = time.monotonic() + (0.5 if stop_reason == 'shutdown' else 3.0)
            while not result_future.done() and time.monotonic() < give_up:
                ctx.wait(POLL_S)
            data = {'place': place.id, 'pose': self._pose_data()}
            if not result_future.done():
                return Outcome(Result.FAILED, 'CANCEL_UNCONFIRMED',
                               f'Navigation to {place.id} was told to stop, but Nav2 did not '
                               'confirm it; the robot may still be moving.', data)
            if result_future.result().status == GoalStatus.STATUS_CANCELED:
                if stop_reason == 'canceled':
                    return Outcome(Result.CANCELED, 'CANCELED',
                                   f'Cancelled on request; the robot stopped on its way to '
                                   f'{place.id}.', data)
                if stop_reason == 'shutdown':
                    return Outcome(Result.FAILED, 'SHUTDOWN',
                                   'skill_server is shutting down; the robot was stopped.',
                                   data)
                return Outcome(Result.FAILED, 'TIMEOUT',
                               f'Navigation to {place.id} took longer than {timeout_s:.0f} s '
                               'and was stopped.', data)
            # The goal ended some other way (it arrived, or failed) before the cancel
            # landed: report what really happened.

        response = result_future.result()        # GetResult response: .status and .result
        data = {'place': place.id, 'pose': self._pose_data()}
        if response.status == GoalStatus.STATUS_SUCCEEDED:
            return Outcome(Result.SUCCEEDED, '', f'Arrived at {place.id}.', data)
        if response.status == GoalStatus.STATUS_CANCELED:
            return Outcome(Result.CANCELED, 'CANCELED',
                           f'Navigation to {place.id} was cancelled by another client.', data)
        nav_result = response.result
        data.update(error_code=int(nav_result.error_code), error_msg=nav_result.error_msg,
                    hint='Tell the operator what failed. Do not retry the same goal more '
                         'than once.')
        return Outcome(Result.FAILED, 'NAV2_ABORTED',
                       f'Navigation to {place.id} failed: '
                       f'{nav_result.error_msg or "no reason given"} '
                       f'(Nav2 error {nav_result.error_code}).', data)

    def _nav_timeout(self, distance: float | None) -> float:
        minimum = self._param('nav.timeout_min_s')
        if distance is None:
            return 10.0 * minimum               # no pose yet: be generous, still bounded
        return max(minimum, self._param('nav.timeout_factor') * distance
                   / self._param('nav.nominal_speed_mps'))

    def _on_nav_feedback(self, ctx: _GoalContext, place: Place, progress: dict,
                         message: NavigateToPose.Impl.FeedbackMessage) -> None:
        """Relay Nav2 feedback (distance, ETA) as ExecuteSkill feedback."""
        feedback = message.feedback
        remaining = float(feedback.distance_remaining)
        if not progress['initial']:
            progress['initial'] = remaining
        initial = progress['initial']
        fraction = 1.0 - remaining / initial if initial and initial > 1e-6 else 1.0
        eta = feedback.estimated_time_remaining
        ctx.goal_handle.publish_feedback(ExecuteSkill.Feedback(
            phase='EXECUTING', progress=max(0.0, min(1.0, fraction)),
            detail_json=json.dumps({'place': place.id,
                                    'distance_remaining_m': round(remaining, 2),
                                    'eta_s': round(eta.sec + eta.nanosec * 1e-9, 1)})))

    # -- helpers --------------------------------------------------------------------------

    @staticmethod
    def _wait_future(future: Future, ctx: _GoalContext, timeout_s: float) -> bool:
        """Block this executor thread until `future` is done; False on timeout.

        The response is delivered by another executor thread (the client has its own
        callback group), which is why this cannot deadlock the way
        spin_until_future_complete inside a callback would.
        """
        future.add_done_callback(lambda _f: ctx.wake.set())
        deadline = time.monotonic() + timeout_s
        while not future.done():
            remaining = deadline - time.monotonic()
            if remaining <= 0.0:
                return False
            ctx.wait(min(POLL_S, remaining))
        return True


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    try:
        node = SkillServer()
    except (WorldError, ValueError, OSError, LookupError, ParameterException) as error:
        rclpy.logging.get_logger('skill_server').fatal(f'Cannot start: {error}')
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
