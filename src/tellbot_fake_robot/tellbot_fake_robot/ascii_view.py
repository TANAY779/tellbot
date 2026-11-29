#!/usr/bin/env python3
"""ascii_view: a top-down text view of the robot on the map, redrawn twice a second.

Each character covers 0.5 m across and 1.0 m down, because terminal characters are about
twice as tall as they are wide; the depot map becomes 61 x 16 characters.
  #        any occupied map pixel in that patch     > ^ < v   the robot, by yaw (E, N, W, S)
  D        the dock                                 x         a no-go zone
  K, O ... first letter of each place id (places come from the world file)
The robot pose comes from TF (map -> base_link), so the view works with any backend:
fake_tb4, Nav2's loopback simulator or Gazebo. The map and world files are read directly;
this node does not depend on any other tellbot package.

Run:  ros2 run tellbot_fake_robot ascii_view
      ros2 run tellbot_fake_robot ascii_view --ros-args \
        -p world_yaml:=tellbot_bringup/config/world_depot.yaml
"""
import math
import sys

import rclpy
import yaml
from rcl_interfaces.msg import ParameterDescriptor
from rclpy.executors import ExternalShutdownException
from rclpy.node import Node
from rclpy.time import Time
from tf2_ros import Buffer, TransformException, TransformListener

from tellbot_fake_robot.occupancy import OCCUPIED, OccupancyMap, resolve_path

CELL_W, CELL_H = 0.5, 1.0        # metres per character
ARROWS = '>^<v'                  # yaw 0, 90, 180, 270 deg (REP-103: counter-clockwise from +x)
CLEAR_SCREEN = '\033[H\033[2J'   # ANSI escape codes: cursor to top-left, clear the screen


def inside_polygon(x: float, y: float, polygon: list) -> bool:
    """Ray casting: a point is inside if a ray from it toward +x crosses an odd number of edges."""
    inside = False
    for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


class AsciiView(Node):
    def __init__(self) -> None:
        super().__init__('ascii_view')
        map_spec = self.declare_parameter(
            'map_yaml', 'turtlebot4_navigation/maps/depot.yaml',
            ParameterDescriptor(description='Map yaml: <package>/<path> or an absolute path.',
                                read_only=True)).value
        world_path = self.declare_parameter(
            'world_yaml', '',
            ParameterDescriptor(description="World file with places, dock and zones: "
                                            "<package>/<path> or absolute; '' = none.",
                                read_only=True)).value
        self._map = OccupancyMap.load(resolve_path(map_spec))
        x_min, x_max, y_min, y_max = self._map.bounds
        self._left, self._top = x_min, y_max
        self._cols = math.ceil((x_max - x_min) / CELL_W)
        self._rows = math.ceil((y_max - y_min) / CELL_H)
        self._grid = [[' '] * self._cols for _ in range(self._rows)]   # the static layer
        self._places: list[tuple[str, float, float]] = []
        self._draw_walls()
        if world_path:
            self._draw_world(resolve_path(world_path))
        legend = ['> robot', '# wall'] + (['x no-go', 'D dock'] if world_path else [])
        legend += [f'{pid[0].upper()} {pid}' for pid, _, _ in self._places]
        self._legend = '  '.join(dict.fromkeys(legend))   # drop repeats, keep the order
        self._tf_buffer = Buffer()
        self._tf_listener = TransformListener(self._tf_buffer, self)   # fills the buffer from /tf
        self.create_timer(0.5, self._redraw)

    def _cell(self, x: float, y: float) -> tuple[int, int] | None:
        """(row, col) of the character covering (x, y), or None outside the view."""
        row = math.floor((self._top - y) / CELL_H)   # row 0 is the top (north) edge
        col = math.floor((x - self._left) / CELL_W)
        return (row, col) if 0 <= row < self._rows and 0 <= col < self._cols else None

    def _put(self, x: float, y: float, char: str) -> None:
        cell = self._cell(x, y)
        if cell is not None:
            self._grid[cell[0]][cell[1]] = char

    def _draw_walls(self) -> None:
        for index, value in enumerate(self._map.cells):
            if value == OCCUPIED:
                row, col = divmod(index, self._map.width)
                self._put(*self._map.cell_center(col, row), '#')

    def _draw_world(self, path: str) -> None:
        with open(path) as f:
            world = yaml.safe_load(f) or {}
        for zone in world.get('zones', []):
            if zone.get('type') != 'no_go':
                continue
            for row in range(self._rows):
                for col in range(self._cols):
                    x = self._left + (col + 0.5) * CELL_W     # centre of this character
                    y = self._top - (row + 0.5) * CELL_H
                    if self._grid[row][col] == ' ' and inside_polygon(x, y, zone['polygon']):
                        self._grid[row][col] = 'x'
        for place in world.get('places', []):
            if not place.get('hidden', False):
                x, y = float(place['pose']['x']), float(place['pose']['y'])
                self._places.append((place['id'], x, y))
                self._put(x, y, place['id'][0].upper())
        if 'dock' in world:
            self._put(float(world['dock']['pose']['x']), float(world['dock']['pose']['y']), 'D')

    def _redraw(self) -> None:
        grid = [row[:] for row in self._grid]
        try:
            # Time() (zero) asks for the latest transform the buffer has.
            t = self._tf_buffer.lookup_transform('map', 'base_link', Time())
        except TransformException:
            status = 'robot: waiting for TF map -> base_link'
        else:
            x, y = t.transform.translation.x, t.transform.translation.y
            q = t.transform.rotation
            yaw = math.atan2(2.0 * (q.w * q.z + q.x * q.y), 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
            cell = self._cell(x, y)
            if cell is not None:
                grid[cell[0]][cell[1]] = ARROWS[round(yaw / (math.pi / 2)) % 4]
            status = f'robot ({x:.2f}, {y:.2f}, {math.degrees(yaw):.0f} deg)'
            if self._places:
                name, px, py = min(self._places, key=lambda p: math.hypot(p[1] - x, p[2] - y))
                status += f'  near {name} ({math.hypot(px - x, py - y):.1f} m)'
        border = '+' + '-' * self._cols + '+'
        lines = [border] + ['|' + ''.join(row) + '|' for row in grid] + [border, status, self._legend]
        sys.stdout.write(CLEAR_SCREEN + '\n'.join(lines) + '\n')
        sys.stdout.flush()


def main(args: list[str] | None = None) -> None:
    rclpy.init(args=args)
    node = AsciiView()
    try:
        rclpy.spin(node)
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == '__main__':
    main()
