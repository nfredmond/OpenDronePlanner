"""Screen a survey footprint for weak areas. No survey evidence or flight commands."""
import base64
from functools import lru_cache
import io
import math

import numpy as np
import shapely
from shapely.geometry import box

import acquisition
import planner


OUTSIDE = 65535
LONG_EDGE = 320
MAX_SPOTS = 40


def minimum(body):
    if not isinstance(body, dict):
        raise ValueError('Provide the review settings as an object.')
    value = body.get('minimum', 3)
    if type(value) is not int or not 1 <= value <= 20:
        raise ValueError('Choose a whole number from 1 to 20 for the minimum views.')
    return value


def site(mission):
    """Use exactly the planar union and exclusions used by the grid generator."""
    if not isinstance(mission, dict):
        raise ValueError('Choose a flight plan to check an area.')
    shapes = mission.get('shapes')
    if not isinstance(shapes, list) or not shapes:
        raise ValueError('Draw a survey boundary or corridor to check an area.')
    if len(shapes) > 200 or any(not isinstance(s, dict) or s.get('kind') not in
            ('area', 'corridor', 'exclusion', 'poi') or not isinstance(s.get('coords'), list)
            for s in shapes):
        raise ValueError('Check the drawing. Use up to 200 shapes in one coverage review.')
    coords = [p for s in shapes for p in s['coords']]
    if len(coords) > 10000 or any(not isinstance(p, (tuple, list)) or len(p) != 2 for p in coords):
        raise ValueError('Use up to 10,000 longitude and latitude pairs for the site.')
    forward, inverse = planner.projection(coords)
    settings = planner.settings(mission.get('settings', {}))
    area, _ = planner.survey_area(shapes, settings, forward)
    return Grid(area, inverse), forward


def positions(frames):
    """Count repeated camera centers the same way as the planned target pins."""
    for x, y, radius, label in frames:
        if not all(math.isfinite(v) for v in (x, y, radius)) or radius <= 0 or math.hypot(x, y) > 100000:
            raise ValueError('A camera is too far from this site. Check the plan and photo positions.')
    return acquisition.distinct_centers(frames)


