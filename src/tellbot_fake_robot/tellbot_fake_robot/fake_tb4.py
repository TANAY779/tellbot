#!/usr/bin/env python3
"""fake_tb4: a pure-Python stand-in for a TurtleBot 4 running Nav2 (tier 1, plan sections 4.4-4.5).

Phase 1 subset. It serves the same names, types and QoS as the real robot, so a client
cannot tell the difference:
  /navigate_to_pose  nav2_msgs/action/NavigateToPose     turn toward the goal, drive straight,
                                                         turn to the goal yaw; feedback at 5 Hz
  /odom              nav_msgs/msg/Odometry               20 Hz, BEST_EFFORT, depth 5
  /tf                map->odom and odom->base_link       20 Hz (nothing on /tf_static)
  /battery_state     sensor_msgs/msg/BatteryState        1 Hz, BEST_EFFORT, static in Phase 1
  /dock_status       irobot_create_msgs/msg/DockStatus   1 Hz, BEST_EFFORT, static in Phase 1
  /initialpose       (subscribed) moves the robot the way AMCL re-localises it

Goals are checked against the TB4 depot map when they start, as Nav2's planner would:
outside the map -> ABORTED 204, on or within robot_radius of a wall -> ABORTED 206.
There is no path planning yet: the robot drives in a straight line, through walls if needed.
Not in Phase 1: spin, drive_on_heading, backup, dock/undock, battery model, faults,
time_scale, /clock, /cmd_vel.

Docking: the real TB4 spawns docked, but Phase 1 has no undock skill. So the fake starts
UNDOCKED at the spawn pose by default (start_docked:=false) and reports that on /dock_status.

Run:  ros2 run tellbot_fake_robot fake_tb4
      ros2 run tellbot_fake_robot fake_tb4 --ros-args -p initial_pose.x:=1.0 -p start_docked:=true
      (float parameters need a decimal point: initial_pose.x:=1 is an integer and is refused)
Try:  ros2 action send_goal --feedback /navigate_to_pose nav2_msgs/action/NavigateToPose \
        "{pose: {header: {frame_id: map}, pose: {position: {x: -2.0, y: 1.0}, orientation: {w: 1.0}}}}"
      ros2 run tf2_ros tf2_echo map base_link
"""
import math
import threading
import time
from dataclasses import dataclass, field

import rclpy
from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped, Quaternion, TransformStamped
from irobot_create_msgs.msg import DockStatus
from nav2_msgs.action import ComputePathToPose, NavigateToPose
from nav_msgs.msg import Odometry
from rcl_interfaces.msg import FloatingPointRange, ParameterDescriptor
from rclpy.action import ActionServer, CancelResponse, GoalResponse
from rclpy.action.server import ServerGoalHandle
from rclpy.callback_groups import MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup
from rclpy.clock import Clock, ClockType
from rclpy.duration import Duration
from rclpy.exceptions import ParameterException
from rclpy.executors import ExternalShutdownException, MultiThreadedExecutor
from rclpy.logging import get_logger
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from rclpy.time import Time
from sensor_msgs.msg import BatteryState
from tf2_ros import TransformBroadcaster

from tellbot_fake_robot.occupancy import OCCUPIED, OccupancyMap, resolve_path

# In Jazzy, NavigateToPose's result only defines NONE = 0. bt_navigator passes on the
# error codes of the BT node that failed; the planner's codes live in ComputePathToPose.
TF_ERROR = ComputePathToPose.Result.TF_ERROR                    # 202
GOAL_OUTSIDE_MAP = ComputePathToPose.Result.GOAL_OUTSIDE_MAP    # 204
GOAL_OCCUPIED = ComputePathToPose.Result.GOAL_OCCUPIED          # 206

