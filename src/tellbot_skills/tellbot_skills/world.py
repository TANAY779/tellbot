"""World model: places, aliases, the dock and no-go zones, loaded from world_depot.yaml.

Two jobs (plan section 5.7):

1. Load and check the world file once, at start-up. Every place must lie on a free map
   pixel, inside the map, at least `place_clearance_m` from any occupied or unknown pixel,
   and outside every no-go zone. Any problem stops skill_server with a message that names
   the place, so a typo in a coordinate can never send the robot into a wall.

2. Ground names: turn what the LLM wrote ("the break room") into a place ("kitchen").
   Order: exact id, then exact alias (both case-insensitive), then a fuzzy match that is
   only ever offered as a suggestion, never used silently. Hidden places (dock_staging)
   are for internal use and never resolve from LLM text.

The LLM never sees coordinates: `visible_places()` returns ids, aliases and descriptions.
"""
from __future__ import annotations

import difflib
import math
import re
from dataclasses import dataclass
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .occupancy import FREE, OCCUPIED, UNKNOWN, OccupancyMap, resolve_path

# ---------------------------------------------------------------------------------------
# File schema. extra='forbid' turns a misspelt key (say `alias:`) into a start-up error
# instead of a silently ignored line.


class _Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True)


class Pose2D(_Strict):
    x: float
    y: float
    yaw_deg: float = Field(default=0.0, ge=-360.0, le=360.0)

    @property
    def yaw(self) -> float:
        """Yaw in radians, counter-clockwise from +x (REP-103)."""
        return math.radians(self.yaw_deg)


class Place(_Strict):
    id: str = Field(pattern=r'^[a-z][a-z0-9_]*$')
    pose: Pose2D
    aliases: tuple[str, ...] = ()
    description: str = ''
    hidden: bool = False


class Zone(_Strict):
    id: str = Field(pattern=r'^[a-z][a-z0-9_]*$')
    type: Literal['no_go']                      # 'slow' zones arrive with confirmation (Phase 5)
    polygon: tuple[tuple[float, float], ...] = Field(min_length=3)

    def contains(self, x: float, y: float) -> bool:
        """Point-in-polygon by ray casting: count edge crossings of a ray going +x."""
        inside = False
        pts = self.polygon
        for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
            if (y1 > y) != (y2 > y):
                x_cross = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
                if x < x_cross:
                    inside = not inside
        return inside


class Dock(_Strict):
    pose: Pose2D
    staging_place: str


class WorldFile(_Strict):
    frame_id: Literal['map']
    map_yaml: str
    place_clearance_m: float = Field(default=0.3, ge=0.0, le=2.0)
    places: tuple[Place, ...] = Field(min_length=1)
    dock: Dock | None = None
    zones: tuple[Zone, ...] = ()


class WorldError(ValueError):
    """The world file is unusable. The message lists every problem found."""


# ---------------------------------------------------------------------------------------
# Grounding


_LEADING_ARTICLE = re.compile(r'^(the|a|an) ')