class Grid:
    """One north-up square lattice shared by all models of the same site."""
    def __init__(self, area, inverse=None):
        if area.is_empty or not area.is_valid or area.area < 1:
            raise ValueError('The survey must contain at least one square meter after exclusions.')
        self.area = area
        self.inverse = inverse
        left, bottom, right, top = area.bounds
        self.cell = max(right-left, top-bottom) / LONG_EDGE
        self.cols = round_up((right-left) / self.cell)
        self.rows = round_up((top-bottom) / self.cell)
        self.left = (left + right - self.cols * self.cell) / 2
        self.top = (bottom + top + self.rows * self.cell) / 2
        self.x = self.left + (np.arange(self.cols) + .5) * self.cell
        self.y = self.top - (np.arange(self.rows) + .5) * self.cell
        self.mask = np.zeros((self.rows, self.cols), dtype=bool)
        for part in shapely.get_parts(area):
            shapely.prepare(part)
            x0, y0, x1, y1 = part.bounds
            cols = slice(*np.searchsorted(self.x, (x0, x1)))
            rows = slice(*np.searchsorted(-self.y, (-y1, -y0)))
            inside = shapely.contains_xy(part, self.x[None, cols], self.y[rows, None])
            # A long thin corridor or tiny island must not quietly disappear.
            if inside.sum() < 16 or abs(inside.sum()*self.cell**2 - part.area) > .05*part.area:
                raise ValueError('This site has features too small for this grid. Review a smaller area separately.')
            # A long narrow arm can disappear without materially changing the
            # total area. Check each component independently, including holes.
            # Every half-cell of boundary must have an interior sample in its
            # cell or one of the eight adjacent cells.
            if not self.edge_resolved(part, inside, rows, cols):
                raise ValueError('Part of this boundary is too narrow for the grid. Review a smaller area separately.')
            self.mask[rows, cols] |= inside
        self.total = int(self.mask.sum())

    def edge_resolved(self, part, inside, rows, cols):
        """A nearby sample across a hole or exterior gap cannot represent this edge."""
        if part.length / self.cell > 200_000:
            raise ValueError('This boundary is too detailed. Review a smaller area separately.')
        edge = shapely.get_coordinates(shapely.segmentize(part.boundary, self.cell / 2))
        col = np.floor((edge[:, 0] - self.left) / self.cell).astype(int)
        row = np.floor((self.top - edge[:, 1]) / self.cell).astype(int)
        # A boundary can be one cell beyond the range of possible centers.
        # Allow tiny floating-point deviations on interpolated edge points.
        padded = np.pad(inside, 2)
        area = part.buffer(self.cell * 1e-8)
        shapely.prepare(area)
        pending = np.arange(len(edge))
        for dr, dc in ((0,0), (0,1), (0,-1), (1,0), (-1,0), (1,1), (-1,-1), (1,-1), (-1,1)):
            r, c = row[pending] + dr, col[pending] + dc
            sampled = padded[r - rows.start + 2, c - cols.start + 2]
            if not sampled.any():
                continue
            centers = np.column_stack((self.x[c[sampled]], self.y[r[sampled]]))
            links = shapely.linestrings(np.stack((edge[pending[sampled]], centers), axis=1))
            sampled[sampled] = shapely.covers(area, links)
            pending = pending[~sampled]
            if not len(pending):
                return True
        return False

    def describe(self):
        return dict(left=self.left, top=self.top, columns=self.cols, rows=self.rows,
                    cellM=self.cell, areaM2=self.area.area, samples=self.total,
                    outlines=[shapely.get_coordinates(ring).tolist() for poly in shapely.get_parts(self.area)
                              for ring in (poly.exterior, *poly.interiors)])

    def counts(self, views):
        # An inscribed circle covers one interval on each intersecting row.
        # Add at its left end and subtract just beyond its right end. This
        # avoids building an image-sized array for every camera on a long job.
        if len(views) > 10000:
            raise ValueError('Review up to 10,000 camera positions at a time.')
        delta = np.zeros((self.rows, self.cols + 1), dtype='int32')
        rows = np.arange(self.rows)
        for x, y, radius, _ in views:
            active = np.abs(self.y-y) <= radius
            if not active.any():
                continue
            half = np.sqrt(np.maximum(0., radius**2 - (self.y[active]-y)**2))
            start = np.searchsorted(self.x, x-half)
            stop = np.searchsorted(self.x, x+half, side='right')
            delta[rows[active], start] += 1
            delta[rows[active], stop] -= 1
        result = delta[:, :-1].cumsum(axis=1, dtype='int32')
        result[~self.mask] = OUTSIDE
        return result

    def spots(self, counts, threshold):
        """Four-connected low-count samples. A representative is always inside."""
        work = np.pad(counts < threshold, 1).ravel().tolist()
        stride = self.cols + 2
        components = []
        for start, pending in enumerate(work):
            if not pending:
                continue
            work[start] = False
            queue = [start]
            for p in queue:
                for neighbor in (p-1, p+1, p-stride, p+stride):
                    if work[neighbor]:
                        work[neighbor] = False
                        queue.append(neighbor)
            components.append(queue)
        result = []
        for component in sorted(components, key=len, reverse=True)[:MAX_SPOTS]:
            rows, cols = np.divmod(component, stride)
            rows -= 1
            cols -= 1
            values = counts[rows, cols]
            nearest = (rows - rows.mean())**2 + (cols - cols.mean())**2
            i = int(np.where(values == values.min(), nearest, np.inf).argmin())
            row, col = int(rows[i]), int(cols[i])
            spot = dict(row=row, column=col, views=int(values[i]), samples=len(component),
                        empty=int((values == 0).sum()))
            if self.inverse:
                lon, lat = self.inverse(self.x[col], self.y[row])
                spot['location'] = [float(lon), float(lat)]
            result.append(spot)
        return len(components), result

    def layer(self, frames, threshold, *, allow_empty=False):
        views = positions(frames)
        if not views and not allow_empty:
            raise ValueError('No eligible camera positions. Check the photo actions, angles and height reference.')
        counts = self.counts(views)
        covered = counts[self.mask]
        groups, spots = self.spots(counts, threshold)
        layer = dict(views=views, repeated=len(frames)-len(views), regions=groups, spots=spots,
                     empty=int((covered == 0).sum()), below=int((covered < threshold).sum()),
                     peak=int(covered.max()), counts=base64.b64encode(counts.astype('<u2').tobytes()).decode('ascii'))
        return layer, counts

    def compare(self, model, frames, threshold, before=None):
        current, counts = self.layer(frames, threshold, allow_empty=model == 'practice')
        result = dict(model=model, minimum=threshold, grid=self.describe(), current=current,
                      mergeM=acquisition.CENTER_TOLERANCE_M)
        if before:
            prior, original = self.layer(before, threshold)
            result.update(baseline=prior, lost=int(((original >= threshold) & (counts < threshold)).sum()),
                          gained=int(((original < threshold) & (counts >= threshold)).sum()))
        return result


def round_up(size):
    return max(1, math.ceil(size-1e-10))


def planned_frames(mission, forward):
    settings, points = planner.validate_mission(mission)
    fp = planner.footprint(settings)
    frames = []
    for number, radius, _ in acquisition.central_frames(mission, settings, points, fp):
        point = points[number-1]
        frames.append((*forward(point['lon'], point['lat']), radius, number))
    omitted = sum(p['action'] == 'takePhoto' for p in points) - len(frames)
    return frames, omitted


