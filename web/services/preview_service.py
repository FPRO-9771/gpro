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
from src.utils.lead_in import calculate_line_lead_in_point
from src.utils.svg_arc import calculate_svg_arc_flags, calculate_arc_radius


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
.pv-hole{{fill:currentColor;fill-opacity:.35;stroke:currentColor;stroke-width:1.5}}
.pv-feature{{fill:none;stroke:currentColor;stroke-width:2}}
.pv-toolpath{{fill:none;stroke:currentColor;stroke-width:1.5;stroke-dasharray:5,3;opacity:.7}}
.pv-lead-in{{stroke:{Colors.LEAD_IN};stroke-width:2;stroke-dasharray:3,2}}
.pv-dot.pv-lead-in{{stroke-width:7;stroke-dasharray:none}}
.part-preview .pv-seq{{fill:currentColor;font-weight:bold;font-size:calc(13px / var(--pv-zoom, 1))}}
.pv-seq-on,.pv-coord-under{{text-anchor:middle}}
.part-preview .pv-coord{{fill:currentColor;font-size:calc(10px / var(--pv-zoom, 1))}}
""".replace('\n', '')


class _Drawing:
    """The markup of one drawing, and the extent of what was drawn on it."""

    PADDING = 20
    SCALE = 50  # SVG units per inch

    def __init__(self, height: float):
        self.height = height
        self.parts: List[str] = []
        self.bounds: Optional[List[float]] = None  # min x, min y, max x, max y, in SVG units

    def x(self, x: float) -> float:
        """SVG x of a machine x, in inches."""
        return round(self.PADDING + x * self.SCALE, 3)

    def y(self, y: float) -> float:
        """SVG y of a machine y, in inches. Machine y runs up; SVG y runs down."""
        return round(self.PADDING + (self.height - y) * self.SCALE, 3)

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

    @staticmethod
    def generate_svg(
        jobs: List[Dict],
        width: float,
        height: float,
        wall_thickness: Optional[float] = None,
        fit_stock: bool = False,
        coords_mode: str = 'off'
    ) -> str:
        """
        Generate SVG markup for the toolpaths of one or more jobs.

        Args:
            jobs: The jobs to draw, in run order. Each is a dict:
                id: The job id, written as data-job
                color: The colour to draw it in
                tool_diameter: For hole sizes and the compensated toolpath; may be None
                lead_in_settings: Dict with 'type' and 'distance', or None
                operations: List of dicts, each with
                    id: The operation id, written as data-op
                    type: 'drill', 'circle', 'hexagon' or 'line'
                    shapes: (point id, shape) pairs in the order they are cut. A
                        shape is an expanded item from src/pattern_expander.py:
                        an (x, y) tuple for a hole, a dict for a cut
                    point_ids: For a line, the id of each vertex of its path
            width: Stock (or machine bed) width in inches
            height: Stock (or machine bed) height in inches
            wall_thickness: Tube wall thickness (for void display)
            fit_stock: The outline is the part's stock, so the fitted view shows all of it
            coords_mode: 'off', 'feature', or 'toolpath'

        Returns:
            Complete SVG markup string. ``data-fit`` on the root is the view box
            that shows everything that was drawn, with the origin.
        """
        drawing = _Drawing(height)
        svg_width = width * drawing.SCALE + drawing.PADDING * 2
        svg_height = height * drawing.SCALE + drawing.PADDING * 2

        drawing.add('<g class="pv-stock">')
        PreviewService._draw_material_outline(drawing, width, height)
        if wall_thickness:
            PreviewService._draw_tube_void(drawing, width, height, wall_thickness)
        PreviewService._draw_grid(drawing, width, height)
        PreviewService._draw_axis_labels(drawing, width, height)
        PreviewService._draw_origin(drawing)
        drawing.add('</g>')

        drawing.include(0, 0)
        if fit_stock:
            drawing.include(width, height)

        for job in jobs:
            PreviewService._draw_job(drawing, job, coords_mode)

        if drawing.bounds[0] == drawing.bounds[2] and drawing.bounds[1] == drawing.bounds[3]:
            # Nothing but the origin: show the whole outline
            drawing.include(width, height)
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

    # --- Stock ---

    @staticmethod
    def _draw_material_outline(drawing: _Drawing, width: float, height: float) -> None:
        """Draw material outline rectangle."""
        drawing.add(
            f'<rect class="pv-outline" x="{drawing.x(0)}" y="{drawing.y(height)}" '
            f'width="{width * drawing.SCALE}" height="{height * drawing.SCALE}"/>'
        )

    @staticmethod
    def _draw_tube_void(drawing: _Drawing, width: float, height: float,
                        wall_thickness: float) -> None:
        """Draw tube void rectangle for hollow tube materials."""
        inner_w = (width - wall_thickness * 2) * drawing.SCALE
        inner_h = (height - wall_thickness * 2) * drawing.SCALE
        if inner_w > 0 and inner_h > 0:
            drawing.add(
                f'<rect class="pv-void" x="{drawing.x(wall_thickness)}" '
                f'y="{drawing.y(height - wall_thickness)}" width="{inner_w}" height="{inner_h}"/>'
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
            for point_id, shape in operation['shapes']:
                if operation['type'] == 'line':
                    PreviewService._draw_line_cut(
                        drawing, shape, operation.get('point_ids') or [], job, coords_mode, seq_num)
                else:
                    draw[operation['type']](drawing, shape, point_id, job, coords_mode, seq_num)
                seq_num += 1
            drawing.add('</g>')
        drawing.add('</g>')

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
        """Draw a circular cut: the feature solid, the tool's path dashed."""
        cx, cy = drawing.x(cut['center_x']), drawing.y(cut['center_y'])
        radius = cut['diameter'] / 2
        r = radius * drawing.SCALE
        compensation = cut.get('compensation', 'none')
        tool_diameter = job.get('tool_diameter')
        drawing.include(cut['center_x'], cut['center_y'], radius)

        # Feature geometry
        drawing.add(
            f'<g class="pv-point" data-point="{point_id}">'
            f'<circle class="pv-feature" cx="{cx}" cy="{cy}" r="{r}"/>'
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
            f'<polygon class="pv-feature" points="{PreviewService._polygon(drawing, points)}"/>'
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
    def _draw_lead_in(drawing: _Drawing, lead_in_x: float, lead_in_y: float,
                      start_x: float, start_y: float) -> None:
        """Draw lead-in line and start point marker."""
        drawing.include(lead_in_x, lead_in_y)
        drawing.add(
            f'<line class="pv-lead-in" x1="{drawing.x(lead_in_x)}" y1="{drawing.y(lead_in_y)}" '
            f'x2="{drawing.x(start_x)}" y2="{drawing.y(start_y)}"/>'
            + _dot('pv-lead-in', drawing.x(lead_in_x), drawing.y(lead_in_y))
        )

    @staticmethod
    def _draw_line_cut(drawing: _Drawing, cut: Dict, point_ids: List[str], job: Dict,
                       coords_mode: str, seq_num: int) -> None:
        """Draw a path: the feature solid, the tool's path dashed, its lead-in and its vertices."""
        points = cut.get('points')
        if not points:
            return

        compensation = cut.get('compensation', 'none')
        tool_diameter = job.get('tool_diameter')
        lead_in_settings = job.get('lead_in_settings')
        PreviewService._include_path(drawing, points)

        # Feature geometry
        drawing.add(
            f'<path class="pv-feature" d="{PreviewService._points_to_svg_path(drawing, points)}"/>')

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

        # Lead-in visualization: per-operation settings first, then the shop default
        op_lead_in_mode = cut.get('lead_in_mode', 'auto')
        op_lead_in_type = cut.get('lead_in_type')
        approach_angle = cut.get('lead_in_approach_angle', 90)
        lead_in_distance = (lead_in_settings or {}).get('distance', 0)

        show_lead_in = False
        if op_lead_in_mode == 'manual':
            show_lead_in = bool(op_lead_in_type) and op_lead_in_type != 'none' and lead_in_distance > 0
        elif op_lead_in_mode == 'auto' and lead_in_distance > 0:
            show_lead_in = True
            approach_angle = 90  # Default angle for auto mode

        if show_lead_in:
            lead_in_path = comp_points if comp_points else points
            if len(lead_in_path) >= 2:
                lead_in_x, lead_in_y = calculate_line_lead_in_point(
                    lead_in_path, lead_in_distance, compensation, approach_angle)
                PreviewService._draw_lead_in(
                    drawing, lead_in_x, lead_in_y,
                    lead_in_path[0].get('x', 0), lead_in_path[0].get('y', 0))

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