LOOP_PERIOD_S = 0.05      # the execute loop re-checks cancel/preempt at least this often
FEEDBACK_PERIOD_S = 0.2   # 5 Hz feedback
PREEMPT_WAIT_S = 2.0      # longest wait for a preempted goal's execute callback to return
ARRIVE_DIST_M = 0.01      # goal closer than this: skip the drive, only turn to the goal yaw
REALIGN_RAD = 0.3         # heading error that makes the robot stop and turn again
HEADING_GAIN = 2.0        # [1/s] small steering correction while driving
MAX_TICK_DT_S = 0.25      # longest step integrated at once, so a stalled process can't teleport

Pose2D = tuple[float, float, float]   # (x, y, yaw): a pose, or a 2D transform between frames


def normalize_angle(angle: float) -> float:
    """Wrap an angle to (-pi, pi]."""
    angle = math.remainder(angle, 2.0 * math.pi)   # in [-pi, pi]
    return math.pi if angle <= -math.pi else angle


def yaw_to_quaternion(yaw: float) -> Quaternion:
    # A rotation by `yaw` about the z axis, written out to show what it is:
    # tf_transformations.quaternion_from_euler(0, 0, yaw) gives the same numbers.
    return Quaternion(x=0.0, y=0.0, z=math.sin(yaw / 2.0), w=math.cos(yaw / 2.0))


def quaternion_to_yaw(q: Quaternion) -> float:
    # yaw = atan2(2(wz + xy), 1 - 2(y^2 + z^2)) for a unit quaternion. The denominator
    # w^2 + x^2 - y^2 - z^2 equals 1 - 2(y^2 + z^2) when |q| = 1, and stays right when a
    # client sends a quaternion that isn't normalised, such as {z: 1.0, w: 1.0}.
    return math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                      q.w * q.w + q.x * q.x - q.y * q.y - q.z * q.z)


def compose(a: Pose2D, b: Pose2D) -> Pose2D:
    """Chain two 2D transforms: compose(map_T_odom, odom_T_base) = map_T_base."""
    ax, ay, ayaw = a
    bx, by, byaw = b
    c, s = math.cos(ayaw), math.sin(ayaw)
    return (ax + c * bx - s * by, ay + s * bx + c * by, normalize_angle(ayaw + byaw))


def inverse(a: Pose2D) -> Pose2D:
    """The transform that undoes `a`: compose(a, inverse(a)) is the identity."""
    x, y, yaw = a
    c, s = math.cos(yaw), math.sin(yaw)
    return (-c * x - s * y, s * x - c * y, normalize_angle(-yaw))


@dataclass(eq=False)       # compare runs by identity, never by value
class _GoalRun:
    """Book-keeping for one accepted NavigateToPose goal."""
    handle: ServerGoalHandle
    short_id: str                     # first 8 hex digits of the goal UUID, for logs
    wake: threading.Event = field(default_factory=threading.Event)  # cuts the loop's wait short
    done: threading.Event = field(default_factory=threading.Event)  # execute callback returned
    cancel_requested: bool = False    # set by our cancel callback
    abort_reason: str = ''            # set by preemption or /initialpose
    earlier: list['_GoalRun'] = field(default_factory=list)  # goals this one preempted


@dataclass(eq=False)
class _Motion:
    """What the tick steers toward. Belongs to exactly one goal run."""
    run: _GoalRun
    x: float                          # goal pose in map
    y: float
    yaw: float
    phase: str = 'turn_to_goal'       # -> 'drive' -> 'turn_final' -> 'arrived'