def plan(body):
    threshold = minimum(body)
    mission = body.get('mission')
    grid, forward = site(mission)
    frames, omitted = planned_frames(mission, forward)
    if not frames:
        raise ValueError('Generate downward photo waypoints with known relative heights. Timed shots have no listed positions.')
    result = grid.compare('plan', frames, threshold)
    result['omitted'] = omitted
    result['terrain'] = bool(mission.get('settings', {}).get('terrain'))
    return result


def recorded(mission, frames, width, depth, agl, options):
    """A temporary outline is independent of a plan. Never silently substitute one."""
    threshold = minimum(options)
    custom = 'outline' in options
    if custom:
        mission = dict(shapes=[dict(kind='area', coords=options['outline'])])
    elif not isinstance(mission, dict):
        raise ValueError('Choose a linked flight boundary or draw a temporary review area.')
    grid, forward = site(mission)
    before, omitted = ([], 0) if custom else planned_frames(mission, forward)
    # The smaller half-angle defines a cone inside the whole optical frame.
    # Bound any rotation away from vertical by the sum of pitch and roll
    # deviations. This keeps the entire vertical cone inside the tilted frame
    # even without relying on a particular gimbal rotation order.
    half_angle = math.atan2(min(width, depth) / 2, agl)
    positions_now = []
    reduced = decoded = 0
    for frame in frames:
        pose = frame['telemetry']
        tilt = math.radians(abs(pose['GimbalPitchDegree'] + 90) + abs(pose['GimbalRollDegree']))
        if tilt >= half_angle:
            continue
        radius = agl * math.tan(half_angle - tilt)
        reduced += int(tilt > 0)
        decoded += int((frame.get('inspection') or {}).get('state') == 'decoded')
        positions_now.append((*forward(*frame['gps']), radius, frame['name']))
    if not positions_now:
        raise ValueError('No central circle remains after accounting for camera tilt. Check the lens angle.')
    result = grid.compare('photos', positions_now, threshold, before)
    result.update(outline='temporary' if custom else 'linked', omitted=omitted,
                  reduced=reduced, tiltExcluded=len(frames)-len(positions_now), decoded=decoded,
                  terrain=bool(mission.get('settings', {}).get('terrain')))
    return result


@lru_cache(maxsize=1)
def yard_image():
    import training
    picture = training.illustration(training.surfaces())
    stream = io.BytesIO()
    picture.save(stream, 'JPEG', quality=88)
    return base64.b64encode(stream.getvalue()).decode('ascii')


def practice(body):
    """Fictional yard in local meters. No geographic position or editable flight."""
    import training
    threshold = minimum(body)
    key = body.get('camera', 'mini12')
    if not isinstance(key, str) or key not in acquisition.CAMERAS:
        raise ValueError('Choose a practice camera.')
    camera = acquisition.CAMERAS[key]
    height = acquisition.finite(body.get('height', 32), 'Practice height', 15, 100)
    front = acquisition.finite(body.get('front', 78), 'Front overlap', 50, 90)
    side = acquisition.finite(body.get('side', 68), 'Side overlap', 45, 90)
    missed = body.get('missed', 2)
    cross = body.get('crosshatch', False)
    if type(missed) is not int or missed not in (0, 1, 2) or type(cross) is not bool:
        raise ValueError('Select zero, one or two missed passes and a valid grid pattern.')
    fp = planner.footprint(dict(camera, altitude=height, frontOverlap=front, sideOverlap=side, spacing=0))
    radius = min(fp['width'], fp['height']) / 2
    extent = [0, 0, training.WIDTH*training.DX, training.HEIGHT*training.DX]
    left, bottom, right, top = 16., 14., 136., 88.
    grid = Grid(box(left, bottom, right, top))
    all_views, retained, lines, intervals = [], [], [], []
    removed = 0
    for vertical in ([False, True] if cross else [False]):
        span, across = (top-bottom, right-left) if vertical else (right-left, top-bottom)
        passes = math.ceil(across / fp['spacing'])
        steps = math.ceil(span / fp['photoSpacing'])
        intervals.append(span / steps)
        skip = 0 if vertical else min(missed, passes)
        start = (passes-skip)//2
        for row in range(passes):
            missing = start <= row < start+skip
            removed += int(missing)
            offset = (row+.5) * across / passes
            track = []
            for i in range(steps+1):
                along = span * (steps-i if row % 2 else i) / steps
                x, y = (offset, along) if vertical else (along, offset)
                frame = (left+x, bottom+y, radius, len(all_views)+1)
                all_views.append(frame)
                if not missing:
                    retained.append(frame)
                track.append(frame[:2])
            lines.append(dict(start=track[0], end=track[-1], missing=missing))
    result = grid.compare('practice', retained, threshold, all_views)
    result['practice'] = dict(extent=extent, passes=lines, skipped=removed, gsd=fp['gsd'],
                              interval=camera['interval'], speedLimit=min(intervals)/camera['interval'],
                              shortestStepM=min(intervals),
                              width=fp['width'], depth=fp['height'])
    if body.get('image') is True:
        result['practice']['image'] = yard_image()
    return result
