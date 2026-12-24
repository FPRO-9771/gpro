"""SVG preview generation service for toolpath visualization.

One drawing holds every job it is given. The stock, grid and axes are drawn
once; each job is a ``<g data-job>``, each operation a ``<g data-op>`` inside
it, and each point's shapes carry ``data-point``, so a page can show, hide and
highlight any of them without asking for a new drawing.
"""
import math
from typing import Dict, List, Optional, Tuple

from src.utils.tool_compensation import (
    calculate_cut_radius,
    calculate_hexagon_compensated_vertices,
    compensate_line_path
)
from src.utils.svg_arc import calculate_svg_arc_flags, calculate_arc_radius


UNITS_PER_INCH = 50  # SVG units


class Colors:
    """SVG color constants for preview elements."""
    # One per job, in run order, repeating after the last
    JOBS = ('#2F055A', '#1f7a8c', '#c05621', '#5a8a6e', '#a85a6e', '#3b6fb6', '#8a6d1f', '#6b4fa0')

    LEAD_IN = '#ff8c00'      # Orange

    # Background/grid colors
    BACKGROUND = '#f8f9fa'   # Off-white
    GRID = '#e9ecef'         # Light gray
    MATERIAL_OUTLINE = '#adb5bd'  # Gray
    TUBE_VOID_FILL = '#e9ecef'    # Light gray
    TUBE_VOID_STROKE = '#ced4da'  # Medium gray
    AXIS_LABEL = '#6c757d'   # Dark gray
    ORIGIN = '#dc3545'       # Red

    @staticmethod
    def for_job(index: int) -> str:
        """The colour of the job at ``index`` in the run order."""
        return Colors.JOBS[index % len(Colors.JOBS)]


def _dot(classes: str, x: float, y: float, attributes: str = '') -> str:
    """A round marker that stays the same size on screen: a very short, thick, round-ended line."""
    return f'<path class="pv-dot {classes}" {attributes}d="M{x} {y}h.01"/>'


# How the drawing looks, written once into the SVG so each shape carries only
# its class and geometry. Lines keep their width, and text its size, on screen
# however far the drawing is zoomed: a page sets --pv-zoom to the zoom factor.
_STYLE = f"""
.part-preview{{background:{Colors.BACKGROUND};font-family:Arial,sans-serif}}
.part-preview *{{vector-effect:non-scaling-stroke}}
.part-preview text{{font-size:calc(11px / var(--pv-zoom, 1))}}
.pv-outline{{fill:none;stroke:{Colors.MATERIAL_OUTLINE};stroke-width:2}}
.pv-void{{fill:{Colors.TUBE_VOID_FILL};stroke:{Colors.TUBE_VOID_STROKE};stroke-dasharray:4,4}}
.pv-grid{{stroke:{Colors.GRID}}}
.pv-axis{{fill:{Colors.AXIS_LABEL}}}
.pv-axis-x{{text-anchor:middle}}
.pv-axis-y{{text-anchor:end}}
.pv-dot{{fill:none;stroke-linecap:round;stroke:currentColor;stroke-width:6}}
.pv-origin{{stroke:{Colors.ORIGIN};stroke-width:10}}
text.pv-origin{{fill:{Colors.ORIGIN};stroke:none;text-anchor:end}}
.part-preview .pv-side{{fill:{Colors.AXIS_LABEL};font-weight:bold}}
.pv-hole{{fill:currentColor;fill-opacity:.35;stroke:currentColor;stroke-width:1.5}}
.pv-feature{{fill:none;stroke:currentColor;stroke-width:2}}
.pv-partial{{fill:currentColor;fill-opacity:.18}}
.pv-toolpath{{fill:none;stroke:currentColor;stroke-width:1.5;stroke-dasharray:5,3;opacity:.7}}
.pv-lead-in{{fill:none;stroke:{Colors.LEAD_IN};stroke-width:2;stroke-dasharray:3,2}}
.pv-dot.pv-lead-in{{stroke-width:7;stroke-dasharray:none}}
.part-preview .pv-seq{{fill:currentColor;font-weight:bold;font-size:calc(13px / var(--pv-zoom, 1))}}
.pv-seq-on,.pv-coord-under{{text-anchor:middle}}
.part-preview .pv-coord{{fill:currentColor;font-size:calc(10px / var(--pv-zoom, 1))}}
""".replace('\n', '')