def normalize(name: str) -> str:
    """Canonical form for comparing names: 'The Break-Room!' -> 'break room'.

    Lower case; '_' and '-' become spaces; other punctuation is dropped; whitespace
    collapsed; one leading article removed. Ids are normalized the same way, so
    'loading bay' matches the id 'loading_bay'.
    """
    text = name.lower().replace('_', ' ').replace('-', ' ')
    text = re.sub(r'[^\w\s]', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return _LEADING_ARTICLE.sub('', text)


@dataclass(frozen=True)
class Resolution:
    """Result of grounding one name. Exactly one of place / candidates / neither is set."""

    place: Place | None = None
    candidates: tuple[str, ...] = ()   # place ids, when the name matches several places
    suggestion: str | None = None      # closest place id, when the name matched nothing


class World:
    """A checked world file plus the name index used by the grounder."""

    def __init__(self, spec: WorldFile, grid: OccupancyMap, source: str) -> None:
        self.spec = spec
        self.grid = grid
        self.source = source
        self._places = {p.id: p for p in spec.places}
        # normalized id -> id, and normalized alias -> ids (an alias may be shared on purpose)
        self._by_id: dict[str, str] = {}
        self._by_alias: dict[str, set[str]] = {}
        for place in spec.places:
            if place.hidden:
                continue
            self._by_id[normalize(place.id)] = place.id
            for alias in place.aliases:
                self._by_alias.setdefault(normalize(alias), set()).add(place.id)

    # -- loading ---------------------------------------------------------------------

    @classmethod
    def load(cls, path: str) -> World:
        """Load and check a world file. Raises WorldError listing every problem."""
        try:
            with open(path) as f:
                spec = WorldFile.model_validate(yaml.safe_load(f))
        except (OSError, yaml.YAMLError) as error:
            raise WorldError(f'{path}: cannot read world file: {error}') from error
        except ValidationError as error:
            raise WorldError(f'{path}: invalid world file:\n{error}') from error
        try:
            map_path = resolve_path(spec.map_yaml)
            grid = OccupancyMap.load(map_path)
        except (OSError, ValueError, LookupError) as error:
            raise WorldError(f'{path}: cannot load map_yaml {spec.map_yaml!r}: {error}') from error
        world = cls(spec, grid, path)
        problems = world._check()
        if problems:
            raise WorldError(f'{path}: {len(problems)} problem(s):\n  - ' + '\n  - '.join(problems))
        return world

    def _check(self) -> list[str]:
        """Start-up checks of plan 5.7. Returns human-readable problems (empty = fine)."""
        problems: list[str] = []
        ids = [p.id for p in self.spec.places]
        zone_ids = [z.id for z in self.spec.zones]
        for dup in sorted({i for i in ids + zone_ids if (ids + zone_ids).count(i) > 1}):
            problems.append(f"id '{dup}' is used more than once (places and zones share one namespace)")

        # The grounder compares normalized names, so collisions must be caught in that
        # form too: 'the_kitchen' and 'kitchen' would both normalize to "kitchen".
        norm_ids: dict[str, str] = {}
        for place in self.spec.places:
            key = normalize(place.id)
            if not key:
                problems.append(f"id '{place.id}' is empty once normalized")
            elif key in norm_ids:
                problems.append(f"ids '{norm_ids[key]}' and '{place.id}' both read as '{key}'")
            else:
                norm_ids[key] = place.id
        for place in self.spec.places:
            for alias in place.aliases:
                key = normalize(alias)
                owner = norm_ids.get(key)
                if not key:
                    problems.append(f"alias '{alias}' of {place.id} is empty once normalized")
                elif owner is not None and owner != place.id:
                    problems.append(f"alias '{alias}' of {place.id} equals the id of {owner}")

        if self.spec.dock is not None and self.spec.dock.staging_place not in self._places:
            problems.append(f"dock.staging_place '{self.spec.dock.staging_place}' is not a place")

        clearance = self.spec.place_clearance_m
        for place in self.spec.places:
            x, y = place.pose.x, place.pose.y
            where = f'{place.id} ({x:.2f}, {y:.2f})'
            value = self.grid.value_at(x, y)
            if value is None:
                x0, x1, y0, y1 = self.grid.bounds
                problems.append(f'{where} is outside the map [{x0:.2f}, {x1:.2f}] x [{y0:.2f}, {y1:.2f}]')
                continue
            if value != FREE:
                kind = 'occupied' if value == OCCUPIED else 'unknown'
                problems.append(f'{where} is on an {kind} map cell')
                continue
            nearest = self.grid.nearest_cell(x, y, clearance, classes=(OCCUPIED, UNKNOWN))
            if nearest is not None:
                problems.append(f'{where} is {nearest:.2f} m from an occupied or unknown cell '
                                f'(place_clearance_m is {clearance})')
            for zone in self.spec.zones:
                if zone.type == 'no_go' and zone.contains(x, y):
                    problems.append(f'{where} is inside no-go zone {zone.id}')
        return problems

    # -- queries ---------------------------------------------------------------------

    def place(self, place_id: str) -> Place | None:
        """Any place by exact id, hidden ones included (for internal use, not for LLM text)."""
        return self._places.get(place_id)

    def visible_places(self) -> list[Place]:
        return [p for p in self.spec.places if not p.hidden]

    def visible_ids(self) -> list[str]:
        return [p.id for p in self.visible_places()]

    def describe_places(self) -> list[dict]:
        """What the LLM may see about places: ids, aliases, descriptions. No coordinates."""
        return [{'id': p.id, 'aliases': list(p.aliases), 'description': p.description}
                for p in self.visible_places()]

    def resolve(self, name: str) -> Resolution:
        """Ground a place name from LLM text. See the module docstring for the order."""
        key = normalize(name)
        if key in self._by_id:
            return Resolution(place=self._places[self._by_id[key]])
        owners = self._by_alias.get(key, set())
        if len(owners) == 1:
            return Resolution(place=self._places[next(iter(owners))])
        if len(owners) > 1:
            return Resolution(candidates=tuple(sorted(owners)))
        names = list(self._by_id) + list(self._by_alias)
        close = difflib.get_close_matches(key, names, n=1, cutoff=0.75)
        suggestion = None
        if close:
            match = close[0]
            owners = self._by_alias.get(match, set())
            # A near-miss of a shared alias ("storge") has no single answer: no suggestion.
            suggestion = self._by_id.get(match) or (next(iter(owners)) if len(owners) == 1 else None)
        return Resolution(suggestion=suggestion)

    def nearest_place(self, x: float, y: float) -> tuple[Place, float]:
        """The visible place closest to (x, y), and its straight-line distance in metres."""
        best = min(self.visible_places(), key=lambda p: math.hypot(p.pose.x - x, p.pose.y - y))
        return best, math.hypot(best.pose.x - x, best.pose.y - y)
