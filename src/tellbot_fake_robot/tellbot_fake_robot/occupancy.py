"""Occupancy map loader shared by fake_tb4 and ascii_view (plain Python: no numpy, no PIL).

Reads a map in the format Nav2's map_server uses: a .yaml file (image, resolution, origin,
negate, occupied_thresh, free_thresh, mode) plus a binary PGM ("P5") image. Each pixel is
classified as FREE (0), UNKNOWN (-1) or OCCUPIED (100), the values a nav_msgs/OccupancyGrid
uses. On TB4's depot map this gives the same counts as Nav2's map_server publishes on /map:
266968 free, 12493 unknown, 7439 occupied.

Cells are stored the way an OccupancyGrid stores them: row 0 is the BOTTOM edge of the map
(smallest y), and cell (col, row) covers
    x in [origin_x + col * resolution, origin_x + (col + 1) * resolution)
    y in [origin_y + row * resolution, origin_y + (row + 1) * resolution)
A PGM image is stored top row first, so the rows are flipped while loading.

Check a map from a shell (prints size, bounds and class counts):
    python3 -m tellbot_fake_robot.occupancy [turtlebot4_navigation/maps/depot.yaml]
"""
import math
import os
import sys
from array import array

import yaml
from ament_index_python.packages import get_package_share_directory

# Cell classes: the same numbers as in nav_msgs/OccupancyGrid.
FREE = 0
UNKNOWN = -1
OCCUPIED = 100

# map_saver writes free space as pixel 254, occupied as 0 and unknown as 205.
MAP_SAVER_UNKNOWN = 205


def resolve_path(spec: str) -> str:
    """Turn '<package>/<path>' into '<share dir of that package>/<path>'.

    Absolute paths are returned unchanged. ament_index finds the share directory of any
    installed package, so 'turtlebot4_navigation/maps/depot.yaml' works on every machine
    with TB4 installed, without hard-coding /opt/ros/jazzy.
    """
    if os.path.isabs(spec):
        return spec
    package, _, relative = spec.partition('/')
    if not package or not relative:
        raise ValueError(f"map path '{spec}' must be absolute or '<package>/<path>'")
    return os.path.join(get_package_share_directory(package), relative)


def classify_pixel(value: int, maxval: int, negate: bool,
                   occupied_thresh: float, free_thresh: float) -> int:
    """Classify one pixel the way map_server does in 'trinary' mode."""
    if value == MAP_SAVER_UNKNOWN and maxval == 255 and not negate:
        # 205 is map_saver's code for "unknown". By the formula below its occupancy is
        # (255 - 205) / 255 = 0.19608, just 0.00008 above depot.yaml's free_thresh (0.196).
        # A yaml with free_thresh 0.1961 or more would turn every unknown pixel into free
        # space. Pinning 205 means the answer doesn't hang on that hair-thin margin.
        return UNKNOWN
    shade = value / maxval                    # 0.0 = black ... 1.0 = white
    occ = shade if negate else 1.0 - shade    # 0.0 = surely free ... 1.0 = surely occupied
    if occ > occupied_thresh:
        return OCCUPIED
    if occ < free_thresh:
        return FREE
    return UNKNOWN


def _read_pgm(path: str) -> tuple[int, int, int, bytes]:
    """Read a binary PGM (P5) image: returns width, height, maxval and one byte per pixel.

    The header is ASCII: 'P5', width, height, maxval, separated by whitespace, with
    optional '#' comment lines. Exactly one whitespace byte follows maxval, then the pixels.
    """
    with open(path, 'rb') as f:
        data = f.read()
    fields: list[bytes] = []
    pos = 0
    while len(fields) < 4:
        while data[pos:pos + 1].isspace():
            pos += 1
        if data[pos:pos + 1] == b'#':
            pos = data.index(b'\n', pos) + 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        fields.append(data[start:pos])
    pos += 1
    if fields[0] != b'P5':
        raise ValueError(f'{path}: not a binary PGM (P5) image')
    width, height, maxval = (int(v) for v in fields[1:])
    if maxval > 255:
        raise ValueError(f'{path}: 16-bit PGM (maxval {maxval}) is not supported')
    pixels = data[pos:pos + width * height]
    if len(pixels) != width * height:
        raise ValueError(f'{path}: expected {width * height} pixels, found {len(pixels)}')
    return width, height, maxval, pixels