class _Drawing:
    """The markup of one drawing, and the extent of what was drawn on it."""

    PADDING = 20
    SCALE = UNITS_PER_INCH

    def __init__(self, height: float):
        self.height = height  # Of everything drawn, in inches
        self.lift = 0.0       # How far above the bottom the Y = 0 being drawn from is
        self.parts: List[str] = []
        self.bounds: Optional[List[float]] = None  # min x, min y, max x, max y, in SVG units

    def x(self, x: float) -> float:
        """SVG x of a machine x, in inches."""
        return round(self.PADDING + x * self.SCALE, 3)

    def y(self, y: float) -> float:
        """SVG y of a machine y, in inches. Machine y runs up; SVG y runs down."""
        return round(self.PADDING + (self.height - self.lift - y) * self.SCALE, 3)

    def add(self, markup: str) -> None:
        self.parts.append(markup)

    def include(self, x: float, y: float, reach: float = 0) -> None:
        """Grow the extent to hold a machine position and ``reach`` inches around it."""
        left, right = self.x(x - reach), self.x(x + reach)
        top, bottom = self.y(y + reach), self.y(y - reach)
        if self.bounds is None:
            self.bounds = [left, top, right, bottom]
        else:
            self.bounds = [
                min(self.bounds[0], left), min(self.bounds[1], top),
                max(self.bounds[2], right), max(self.bounds[3], bottom),
            ]


