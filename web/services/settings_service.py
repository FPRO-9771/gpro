"""Settings management service."""
import copy
from typing import Dict, List, Optional

from web.extensions import db
from src.constants import CUTTING_PARAMS, TOOL_TYPE_INFO
from web.models import (
    Category, GeneralSettings, MachineSettings, Material, Part, Season, Tool
)
from web.services.errors import ConflictError, NotFoundError


class SettingsService:
    """Service for managing application settings."""

    # --- Material Methods ---

    @staticmethod
    def get_all_materials() -> List[Material]:
        """Get all materials, ordered by display_name."""
        return Material.query.order_by(Material.display_name).all()

    @staticmethod
    def get_material(material_id: str) -> Optional[Material]:
        """Get a single material by ID."""
        return Material.query.get(material_id)

    @staticmethod
    def create_material(data: Dict) -> Material:
        """Create a new material from dict."""
        material = Material(
            id=data['id'],
            display_name=data['display_name'],
            base_material=data['base_material'],
            form=data['form'],
            thickness=data.get('thickness'),
            outer_width=data.get('outer_width'),
            outer_height=data.get('outer_height'),
            wall_thickness=data.get('wall_thickness'),
            gcode_standards=data.get('gcode_standards', {})
        )
        db.session.add(material)
        db.session.commit()
        return material

    @staticmethod
    def update_material(material_id: str, data: Dict) -> Optional[Material]:
        """Update an existing material."""
        material = Material.query.get(material_id)
        if not material:
            return None

        if 'display_name' in data:
            material.display_name = data['display_name']
        if 'base_material' in data:
            material.base_material = data['base_material']
        if 'form' in data:
            material.form = data['form']
        if 'thickness' in data:
            material.thickness = data['thickness']
        if 'outer_width' in data:
            material.outer_width = data['outer_width']
        if 'outer_height' in data:
            material.outer_height = data['outer_height']
        if 'wall_thickness' in data:
            material.wall_thickness = data['wall_thickness']
        if 'gcode_standards' in data:
            material.gcode_standards = data['gcode_standards']

        db.session.commit()
        return material

    @staticmethod
    def delete_material(material_id: str) -> bool:
        """Delete a material if not in use by any parts."""
        material = Material.query.get(material_id)
        if not material:
            return False

        # Check if any parts use this material
        in_use = Part.query.filter_by(material_id=material_id).first()
        if in_use:
            return False

        db.session.delete(material)
        db.session.commit()
        return True

    # --- Cutting Parameter Methods ---

    @staticmethod
    def tool_size_key(size: float) -> str:
        """Get the key a tool size is stored under in a material's gcode_standards."""
        return str(size)

    @staticmethod
    def update_cutting_params(changes: List[Dict]) -> List[Dict]:
        """
        Apply edits to individual cutting parameters, across any number of
        materials. Parameters that are not named are left as they are.

        Each change has material_id, tool_type, size (the tool size key),
        param and value; a value of None clears the parameter.

        All changes are applied, or none are. Returns an empty list when they
        were applied, otherwise one {'field': 'changes.<index>', 'message': ...}
        per problem.
        """
        errors = []
        materials = {}  # material_id -> Material, or None if there is no such material
        standards = {}  # material_id -> edited copy of its gcode_standards
        edited_rows = {}  # (material_id, tool_type, size) -> index of the last change to it
        tool_sizes = {
            tool_type: {
                SettingsService.tool_size_key(tool.size)
                for tool in SettingsService.get_tools_by_type(tool_type)
            }
            for tool_type in TOOL_TYPE_INFO
        }

        def fail(index: int, message: str):
            errors.append({'field': f'changes.{index}', 'message': message})

        for index, change in enumerate(changes):
            material_id, tool_type = change['material_id'], change['tool_type']
            size, param, value = change['size'], change['param'], change['value']

            if material_id not in materials:
                material = Material.query.get(material_id)
                materials[material_id] = material
                if material:
                    standards[material_id] = copy.deepcopy(material.gcode_standards or {})
            info = TOOL_TYPE_INFO.get(tool_type)

            if not materials[material_id]:
                fail(index, 'Material not found')
            elif not info:
                fail(index, f"Unknown tool type '{tool_type}'")
            elif param not in info['params']:
                fail(index, f"'{param}' is not a parameter of {info['label'].lower()}")
            elif size not in tool_sizes[tool_type]:
                fail(index, f'No tool of size {size} in the tool library')
            elif value is not None and value <= 0:
                fail(index, 'Must be greater than 0')
            else:
                row = standards[material_id].setdefault(tool_type, {}).setdefault(size, {})
                if value is None:
                    row.pop(param, None)
                else:
                    row[param] = round(value) if CUTTING_PARAMS[param]['integer'] else float(value)
                edited_rows[(material_id, tool_type, size)] = index

        # A material and tool pair needs every parameter, or none of them
        for (material_id, tool_type, size), index in edited_rows.items():
            by_size = standards[material_id][tool_type]
            missing = [
                CUTTING_PARAMS[param]['label']
                for param in TOOL_TYPE_INFO[tool_type]['params'] if param not in by_size[size]
            ]
            if not by_size[size]:
                del by_size[size]
                if not by_size:
                    del standards[material_id][tool_type]
            elif missing:
                fail(index, f"Also set {', '.join(missing)}, or clear the whole row")

        if errors:
            return errors

        for material_id, edited in standards.items():
            materials[material_id].gcode_standards = edited
        db.session.commit()
        return []

    # --- Machine Settings Methods ---

    # What the machine's limits are set to until they are measured at the
    # machine (plans/machine-control/09-bring-up.md). Chosen to refuse a typo,
    # not to describe the OMIO: the spindle's lowest speed is not known, so 0
    MACHINE_PLACEHOLDERS = {
        'max_z': 4.0, 'max_feed': 200.0, 'spindle_min_rpm': 0.0, 'spindle_max_rpm': 24000.0,
        'probe_max_travel': 1.0,
    }

    @staticmethod
    def get_machine_settings() -> MachineSettings:
        """Get machine settings singleton, creating with defaults if missing."""
        settings = MachineSettings.query.get(1)
        if not settings:
            settings = MachineSettings(id=1)
            db.session.add(settings)
            db.session.commit()
        return settings

    @staticmethod
    def update_machine_settings(data: Dict) -> MachineSettings:
        """Update machine settings."""
        settings = SettingsService.get_machine_settings()

        if 'name' in data:
            settings.name = data['name']
        if 'max_x' in data:
            settings.max_x = float(data['max_x'])
        if 'max_y' in data:
            settings.max_y = float(data['max_y'])
        # The puck's height has no placeholder: a made-up one is a wrong depth
        for name in (*SettingsService.MACHINE_PLACEHOLDERS, 'probe_height'):
            if name in data:
                setattr(settings, name, float(data[name]))
        if 'units' in data:
            settings.units = data['units']
        if 'controller_type' in data:
            settings.controller_type = data['controller_type']
        if 'supports_subroutines' in data:
            settings.supports_subroutines = bool(data['supports_subroutines'])
        if 'supports_canned_cycles' in data:
            settings.supports_canned_cycles = bool(data['supports_canned_cycles'])
        if 'gcode_base_path' in data:
            settings.gcode_base_path = data['gcode_base_path']

        db.session.commit()
        return settings

    # --- General Settings Methods ---

    @staticmethod
    def get_general_settings() -> GeneralSettings:
        """Get general settings singleton, creating with defaults if missing."""
        settings = GeneralSettings.query.get(1)
        if not settings:
            settings = GeneralSettings(id=1)
            db.session.add(settings)
            db.session.commit()
        return settings

    @staticmethod
    def update_general_settings(data: Dict) -> GeneralSettings:
        """Update general settings."""
        settings = SettingsService.get_general_settings()

        if 'safety_height' in data:
            settings.safety_height = float(data['safety_height'])
        if 'travel_height' in data:
            settings.travel_height = float(data['travel_height'])
        if 'spindle_warmup_seconds' in data:
            settings.spindle_warmup_seconds = int(data['spindle_warmup_seconds'])
        if 'circle_lead_in_type' in data:
            settings.circle_lead_in_type = data['circle_lead_in_type']
        if 'hexagon_lead_in_type' in data:
            settings.hexagon_lead_in_type = data['hexagon_lead_in_type']
        if 'line_lead_in_type' in data:
            settings.line_lead_in_type = data['line_lead_in_type']
        if 'ramp_angle' in data:
            settings.ramp_angle = float(data['ramp_angle'])
        if 'first_pass_feed_factor' in data:
            settings.first_pass_feed_factor = float(data['first_pass_feed_factor'])
        if 'max_stepdown_factor' in data:
            settings.max_stepdown_factor = float(data['max_stepdown_factor'])
        if 'corner_slowdown_enabled' in data:
            settings.corner_slowdown_enabled = bool(data['corner_slowdown_enabled'])
        if 'corner_feed_factor' in data:
            settings.corner_feed_factor = float(data['corner_feed_factor'])
        if 'arc_slowdown_enabled' in data:
            settings.arc_slowdown_enabled = bool(data['arc_slowdown_enabled'])
        if 'arc_feed_factor' in data:
            settings.arc_feed_factor = float(data['arc_feed_factor'])
        if 'allow_negative_coordinates' in data:
            settings.allow_negative_coordinates = bool(data['allow_negative_coordinates'])
        if 'cut_through_buffer' in data:
            settings.cut_through_buffer = float(data['cut_through_buffer'])
        if 'rapid_clearance' in data:
            settings.rapid_clearance = float(data['rapid_clearance'])
        if 'depth_allowance' in data:
            settings.depth_allowance = float(data['depth_allowance'])

        db.session.commit()
        return settings

    # --- Tool Methods ---

    @staticmethod
    def get_all_tools() -> List[Tool]:
        """Get all tools, ordered by tool_type then size."""
        return Tool.query.order_by(Tool.tool_type, Tool.size).all()

    @staticmethod
    def get_tool(tool_id: int) -> Optional[Tool]:
        """Get a single tool by ID."""
        return Tool.query.get(tool_id)

    @staticmethod
    def get_tools_by_type(tool_type: str) -> List[Tool]:
        """Get tools filtered by type, ordered by size."""
        return Tool.query.filter_by(tool_type=tool_type).order_by(Tool.size).all()

    @staticmethod
    def create_tool(data: Dict) -> Tool:
        """Create a new tool from dict."""
        tool = Tool(
            tool_type=data['tool_type'],
            size=float(data['size']),
            size_unit=data.get('size_unit', 'in'),
            description=data.get('description', ''),
            tip_compensation=float(data['tip_compensation']) if data.get('tip_compensation') else 0.0
        )
        db.session.add(tool)
        db.session.commit()
        return tool

    @staticmethod
    def update_tool(tool_id: int, data: Dict) -> Optional[Tool]:
        """Update an existing tool."""
        tool = Tool.query.get(tool_id)
        if not tool:
            return None

        if 'tool_type' in data:
            tool.tool_type = data['tool_type']
        if 'size' in data:
            tool.size = float(data['size'])
        if 'size_unit' in data:
            tool.size_unit = data['size_unit']
        if 'description' in data:
            tool.description = data['description']
        if 'tip_compensation' in data:
            tool.tip_compensation = float(data['tip_compensation']) if data['tip_compensation'] else 0.0

        db.session.commit()
        return tool

    @staticmethod
    def delete_tool(tool_id: int) -> bool:
        """Delete a tool."""
        tool = Tool.query.get(tool_id)
        if not tool:
            return False

        db.session.delete(tool)
        db.session.commit()
        return True

    # --- Season Methods ---

    @staticmethod
    def get_seasons() -> List[Season]:
        """Get all seasons, ordered by name."""
        return Season.query.order_by(Season.name).all()

    @staticmethod
    def get_season(season_id: int) -> Optional[Season]:
        """Get a single season by ID."""
        return Season.query.get(season_id)

    @staticmethod
    def get_current_season() -> Optional[Season]:
        """
        Get the season new parts go into, or None if there are no seasons.

        If none has been chosen, the last season by name becomes the current one.
        """
        settings = SettingsService.get_general_settings()
        if settings.current_season is None:
            latest = Season.query.order_by(Season.name.desc()).first()
            if latest:
                settings.current_season = latest
                db.session.commit()
        return settings.current_season

    @staticmethod
    def create_season(name: str) -> Season:
        """Create a season. It becomes the current one only if it is the first."""
        name = name.strip()
        if Season.query.filter_by(name=name).first():
            raise ConflictError(f"A season named '{name}' already exists")

        is_first = SettingsService.get_current_season() is None
        season = Season(name=name)
        db.session.add(season)
        if is_first:
            SettingsService.get_general_settings().current_season = season
        db.session.commit()
        return season

    @staticmethod
    def set_current_season(season_id: int) -> Season:
        """Choose the season new parts go into."""
        season = Season.query.get(season_id)
        if not season:
            raise NotFoundError('Season')

        SettingsService.get_general_settings().current_season = season
        db.session.commit()
        return season

    # --- Category Methods ---

    @staticmethod
    def get_categories() -> List[Category]:
        """Get all categories, ordered by name."""
        return Category.query.order_by(db.func.lower(Category.name)).all()

    @staticmethod
    def find_category(name: str) -> Optional[Category]:
        """Find a category by name, ignoring case."""
        return Category.query.filter(
            db.func.lower(Category.name) == name.strip().lower()
        ).first()

    @staticmethod
    def get_or_create_category(name: str) -> Category:
        """
        Get the category with this name (ignoring case), creating it if there
        is none. A new category is added to the session but not committed, so
        it is saved together with whatever uses it.
        """
        category = SettingsService.find_category(name)
        if not category:
            category = Category(name=name.strip())
            db.session.add(category)
        return category

    @staticmethod
    def rename_category(category_id: int, name: str) -> Category:
        """Rename a category, for every part in it."""
        category = Category.query.get(category_id)
        if not category:
            raise NotFoundError('Category')

        existing = SettingsService.find_category(name)
        if existing and existing.id != category.id:
            raise ConflictError(f"A category named '{existing.name}' already exists")

        category.name = name.strip()
        db.session.commit()
        return category