class OccupancyMap:
    """A loaded map: its metadata plus one class value per cell (row 0 = bottom)."""

    def __init__(self, width: int, height: int, resolution: float,
                 origin_x: float, origin_y: float, cells: array, source: str = '') -> None:
        self.width = width
        self.height = height
        self.resolution = resolution
        self.origin_x = origin_x
        self.origin_y = origin_y
        self.cells = cells          # array('b'); index = row * width + col
        self.source = source

    @classmethod
    def load(cls, yaml_path: str) -> 'OccupancyMap':
        """Load a map_server yaml and its PGM. Raises OSError or ValueError with the path."""
        try:
            with open(yaml_path) as f:
                meta = yaml.safe_load(f)
            image = meta['image']
            resolution = float(meta['resolution'])
            # origin = [x, y, yaw] of the lower-left pixel. The yaw is ignored, as Nav2's
            # costmaps ignore it too (they only support axis-aligned maps).
            origin_x, origin_y = float(meta['origin'][0]), float(meta['origin'][1])
            negate = bool(int(meta.get('negate', 0)))
            occupied_thresh = float(meta['occupied_thresh'])
            free_thresh = float(meta['free_thresh'])
            mode = meta.get('mode', 'trinary')
        except (yaml.YAMLError, KeyError, IndexError, TypeError, ValueError) as error:
            raise ValueError(f'{yaml_path}: not a valid map yaml ({error!r})') from error
        if mode not in ('trinary', 'scale'):
            # 'scale' differs from 'trinary' only for in-between pixels (a cost instead of
            # unknown), which never matters for our free / unknown / occupied question.
            raise ValueError(f"{yaml_path}: map mode '{mode}' is not supported")
        if not os.path.isabs(image):
            image = os.path.join(os.path.dirname(os.path.abspath(yaml_path)), image)

        width, height, maxval, pixels = _read_pgm(image)
        # Classify each possible pixel value once, then look every pixel up in the table.
        table = [classify_pixel(v, maxval, negate, occupied_thresh, free_thresh)
                 for v in range(256)]
        cells = array('b')
        for pgm_row in range(height - 1, -1, -1):     # bottom PGM row becomes grid row 0
            line = pixels[pgm_row * width:(pgm_row + 1) * width]
            cells.extend(table[v] for v in line)
        return cls(width, height, resolution, origin_x, origin_y, cells, yaml_path)

    @property
    def bounds(self) -> tuple[float, float, float, float]:
        """(x_min, x_max, y_min, y_max) of the map image, in metres."""
        return (self.origin_x, self.origin_x + self.width * self.resolution,
                self.origin_y, self.origin_y + self.height * self.resolution)

    def world_to_cell(self, x: float, y: float) -> tuple[int, int]:
        """(col, row) of the cell that contains (x, y). May be outside the map."""
        return (math.floor((x - self.origin_x) / self.resolution),
                math.floor((y - self.origin_y) / self.resolution))

    def cell_center(self, col: int, row: int) -> tuple[float, float]:
        return (self.origin_x + (col + 0.5) * self.resolution,
                self.origin_y + (row + 0.5) * self.resolution)

    def is_inside(self, x: float, y: float) -> bool:
        col, row = self.world_to_cell(x, y)
        return 0 <= col < self.width and 0 <= row < self.height

    def value_at(self, x: float, y: float) -> int | None:
        """FREE, UNKNOWN or OCCUPIED at (x, y); None outside the map."""
        col, row = self.world_to_cell(x, y)
        if not (0 <= col < self.width and 0 <= row < self.height):
            return None
        return self.cells[row * self.width + col]

    def nearest_occupied(self, x: float, y: float, radius: float) -> float | None:
        """Distance from (x, y) to the centre of the nearest OCCUPIED cell within `radius`.

        Returns None when there is none. Only the square of cells around the point is
        searched, and cells outside the map do not count as occupied.
        """
        col, row = self.world_to_cell(x, y)
        reach = math.ceil(radius / self.resolution)
        best = None
        for r in range(max(row - reach, 0), min(row + reach + 1, self.height)):
            for c in range(max(col - reach, 0), min(col + reach + 1, self.width)):
                if self.cells[r * self.width + c] == OCCUPIED:
                    cx, cy = self.cell_center(c, r)
                    d = math.hypot(cx - x, cy - y)
                    if d <= radius and (best is None or d < best):
                        best = d
        return best

    def counts(self) -> dict[str, int]:
        return {'free': self.cells.count(FREE), 'unknown': self.cells.count(UNKNOWN),
                'occupied': self.cells.count(OCCUPIED)}


def main() -> None:
    spec = sys.argv[1] if len(sys.argv) > 1 else 'turtlebot4_navigation/maps/depot.yaml'
    grid = OccupancyMap.load(resolve_path(spec))
    x_min, x_max, y_min, y_max = grid.bounds
    print(f'{grid.source}: {grid.width} x {grid.height} px at {grid.resolution} m/px, '
          f'x [{x_min:.2f}, {x_max:.2f}] y [{y_min:.2f}, {y_max:.2f}]')
    print(f'cells: {grid.counts()}')


if __name__ == '__main__':
    main()