class FakeTb4(Node):
    def __init__(self) -> None:
        super().__init__('fake_tb4')

        # ---- Parameters: read once at startup. read_only, so `ros2 param set` says it
        # cannot change them, instead of seeming to work while nothing changes.
        map_spec = self._declare(
            'map_yaml', 'turtlebot4_navigation/maps/depot.yaml',
            'Map for the 204/206 goal checks: <package>/<path in its share dir>, or absolute.')
        x0 = self._declare('initial_pose.x', 0.0,
                           'Start x in map [m]. The default is the TB4 Gazebo spawn pose.',
                           (-1000.0, 1000.0))
        y0 = self._declare('initial_pose.y', 0.0, 'Start y in map [m].', (-1000.0, 1000.0))
        yaw0 = self._declare('initial_pose.yaw', 0.0,
                             'Start yaw in map [rad], counter-clockwise positive.',
                             (-math.pi, math.pi))
        self._docked = self._declare(
            'start_docked', False,
            'Value of is_docked and dock_visible on /dock_status. Default false: in Phase 1 '
            'the fake starts UNDOCKED at the spawn pose, because there is no undock skill '
            'until Phase 2.')
        self._v_max = self._declare('max_linear_speed', 0.26,
                                    'Top forward speed [m/s] (TB4 velocity smoother cap).',
                                    (0.01, 1.0))
        self._w_max = self._declare('max_angular_speed', 1.0,
                                    'Top turn rate [rad/s] (TB4 velocity smoother cap).',
                                    (0.1, 3.0))
        self._radius = self._declare(
            'robot_radius', 0.175,
            'Robot radius [m]. A goal with an occupied map cell this close aborts with 206.',
            (0.05, 0.5))
        self._battery = self._declare('battery.start', 0.9,
                                      'Charge on /battery_state, 0..1 (static in Phase 1).',
                                      (0.0, 1.0))
        rate_hz = self._declare('update_rate_hz', 20.0,
                                'Motion update and /odom + /tf publish rate [Hz].', (5.0, 100.0))

        map_path = resolve_path(map_spec)
        self._map = OccupancyMap.load(map_path)

        # ---- Robot state. Several threads touch it, so always hold self._lock.
        # True pose in map = map_T_odom (fixed until /initialpose) composed with the odometry
        # pose (integrated by the tick). That is exactly the TF chain map -> odom -> base_link.
        self._lock = threading.Lock()
        self._odom_pose: Pose2D = (0.0, 0.0, 0.0)
        self._map_T_odom: Pose2D = (x0, y0, normalize_angle(yaw0))
        self._motion: _Motion | None = None       # None = stand still
        self._runs: dict[bytes, _GoalRun] = {}    # goals whose execute callback hasn't returned
        self._shutting_down = False
        self._last_tick = time.monotonic()

        # ---- Threads. main() spins a MultiThreadedExecutor; callback groups decide what may
        # run at the same time:
        #  - the tick timer has a MutuallyExclusive group of its own, so it never queues
        #    behind another callback and /odom stays at 20 Hz;
        #  - the action server is Reentrant, so goal, cancel and result requests are served
        #    while goals are running;
        #  - each goal's execute callback runs as an executor task in its own worker thread
        #    (it blocks for the whole drive), outside any callback group;
        #  - the 1 Hz status timer and /initialpose use the node's default group.
        tick_group = MutuallyExclusiveCallbackGroup()
        action_group = ReentrantCallbackGroup()

        # Same QoS as the real robot's sensor-like topics (plan 4.4). A RELIABLE subscriber
        # gets nothing from a BEST_EFFORT publisher, so QoS mistakes show up here, early.
        sensor_qos = QoSProfile(reliability=ReliabilityPolicy.BEST_EFFORT,
                                durability=DurabilityPolicy.VOLATILE,
                                history=HistoryPolicy.KEEP_LAST, depth=5)
        self._odom_pub = self.create_publisher(Odometry, 'odom', sensor_qos)
        self._battery_pub = self.create_publisher(BatteryState, 'battery_state', sensor_qos)
        self._dock_pub = self.create_publisher(DockStatus, 'dock_status', sensor_qos)
        self._tf_broadcaster = TransformBroadcaster(self)   # /tf with tf2's default QoS

        self.create_subscription(
            PoseWithCovarianceStamped, 'initialpose', self._on_initial_pose,
            QoSProfile(reliability=ReliabilityPolicy.RELIABLE,
                       durability=DurabilityPolicy.VOLATILE,
                       history=HistoryPolicy.KEEP_LAST, depth=1))

        # A relative name, so it resolves to /navigate_to_pose (or /<ns>/navigate_to_pose).
        self._nav_server = ActionServer(
            self, NavigateToPose, 'navigate_to_pose',
            execute_callback=self._execute_navigate,
            goal_callback=self._on_goal_request,
            handle_accepted_callback=self._on_goal_accepted,
            cancel_callback=self._on_cancel_request,
            callback_group=action_group)

        # Wall timers: a steady clock keeps ticking even if someone sets use_sim_time and
        # nothing publishes /clock. Message stamps still come from the node clock.
        steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(1.0 / rate_hz, self._on_tick, callback_group=tick_group, clock=steady)
        self.create_timer(1.0, self._publish_status, clock=steady)

        x_min, x_max, y_min, y_max = self._map.bounds
        self.get_logger().info(
            f'Ready. Map {map_path}: {self._map.width}x{self._map.height} px, '
            f'x [{x_min:.2f}, {x_max:.2f}] y [{y_min:.2f}, {y_max:.2f}] m. '
            f'Start ({x0:.2f}, {y0:.2f}, {math.degrees(yaw0):.0f} deg) in map, '
            f'{"docked" if self._docked else "undocked"}. '
            f'Limits {self._v_max:g} m/s, {self._w_max:g} rad/s; tick {rate_hz:g} Hz.')
        if (not self._map.is_inside(x0, y0)
                or self._map.nearest_occupied(x0, y0, self._radius) is not None):
            self.get_logger().warn('The start pose is outside the map or touches a wall.')

    def _declare(self, name: str, default, description: str,
                 float_range: tuple[float, float] | None = None):
        """Declare a read-only parameter with a descriptor (and a range) and return its value."""
        descriptor = ParameterDescriptor(description=description, read_only=True)
        if float_range is not None:
            descriptor.floating_point_range = [
                FloatingPointRange(from_value=float_range[0], to_value=float_range[1], step=0.0)]
        return self.declare_parameter(name, default, descriptor).value

    # ------------------------------------------------------------------ 20 Hz tick
    def _on_tick(self) -> None:
        """Integrate the unicycle model one step, then publish /odom and /tf."""
        now = time.monotonic()
        with self._lock:
            dt = min(max(now - self._last_tick, 0.0), MAX_TICK_DT_S)
            self._last_tick = now
            v, w = self._control_step(dt)
            x, y, yaw = self._odom_pose
            # Unicycle: forward speed v along the heading, turn rate w. Using the heading at
            # mid-step makes this exact for straight lines and turns in place, which is all
            # this controller does.
            mid_yaw = yaw + 0.5 * w * dt
            self._odom_pose = (x + v * dt * math.cos(mid_yaw),
                               y + v * dt * math.sin(mid_yaw),
                               normalize_angle(yaw + w * dt))
            odom_pose, map_T_odom = self._odom_pose, self._map_T_odom

        stamp = self.get_clock().now().to_msg()   # one stamp for /odom and both transforms
        odom = Odometry()
        odom.header.stamp = stamp
        odom.header.frame_id = 'odom'
        odom.child_frame_id = 'base_link'
        odom.pose.pose.position.x = odom_pose[0]
        odom.pose.pose.position.y = odom_pose[1]
        odom.pose.pose.orientation = yaw_to_quaternion(odom_pose[2])
        # The twist is in the BODY frame (child_frame_id): forward speed and turn rate,
        # whichever way the robot faces.
        odom.twist.twist.linear.x = v
        odom.twist.twist.angular.z = w
        self._odom_pub.publish(odom)
        self._tf_broadcaster.sendTransform([
            self._transform(stamp, 'map', 'odom', map_T_odom),
            self._transform(stamp, 'odom', 'base_link', odom_pose)])

    def _control_step(self, dt: float) -> tuple[float, float]:
        """(v, w) for the step just taken. Runs in the tick with self._lock held.

        Because the tick knows the real dt, it can shorten the last step of each phase so
        the robot lands exactly on the goal position and yaw instead of overshooting.
        """
        m = self._motion
        if m is None or m.phase == 'arrived' or dt <= 0.0:
            return 0.0, 0.0
        x, y, yaw = compose(self._map_T_odom, self._odom_pose)   # true pose in map
        dist = math.hypot(m.x - x, m.y - y)
        bearing_error = normalize_angle(math.atan2(m.y - y, m.x - x) - yaw)
        if m.phase == 'turn_to_goal':
            if dist < ARRIVE_DIST_M:
                m.phase = 'turn_final'      # already there: only the final turn is left
            else:
                w, aligned = self._turn_rate(bearing_error, dt)
                if aligned:
                    m.phase = 'drive'
                return 0.0, w
        if m.phase == 'drive':
            if dist <= self._v_max * dt:    # last step: cover exactly the remaining distance
                m.phase = 'turn_final'
                return dist / dt, 0.0
            if abs(bearing_error) > REALIGN_RAD:
                m.phase = 'turn_to_goal'    # pushed off course: stop and turn again
                return 0.0, 0.0
            w = max(-self._w_max, min(self._w_max, HEADING_GAIN * bearing_error))
            return self._v_max, w
        w, aligned = self._turn_rate(normalize_angle(m.yaw - yaw), dt)   # 'turn_final'
        if aligned:
            m.phase = 'arrived'
            m.run.wake.set()                # tell the execute loop now, not 50 ms later
        return 0.0, w

    def _turn_rate(self, error: float, dt: float) -> tuple[float, bool]:
        """Turn rate that closes `error` [rad] at full speed, landing exactly on the last step."""
        if abs(error) <= self._w_max * dt:
            return error / dt, True
        return math.copysign(self._w_max, error), False

    @staticmethod
    def _transform(stamp, parent: str, child: str, pose: Pose2D) -> TransformStamped:
        t = TransformStamped()
        t.header.stamp = stamp
        t.header.frame_id = parent
        t.child_frame_id = child
        t.transform.translation.x = pose[0]
        t.transform.translation.y = pose[1]
        t.transform.rotation = yaw_to_quaternion(pose[2])
        return t

    # ------------------------------------------------------------------ 1 Hz status
    def _publish_status(self) -> None:
        """Battery and dock status. Static in Phase 1; the battery model comes in Phase 2."""
        stamp = self.get_clock().now().to_msg()
        nan = float('nan')                 # BatteryState's convention for "not measured"
        battery = BatteryState()
        battery.header.stamp = stamp
        battery.header.frame_id = 'base_link'
        battery.percentage = self._battery            # 0..1, not 0..100
        battery.voltage = 14.4 + 1.6 * self._battery  # plausible for the Create 3's 4S Li-ion
        battery.temperature = nan
        battery.current = nan
        battery.charge = nan
        battery.capacity = nan
        battery.design_capacity = nan
        battery.power_supply_status = (BatteryState.POWER_SUPPLY_STATUS_CHARGING if self._docked
                                       else BatteryState.POWER_SUPPLY_STATUS_DISCHARGING)
        battery.power_supply_technology = BatteryState.POWER_SUPPLY_TECHNOLOGY_LION
        battery.present = True
        self._battery_pub.publish(battery)

        dock = DockStatus()
        dock.header.stamp = stamp
        dock.is_docked = self._docked
        dock.dock_visible = self._docked
        self._dock_pub.publish(dock)

    # ------------------------------------------------------------------ /initialpose
    def _on_initial_pose(self, msg: PoseWithCovarianceStamped) -> None:
        if msg.header.frame_id != 'map':
            self.get_logger().warn(
                f'Ignoring /initialpose in frame "{msg.header.frame_id}": it must be "map".')
            return
        p = msg.pose.pose
        new_pose = (p.position.x, p.position.y, quaternion_to_yaw(p.orientation))
        if not all(math.isfinite(v) for v in new_pose):   # NaN would poison TF for good
            self.get_logger().warn('Ignoring /initialpose with NaN or infinite values.')
            return
        with self._lock:
            # Abort any running goal first: it would otherwise keep steering from a pose
            # that no longer exists. Its execute loop reports ABORTED within 50 ms.
            for run in self._runs.values():
                run.abort_reason = run.abort_reason or 'pose reset by /initialpose'
                run.wake.set()
            self._motion = None
            # Re-localise like AMCL: odometry stays as it is; we move odom inside map so that
            # map -> odom -> base_link lands on the new pose:
            #   map_T_odom = map_T_base(new) * inverse(odom_T_base)
            self._map_T_odom = compose(new_pose, inverse(self._odom_pose))
        self.get_logger().info(
            f'/initialpose: robot moved to ({new_pose[0]:.2f}, {new_pose[1]:.2f}, '
            f'{math.degrees(new_pose[2]):.0f} deg) in map')

    # ------------------------------------------------------------------ /navigate_to_pose
    def _on_goal_request(self, goal: NavigateToPose.Goal) -> GoalResponse:
        # Nav2's bt_navigator accepts any goal and aborts it later if it can't be reached,
        # so the fake does the same: the map checks run in the execute callback.
        return GoalResponse.ACCEPT

    def _on_goal_accepted(self, goal_handle: ServerGoalHandle) -> None:
        """Runs once per accepted goal, before it executes. Preempts the running goal."""
        key = bytes(goal_handle.goal_id.uuid)
        run = _GoalRun(goal_handle, key.hex()[:8])
        pose = goal_handle.request.pose
        with self._lock:
            run.earlier = list(self._runs.values())
            preempting = ''.join(f', preempting {r.short_id}' for r in run.earlier)
            # Logged inside the lock so this line comes before the old goal's ABORTED line.
            self.get_logger().info(
                f'Goal {run.short_id} received: ({pose.pose.position.x:.2f}, '
                f'{pose.pose.position.y:.2f}, '
                f'{math.degrees(quaternion_to_yaw(pose.pose.orientation)):.0f} deg) '
                f'in "{pose.header.frame_id}"{preempting}')
            # Like Nav2's bt_navigator, a new goal replaces the running one, which ends
            # ABORTED. Here we only flag it; its own execute loop makes the transition, so
            # two threads never race to set the same goal's final state.
            for earlier in run.earlier:
                earlier.abort_reason = earlier.abort_reason or 'preempted by a new goal'
                earlier.wake.set()
            self._motion = None    # stop now; the new goal drives once the old one has ended
            self._runs[key] = run
        goal_handle.execute()   # schedules _execute_navigate on a worker thread

    def _on_cancel_request(self, goal_handle: ServerGoalHandle) -> CancelResponse:
        """Accept every cancel. (rclpy's default cancel callback REJECTS them all.)

        We stop the robot right here: with no motion, the next tick publishes zero velocity.
        rclpy moves the goal to CANCELING just after we return ACCEPT; the execute loop then
        calls canceled(), which is only legal from CANCELING.
        """
        with self._lock:
            run = self._runs.get(bytes(goal_handle.goal_id.uuid))
            if run is not None:
                run.cancel_requested = True
                if self._motion is not None and self._motion.run is run:
                    self._motion = None
                run.wake.set()
        return CancelResponse.ACCEPT

    def _execute_navigate(self, goal_handle: ServerGoalHandle) -> NavigateToPose.Result:
        """Runs in an executor worker thread for as long as the goal is active.

        In rclpy the RETURN VALUE of this callback is the result the client receives.
        Before returning, the goal must be in a terminal state (succeed/abort/canceled);
        otherwise rclpy aborts it for us with a warning.
        """
        key = bytes(goal_handle.goal_id.uuid)
        with self._lock:
            run = self._runs[key]
        try:
            return self._navigate(run)
        finally:
            with self._lock:
                if self._motion is not None and self._motion.run is run:
                    self._motion = None          # never leave a target behind
                self._runs.pop(key, None)
            run.done.set()

    def _navigate(self, run: _GoalRun) -> NavigateToPose.Result:
        start = self.get_clock().now()
        self._wait_for_earlier(run)

        goal, code, message = self._goal_in_map(run.handle.request.pose)
        if goal is None:
            return self._finish(run, start, 'aborted', code, message)
        with self._lock:      # hand the goal to the tick, unless it was stopped meanwhile
            if not (run.cancel_requested or run.abort_reason or self._shutting_down):
                self._motion = _Motion(run, *goal)

        next_feedback = 0.0
        while True:
            with self._lock:
                shutting_down = self._shutting_down
                cancel_requested = run.cancel_requested
                abort_reason = run.abort_reason
                owns_motion = self._motion is not None and self._motion.run is run
                phase = self._motion.phase if owns_motion else None
                pose = compose(self._map_T_odom, self._odom_pose)
            if shutting_down:
                return self._finish(run, start, 'aborted', 0, 'fake_tb4 is shutting down')
            if cancel_requested or run.handle.is_cancel_requested:
                # is_cancel_requested turns true once rclpy has moved the goal to CANCELING,
                # a moment after our cancel callback returned. Until then, just wait.
                if run.handle.is_cancel_requested:
                    return self._finish(run, start, 'canceled')
            elif abort_reason:
                return self._finish(run, start, 'aborted', 0, abort_reason)
            elif phase is None:    # should not happen; never spin here forever
                return self._finish(run, start, 'aborted', 0, 'internal error: goal lost')
            elif phase == 'arrived':
                return self._finish(run, start, 'succeeded')
            elif time.monotonic() >= next_feedback:
                next_feedback = time.monotonic() + FEEDBACK_PERIOD_S
                self._publish_feedback(run, start, pose, goal, phase)
            # Sleep until something happens (cancel, preempt, arrival) or 50 ms pass.
            run.wake.wait(LOOP_PERIOD_S)
            run.wake.clear()

    def _wait_for_earlier(self, run: _GoalRun) -> None:
        """Wait (at most PREEMPT_WAIT_S) until the goals this one preempted have returned.

        That way their ABORTED results go out before this goal moves. Even a late one could
        not drive: only the goal that owns self._motion moves the robot.
        """
        deadline = time.monotonic() + PREEMPT_WAIT_S
        for earlier in run.earlier:
            while not earlier.done.wait(LOOP_PERIOD_S):
                with self._lock:
                    stopped = run.cancel_requested or run.abort_reason or self._shutting_down
                if stopped:
                    return                  # the main loop reports why
                if time.monotonic() > deadline:
                    self.get_logger().warn(f'Goal {run.short_id}: goal {earlier.short_id} did '
                                           f'not end within {PREEMPT_WAIT_S:g} s; starting anyway')
                    return

    def _goal_in_map(self, goal: PoseStamped) -> tuple[Pose2D | None, int, str]:
        """Goal pose in map, or (None, error_code, error_msg) if Nav2 would refuse it."""
        frame = goal.header.frame_id
        pose = (goal.pose.position.x, goal.pose.position.y, quaternion_to_yaw(goal.pose.orientation))
        if not all(math.isfinite(v) for v in pose):   # YAML accepts .nan and .inf
            return None, GOAL_OUTSIDE_MAP, f'Goal pose {pose} contains NaN or infinity'
        if frame == '':
            self.get_logger().warn('Goal has an empty frame_id; treating it as "map".')
            frame = 'map'
        if frame == 'odom':
            with self._lock:
                pose = compose(self._map_T_odom, pose)
        elif frame != 'map':
            return None, TF_ERROR, f'Goal frame "{frame}" is not supported (use "map" or "odom")'
        x, y, _ = pose
        if not self._map.is_inside(x, y):
            x_min, x_max, y_min, y_max = self._map.bounds
            return None, GOAL_OUTSIDE_MAP, (
                f'Goal ({x:.2f}, {y:.2f}) is outside the map '
                f'[{x_min:.2f}, {x_max:.2f}] x [{y_min:.2f}, {y_max:.2f}]')
        if self._map.value_at(x, y) == OCCUPIED:
            return None, GOAL_OCCUPIED, f'Goal ({x:.2f}, {y:.2f}) is on an occupied map cell'
        gap = self._map.nearest_occupied(x, y, self._radius)
        if gap is not None:
            return None, GOAL_OCCUPIED, (
                f'Goal ({x:.2f}, {y:.2f}) is {gap:.2f} m from an occupied map cell, '
                f'closer than robot_radius {self._radius:g} m')
        return pose, 0, ''   # unknown cells are fine: TB4's nav2.yaml has allow_unknown: true

    def _publish_feedback(self, run: _GoalRun, start: Time, pose: Pose2D,
                          goal: Pose2D, phase: str) -> None:
        x, y, yaw = pose
        gx, gy, gyaw = goal
        dist = math.hypot(gx - x, gy - y)
        if phase in ('turn_to_goal', 'drive') and dist >= ARRIVE_DIST_M:
            bearing = math.atan2(gy - y, gx - x)    # turn to face the goal, later to its yaw
            turn = abs(normalize_angle(bearing - yaw)) + abs(normalize_angle(gyaw - bearing))
        else:
            turn = abs(normalize_angle(gyaw - yaw))
        now = self.get_clock().now()
        feedback = NavigateToPose.Feedback()
        feedback.current_pose.header.stamp = now.to_msg()
        feedback.current_pose.header.frame_id = 'map'
        feedback.current_pose.pose.position.x = x
        feedback.current_pose.pose.position.y = y
        feedback.current_pose.pose.orientation = yaw_to_quaternion(yaw)
        feedback.navigation_time = (now - start).to_msg()
        feedback.estimated_time_remaining = Duration(
            seconds=dist / self._v_max + turn / self._w_max).to_msg()
        feedback.number_of_recoveries = 0
        feedback.distance_remaining = dist
        run.handle.publish_feedback(feedback)

    def _finish(self, run: _GoalRun, start: Time, outcome: str,
                code: int = 0, message: str = '') -> NavigateToPose.Result:
        """Put the goal in its terminal state and return the result the client receives.

        succeed(), abort() and canceled() only change the status. We return the result
        instead of also passing it to them, which would make rclpy set the result twice.
        """
        result = NavigateToPose.Result()      # error_code 0 (NONE), empty error_msg
        seconds = (self.get_clock().now() - start).nanoseconds / 1e9
        if outcome == 'aborted':
            result.error_code = code
            result.error_msg = message
            detail = f'({code}): {message}'
        else:
            detail = f'after {seconds:.1f} s'
        transition = {'succeeded': run.handle.succeed, 'canceled': run.handle.canceled,
                      'aborted': run.handle.abort}[outcome]
        note = ''
        try:
            transition()
        except Exception:
            # During shutdown the ROS context may already be gone (rclpy's signal handler
            # shuts it down), so the new status cannot be published any more.
            if not self._shutting_down:
                raise
            note = ' (status not sent: ROS context already shut down)'
        self.get_logger().info(f'Goal {run.short_id} {outcome.upper()} {detail}{note}')
        return result

    # ------------------------------------------------------------------ shutdown
    def stop_goals(self) -> None:
        """Make running execute callbacks return (as ABORTED), so worker threads can end.

        MultiThreadedExecutor.shutdown() joins its threads, and an execute callback holds a
        thread for the whole drive, so main() calls this first.
        """
        with self._lock:
            self._shutting_down = True
            self._motion = None
            runs = list(self._runs.values())
        for run in runs:
            run.wake.set()
        for run in runs:
            run.done.wait(1.0)


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    try:
        node = FakeTb4()
    except (OSError, ValueError, LookupError, ParameterException) as error:
        # A missing package or map file, a bad map yaml, or a parameter out of its range.
        get_logger('fake_tb4').fatal(f'Cannot start: {error}')
        rclpy.try_shutdown()
        raise SystemExit(1)
    # Threads: the tick, the status timer and /initialpose, the action server, plus one per
    # running goal (two overlap briefly during preemption). 8 leaves room to spare; with
    # too few, a blocked execute loop could starve the tick it is waiting for.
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
        node.stop_goals()
        executor.shutdown()
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