class PreviewService:
    """Service for generating SVG previews of toolpaths."""

    STRIP_GAP = 0.7  # Inches between two strips: room for the axis numbers and a label

    @staticmethod
    def generate_svg(strips: List[Dict], coords_mode: str = 'off') -> str:
        """
        Generate SVG markup for the toolpaths of one or more jobs.

        A drawing is one strip, or several one above another, the first at
        the top: the four sides of a tube. Each strip has its own X0 Y0.

        Args:
            strips: Each is a dict:
                width: Stock (or machine bed) width in inches
                height: Stock (or machine bed) height in inches
                wall_thickness: Optional. A tube's wall, to show where the side walls are
                fit_stock: Optional. The outline is the part's stock, so the
                    fitted view shows all of it
                label: Optional. Written above the strip
                jobs: The jobs to draw, in run order. Each is a dict:
                    id: The job id, written as data-job
                    color: The colour to draw it in
                    tool_diameter: For hole sizes and the compensated toolpath; may be None
                    operations: List of dicts, each with
                        id: The operation id, written as data-op
                        type: 'drill', 'circle', 'hexagon' or 'line'
                        shapes: (point id, shape, lead-in) in the order they are cut.
                            A shape is an expanded item from src/pattern_expander.py:
                            an (x, y) tuple for a hole, a dict for a cut. A lead-in
                            is None, or a dict with 'type' ('ramp' or
                            'profile') and 'start' and 'end' positions
                        point_ids: For a line, the id of each vertex of its path
            coords_mode: 'off', 'feature', or 'toolpath'

        Returns:
            Complete SVG markup string. ``data-fit`` on the root is the view box
            that shows everything that was drawn, with the origin.
        """
        gap = PreviewService.STRIP_GAP
        width = max(strip['width'] for strip in strips)
        height = sum(strip['height'] for strip in strips) + gap * (len(strips) - 1)
        drawing = _Drawing(height)
        svg_width = width * drawing.SCALE + drawing.PADDING * 2
        svg_height = height * drawing.SCALE + drawing.PADDING * 2

        drawing.lift = height
        for strip in strips:
            drawing.lift -= strip['height']
            PreviewService._draw_strip(drawing, strip, coords_mode)
            drawing.lift -= gap

        margin = drawing.SCALE * 0.5
        left, top, right, bottom = drawing.bounds
        fit = ' '.join(str(round(value, 2)) for value in (
            left - margin, top - margin, right - left + margin * 2, bottom - top + margin * 2))

        header = (
            f'<svg xmlns="http://www.w3.org/2000/svg" class="part-preview" '
            f'viewBox="0 0 {svg_width} {svg_height}" width="{svg_width}" height="{svg_height}" '
            f'data-fit="{fit}"><style>{_STYLE}</style>'
        )
        return header + ''.join(drawing.parts) + '</svg>'

    @staticmethod
    def _draw_strip(drawing: _Drawing, strip: Dict, coords_mode: str) -> None:
        """Draw one strip, from where ``drawing.lift`` puts its Y = 0."""
        width, height = strip['width'], strip['height']
        drawing.add('<g class="pv-stock">')
        PreviewService._draw_material_outline(drawing, width, height)
        if strip.get('wall_thickness'):
            PreviewService._draw_tube_walls(drawing, width, height, strip['wall_thickness'])
        PreviewService._draw_grid(drawing, width, height)
        PreviewService._draw_axis_labels(drawing, width, height)
        PreviewService._draw_origin(drawing)
        if strip.get('label'):
            drawing.add(
                f'<text class="pv-side" x="{drawing.x(0)}" y="{drawing.y(height)}" '
                f'dy="-0.5em">{strip["label"]}</text>')
        drawing.add('</g>')

        before = drawing.bounds
        drawing.bounds = None
        drawing.include(0, 0)
        if strip.get('fit_stock'):
            drawing.include(width, height)
        for job in strip['jobs']:
            PreviewService._draw_job(drawing, job, coords_mode)
        if drawing.bounds[0] == drawing.bounds[2] and drawing.bounds[1] == drawing.bounds[3]:
            # Nothing but the origin: show the whole outline
            drawing.include(width, height)
        if before:
            drawing.bounds = [min(before[0], drawing.bounds[0]), min(before[1], drawing.bounds[1]),
                              max(before[2], drawing.bounds[2]), max(before[3], drawing.bounds[3])]

    # --- Stock ---

    @staticmethod
    def _draw_material_outline(drawing: _Drawing, width: float, height: float) -> None:
        """Draw material outline rectangle."""
        drawing.add(
            f'<rect class="pv-outline" x="{drawing.x(0)}" y="{drawing.y(height)}" '
            f'width="{width * drawing.SCALE}" height="{height * drawing.SCALE}"/>'
        )

    @staticmethod
    def _draw_tube_walls(drawing: _Drawing, width: float, height: float,
                         wall_thickness: float) -> None:
        """Shade a tube's hollow, seen through the side that is up: all of
        its length, between the two side walls."""
        inner = height - wall_thickness * 2
        if inner > 0:
            drawing.add(
                f'<rect class="pv-void" x="{drawing.x(0)}" '
                f'y="{drawing.y(height - wall_thickness)}" width="{width * drawing.SCALE}" '
                f'height="{inner * drawing.SCALE}"/>'
            )

    @staticmethod
    def _draw_grid(drawing: _Drawing, width: float, height: float) -> None:
        """Draw grid lines every inch."""
        for x in range(int(width) + 1):
            drawing.add(
                f'<line class="pv-grid" x1="{drawing.x(x)}" y1="{drawing.y(0)}" '
                f'x2="{drawing.x(x)}" y2="{drawing.y(height)}"/>'
            )
        for y in range(int(height) + 1):
            drawing.add(
                f'<line class="pv-grid" x1="{drawing.x(0)}" y1="{drawing.y(y)}" '
                f'x2="{drawing.x(width)}" y2="{drawing.y(y)}"/>'
            )

    @staticmethod
    def _draw_axis_labels(drawing: _Drawing, width: float, height: float) -> None:
        """Label every inch along both axes."""
        for x in range(1, int(width) + 1):
            drawing.add(
                f'<text class="pv-axis pv-axis-x" x="{drawing.x(x)}" y="{drawing.y(0)}" '
                f'dy="1.2em">{x}</text>'
            )
        for y in range(1, int(height) + 1):
            drawing.add(
                f'<text class="pv-axis pv-axis-y" x="{drawing.x(0)}" y="{drawing.y(y)}" '
                f'dx="-0.5em" dy="0.35em">{y}</text>'
            )

    @staticmethod
    def _draw_origin(drawing: _Drawing) -> None:
        """Mark X0 Y0, where the machine is zeroed."""
        x, y = drawing.x(0), drawing.y(0)
        drawing.add(
            _dot('pv-origin', x, y)
            + f'<text class="pv-origin" x="{x}" y="{y}" dx="-0.7em" dy="1.4em">0,0</text>'
        )

    # --- Jobs and operations ---

    @staticmethod
    def _draw_job(drawing: _Drawing, job: Dict, coords_mode: str) -> None:
        """Draw one job as a group, its operations as groups inside it."""
        draw = {
            'drill': PreviewService._draw_drill_point,
            'circle': PreviewService._draw_circular_cut,
            'hexagon': PreviewService._draw_hexagonal_cut,
        }
        drawing.add(f'<g class="pv-job" data-job="{job["id"]}" style="color: {job["color"]};">')
        seq_num = 1
        for operation in job['operations']:
            drawing.add(f'<g class="pv-op" data-op="{operation["id"]}">')
            for point_id, shape, lead_in in operation['shapes']:
                if operation['type'] == 'line':
                    PreviewService._draw_line_cut(
                        drawing, shape, operation.get('point_ids') or [], job, coords_mode, seq_num)
                else:
                    draw[operation['type']](drawing, shape, point_id, job, coords_mode, seq_num)
                if lead_in:
                    PreviewService._draw_lead_in(drawing, lead_in)
                seq_num += 1
            drawing.add('</g>')
        drawing.add('</g>')

    @staticmethod
    def _feature_class(cut: Dict) -> str:
        """The classes of a cut's shape as designed. One that stops part-way is tinted."""
        return 'pv-feature pv-partial' if cut.get('depth') else 'pv-feature'

    @staticmethod
    def _sequence_number(drawing: _Drawing, x: float, y: float, seq_num: int,
                         beside: bool = False) -> None:
        """The place of a shape in its job's cutting order: on it, or beside a small one."""
        position = ('class="pv-seq" dx="0.6em" dy="-0.5em"' if beside
                    else 'class="pv-seq pv-seq-on" dy="0.35em"')
        drawing.add(f'<text {position} x="{x}" y="{y}">{seq_num}</text>')

    @staticmethod
    def _coord_label(drawing: _Drawing, x: float, y: float, text: str,
                     under: bool = False) -> None:
        """A coordinate label: beside a position, or centred under a shape."""
        position = ('class="pv-coord pv-coord-under" dy="1.3em"' if under
                    else 'class="pv-coord" dx="0.6em" dy="1.2em"')
        drawing.add(f'<text {position} x="{x}" y="{y}">{text}</text>')

    @staticmethod
    def _draw_drill_point(drawing: _Drawing, point: Tuple[float, float], point_id: str,
                          job: Dict, coords_mode: str, seq_num: int) -> None:
        """Draw a drilled hole at the size of the drill."""
        x, y = point
        cx, cy = drawing.x(x), drawing.y(y)
        radius = (job.get('tool_diameter') or 0.125) / 2
        drawing.include(x, y, radius)
        drawing.add(
            f'<circle class="pv-hole" data-point="{point_id}" cx="{cx}" cy="{cy}" '
            f'r="{round(radius * drawing.SCALE, 3)}"/>'
        )
        PreviewService._sequence_number(drawing, cx, cy, seq_num, beside=True)
        if coords_mode != 'off':
            PreviewService._coord_label(drawing, cx, cy, f'({x:.3f}, {y:.3f})')

    @staticmethod
    def _draw_circular_cut(drawing: _Drawing, cut: Dict, point_id: str, job: Dict,
                           coords_mode: str, seq_num: int) -> None:
        """Draw a circular cut: the feature solid (tinted if it stops part-way), the tool's path dashed."""
        cx, cy = drawing.x(cut['center_x']), drawing.y(cut['center_y'])
        radius = cut['diameter'] / 2
        r = radius * drawing.SCALE
        compensation = cut.get('compensation', 'none')
        tool_diameter = job.get('tool_diameter')
        drawing.include(cut['center_x'], cut['center_y'], radius)

        # Feature geometry
        drawing.add(
            f'<g class="pv-point" data-point="{point_id}">'
            f'<circle class="{PreviewService._feature_class(cut)}" cx="{cx}" cy="{cy}" r="{r}"/>'
        )

        # Compensated toolpath
        comp_radius = None
        if tool_diameter and compensation != 'none':
            comp_radius = calculate_cut_radius(cut['diameter'], tool_diameter, compensation)
            if comp_radius > 0:
                drawing.add(
                    f'<circle class="pv-toolpath" cx="{cx}" cy="{cy}" '
                    f'r="{round(comp_radius * drawing.SCALE, 3)}"/>'
                )
        drawing.add('</g>')

        PreviewService._sequence_number(drawing, cx, cy, seq_num)

        centre = f'({cut["center_x"]:.3f}, {cut["center_y"]:.3f})'
        if coords_mode == 'feature':
            PreviewService._coord_label(
                drawing, cx, cy + r, f'{centre} d={cut["diameter"]:.3f}', under=True)
        elif coords_mode == 'toolpath':
            shown = comp_radius if comp_radius is not None else radius
            PreviewService._coord_label(drawing, cx, cy + r, f'{centre} r={shown:.3f}', under=True)

    @staticmethod
    def _draw_hexagonal_cut(drawing: _Drawing, cut: Dict, point_id: str, job: Dict,
                            coords_mode: str, seq_num: int) -> None:
        """Draw a point-up hexagonal cut: the feature solid, the tool's path dashed."""
        cx, cy = drawing.x(cut['center_x']), drawing.y(cut['center_y'])
        circumradius = cut['flat_to_flat'] / 2 / math.cos(math.pi / 6)
        compensation = cut.get('compensation', 'none')
        tool_diameter = job.get('tool_diameter')
        drawing.include(cut['center_x'], cut['center_y'], circumradius)

        # Feature geometry
        points = []
        for i in range(6):
            angle = math.pi / 2 - i * math.pi / 3
            points.append((
                cut['center_x'] + circumradius * math.cos(angle),
                cut['center_y'] + circumradius * math.sin(angle),
            ))
        drawing.add(
            f'<g class="pv-point" data-point="{point_id}">'
            f'<polygon class="{PreviewService._feature_class(cut)}" '
            f'points="{PreviewService._polygon(drawing, points)}"/>'
        )

        # Compensated toolpath
        comp_vertices = None
        if tool_diameter and compensation != 'none':
            comp_vertices = calculate_hexagon_compensated_vertices(
                cut['center_x'], cut['center_y'], cut['flat_to_flat'],
                tool_diameter, compensation
            )
            drawing.add(
                f'<polygon class="pv-toolpath" '
                f'points="{PreviewService._polygon(drawing, comp_vertices)}"/>'
            )
        drawing.add('</g>')

        PreviewService._sequence_number(drawing, cx, cy, seq_num)

        if coords_mode != 'off':
            flat_to_flat = cut['flat_to_flat']
            if coords_mode == 'toolpath' and comp_vertices is not None:
                comp_circumradius = math.hypot(
                    comp_vertices[0][0] - cut['center_x'], comp_vertices[0][1] - cut['center_y'])
                flat_to_flat = comp_circumradius * math.cos(math.pi / 6) * 2
            PreviewService._coord_label(
                drawing, cx, cy + circumradius * drawing.SCALE,
                f'({cut["center_x"]:.3f}, {cut["center_y"]:.3f}) ftf={flat_to_flat:.3f}', under=True)

    @staticmethod
    def _polygon(drawing: _Drawing, vertices: List[Tuple[float, float]]) -> str:
        """Machine positions as the points of an SVG polygon."""
        return ' '.join(f'{drawing.x(x)},{drawing.y(y)}' for x, y in vertices)

    @staticmethod
    def _points_to_svg_path(drawing: _Drawing, points_list: List[Dict]) -> str:
        """Convert a list of point dicts to SVG path string."""
        path_parts = []
        prev_px, prev_py = None, None

        for i, p in enumerate(points_list):
            px, py = drawing.x(p['x']), drawing.y(p['y'])

            if i == 0:
                path_parts.append(f"M {px} {py}")
            else:
                line_type = p.get('line_type', 'straight')

                if line_type == 'arc' and 'arc_center_x' in p and 'arc_center_y' in p:
                    large_arc_flag, sweep_flag = calculate_svg_arc_flags(
                        start_x=points_list[i - 1]['x'], start_y=points_list[i - 1]['y'],
                        end_x=p['x'], end_y=p['y'],
                        center_x=p['arc_center_x'], center_y=p['arc_center_y'],
                        arc_direction=p.get('arc_direction')
                    )
                    radius = calculate_arc_radius(
                        prev_px, prev_py, drawing.x(p['arc_center_x']), drawing.y(p['arc_center_y']))
                    path_parts.append(
                        f"A {radius:.4f} {radius:.4f} 0 {large_arc_flag} {sweep_flag} {px:.4f} {py:.4f}"
                    )
                else:
                    path_parts.append(f"L {px} {py}")

            prev_px, prev_py = px, py

        # Auto-detect closed path
        if len(points_list) > 2:
            first_pt = points_list[0]
            last_pt = points_list[-1]
            is_closed = (
                abs(first_pt['x'] - last_pt['x']) < 0.0001 and
                abs(first_pt['y'] - last_pt['y']) < 0.0001
            )
            if is_closed:
                path_parts.append("Z")

        return " ".join(path_parts)

    @staticmethod
    def _include_path(drawing: _Drawing, points: List[Dict]) -> None:
        """Grow the drawing's extent to hold a path, with the full circle of any arc."""
        for index, p in enumerate(points):
            drawing.include(p['x'], p['y'])
            if index and p.get('line_type') == 'arc' and 'arc_center_x' in p and 'arc_center_y' in p:
                radius = math.hypot(p['x'] - p['arc_center_x'], p['y'] - p['arc_center_y'])
                drawing.include(p['arc_center_x'], p['arc_center_y'], radius)

    @staticmethod
    def _draw_lead_in(drawing: _Drawing, lead_in: Dict) -> None:
        """
        Draw how the tool gets down to a cut: a dot where it comes down from,
        and a dashed line to where the profile starts. A 'profile' lead-in
        (a trace or a plunge) comes down on the profile itself, so it is the
        dot alone, on the tool's path.
        """
        start_x, start_y = lead_in['start']
        end_x, end_y = lead_in['end']
        drawing.include(start_x, start_y)
        dot = _dot('pv-lead-in', drawing.x(start_x), drawing.y(start_y))
        if lead_in['type'] == 'profile':
            drawing.add(dot)
            return
        drawing.add(
            f'<line class="pv-lead-in" x1="{drawing.x(start_x)}" y1="{drawing.y(start_y)}" '
            f'x2="{drawing.x(end_x)}" y2="{drawing.y(end_y)}"/>'
            + dot
        )

    @staticmethod
    def _draw_line_cut(drawing: _Drawing, cut: Dict, point_ids: List[str], job: Dict,
                       coords_mode: str, seq_num: int) -> None:
        """Draw a path: the feature solid, the tool's path dashed, and its vertices."""
        points = cut.get('points')
        if not points:
            return

        compensation = cut.get('compensation', 'none')
        tool_diameter = job.get('tool_diameter')
        PreviewService._include_path(drawing, points)

        # Feature geometry
        drawing.add(
            f'<path class="{PreviewService._feature_class(cut)}" '
            f'd="{PreviewService._points_to_svg_path(drawing, points)}"/>')

        # Compensated toolpath
        comp_points = None
        if tool_diameter and compensation != 'none':
            try:
                comp_points = compensate_line_path(points, tool_diameter, compensation)
                PreviewService._include_path(drawing, comp_points)
                drawing.add(
                    f'<path class="pv-toolpath" '
                    f'd="{PreviewService._points_to_svg_path(drawing, comp_points)}"/>')
            except ValueError:
                pass

        # Vertices, so a point of the path can be picked out
        for index, p in enumerate(points):
            point_id = point_ids[index] if index < len(point_ids) else ''
            drawing.add(_dot(
                'pv-vertex', drawing.x(p['x']), drawing.y(p['y']), f'data-point="{point_id}" '))

        # Sequence number at the centroid
        centroid_x = sum(drawing.x(p['x']) for p in points) / len(points)
        centroid_y = sum(drawing.y(p['y']) for p in points) / len(points)
        PreviewService._sequence_number(drawing, round(centroid_x, 3), round(centroid_y, 3), seq_num)

        # Coordinate labels
        if coords_mode != 'off':
            labelled = comp_points if coords_mode == 'toolpath' and comp_points else points
            for p in labelled:
                PreviewService._coord_label(
                    drawing, drawing.x(p['x']), drawing.y(p['y']), f'({p["x"]:.3f}, {p["y"]:.3f})')
