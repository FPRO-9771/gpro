"""Settings ops: machine and general G-code settings (one shared set each)."""
from typing import Optional

from pydantic import BaseModel, Field

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.settings_service import SettingsService


# --- Shapes ---
# Each settings group lists its fields once. The output model and the update
# input model both inherit them, so they can't drift apart.

class MachineSettingsFields(BaseModel):
    name: Optional[str] = Field(default=None, description='Machine name.')
    max_x: Optional[float] = Field(
        default=None, gt=0, description='Usable X travel in inches.')
    max_y: Optional[float] = Field(
        default=None, gt=0, description='Usable Y travel in inches.')
    units: Optional[str] = Field(default=None, description="'inches' or 'mm'.")
    controller_type: Optional[str] = Field(
        default=None, description="Machine controller, e.g. 'mach3'.")
    supports_subroutines: Optional[bool] = Field(
        default=None, description='Controller supports M98 subroutine calls.')
    supports_canned_cycles: Optional[bool] = Field(
        default=None, description='Controller supports G83 peck drilling.')
    gcode_base_path: Optional[str] = Field(
        default=None,
        description='Folder on the machine PC where G-code is stored (used in M98 paths).')


class MachineSettings(MachineSettingsFields, OpOutput):
    pass


class UpdateMachineSettingsInput(MachineSettingsFields, OpInput):
    """Only the fields that are sent are changed."""


class GeneralSettingsFields(BaseModel):
    safety_height: Optional[float] = Field(
        default=None, description='Z height in inches for rapid moves clear of clamps.')
    travel_height: Optional[float] = Field(
        default=None, description='Z height in inches for moves between cuts.')
    spindle_warmup_seconds: Optional[int] = Field(
        default=None, ge=0, description='Dwell after spindle start, in seconds.')
    circle_lead_in_type: Optional[str] = Field(
        default=None, description="Lead-in for circles: 'none', 'ramp' or 'helical'.")
    hexagon_lead_in_type: Optional[str] = Field(
        default=None, description="Lead-in for hexagons: 'none', 'ramp' or 'helical'.")
    line_lead_in_type: Optional[str] = Field(
        default=None, description="Lead-in for line paths: 'none' or 'ramp'.")
    ramp_angle: Optional[float] = Field(
        default=None, description='Ramp entry angle in degrees (2-5 recommended).')
    helix_pitch: Optional[float] = Field(
        default=None, description='Helical entry Z drop per revolution, in inches.')
    first_pass_feed_factor: Optional[float] = Field(
        default=None, description='Feed multiplier for the first pass, e.g. 0.7.')
    max_stepdown_factor: Optional[float] = Field(
        default=None,
        description='Largest allowed depth per pass as a fraction of tool diameter.')
    corner_slowdown_enabled: Optional[bool] = Field(
        default=None, description='Reduce feed at sharp corners.')
    corner_feed_factor: Optional[float] = Field(
        default=None, description='Feed multiplier at sharp corners, e.g. 0.5.')
    arc_slowdown_enabled: Optional[bool] = Field(
        default=None, description='Reduce feed on arc moves.')
    arc_feed_factor: Optional[float] = Field(
        default=None, description='Feed multiplier on arc moves, e.g. 0.8.')
    allow_negative_coordinates: Optional[bool] = Field(
        default=None,
        description='Allow toolpaths past zero (for exterior cuts at the origin).')
    cut_through_buffer: Optional[float] = Field(
        default=None,
        description='Extra Z depth in inches on cut projects to ensure separation.')


class GeneralSettings(GeneralSettingsFields, OpOutput):
    pass


class UpdateGeneralSettingsInput(GeneralSettingsFields, OpInput):
    """Only the fields that are sent are changed."""


def _changes(params: OpInput) -> dict:
    """Fields the caller actually sent. Null means 'leave unchanged' here."""
    return params.model_dump(exclude_unset=True, exclude_none=True)


# --- Ops ---

@op(
    name='get_machine_settings',
    description='Get the CNC machine configuration: bed size, units and '
                'controller capabilities.',
    kind=OpKind.READ,
    input=NoInput,
    output=MachineSettings,
)
def get_machine_settings(params: NoInput, ctx: OpContext):
    return SettingsService.get_machine_settings()


@op(
    name='update_machine_settings',
    description='Change the CNC machine configuration. Only the fields sent are '
                'changed. Affects all G-code generated afterwards.',
    kind=OpKind.WRITE,
    input=UpdateMachineSettingsInput,
    output=MachineSettings,
)
def update_machine_settings(params: UpdateMachineSettingsInput, ctx: OpContext):
    return SettingsService.update_machine_settings(_changes(params))


@op(
    name='get_general_settings',
    description='Get the shop-wide G-code settings: heights, lead-in strategy '
                'and feed reduction rules.',
    kind=OpKind.READ,
    input=NoInput,
    output=GeneralSettings,
)
def get_general_settings(params: NoInput, ctx: OpContext):
    return SettingsService.get_general_settings()


@op(
    name='update_general_settings',
    description='Change the shop-wide G-code settings. Only the fields sent are '
                'changed. Affects all G-code generated afterwards.',
    kind=OpKind.WRITE,
    input=UpdateGeneralSettingsInput,
    output=GeneralSettings,
)
def update_general_settings(params: UpdateGeneralSettingsInput, ctx: OpContext):
    return SettingsService.update_general_settings(_changes(params))
