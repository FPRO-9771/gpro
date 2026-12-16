"""Settings ops: machine and general G-code settings (one shared set each)."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.services.settings_service import SettingsService


LeadInType = Literal['none', 'ramp', 'trace']


# --- Shapes ---
# Each settings group lists its fields once. The output model and the update
# input model both inherit them, so they can't drift apart.

class MachineSettingsFields(BaseModel):
    name: Optional[str] = Field(default=None, description='Machine name.')
    max_x: Optional[float] = Field(
        default=None, gt=0, description='Usable X travel in inches.')
    max_y: Optional[float] = Field(
        default=None, gt=0, description='Usable Y travel in inches.')
    max_z: Optional[float] = Field(
        default=None, gt=0,
        description='Z travel in inches: the most a program may rise and fall in all. '
                    'A placeholder until measured at the machine.')
    max_feed: Optional[float] = Field(
        default=None, gt=0,
        description="The machine's top speed, in inches a minute. No feed may be above "
                    'it. A placeholder until read from the controller.')
    spindle_min_rpm: Optional[float] = Field(
        default=None, ge=0,
        description='Slowest the spindle runs, RPM. A placeholder until measured.')
    spindle_max_rpm: Optional[float] = Field(
        default=None, gt=0,
        description='Fastest the spindle runs, RPM. A placeholder until measured.')
    units: Optional[str] = Field(default=None, description="'inches' or 'mm'.")
    controller_type: Optional[str] = Field(
        default=None,
        description="Machine controller: 'mach3', 'mach4', 'grblhal', 'grbl' or 'linuxcnc'. "
                    "It decides the G-code dialect written: grblHAL and GRBL get one "
                    "program with no subroutine files; the others get Mach3's.")
    supports_subroutines: Optional[bool] = Field(
        default=None, description='Controller supports M98 subroutine calls.')
    supports_canned_cycles: Optional[bool] = Field(
        default=None, description='Controller supports G83 peck drilling.')
    gcode_base_path: Optional[str] = Field(
        default=None,
        description='Folder on the machine PC where G-code is stored (used in M98 paths).')


class ProbeSettingsFields(BaseModel):
    probe_height: Optional[float] = Field(
        default=None, ge=0, le=4,
        description="The height of the probe's puck, in inches. Not set until it has "
                    'been measured; Z cannot be probed until then. A wrong height is a '
                    'wrong depth on every cut.')
    probe_max_travel: Optional[float] = Field(
        default=None, gt=0, le=4,
        description='How far down to go looking for the puck, in inches.')


class MachineSettings(ProbeSettingsFields, MachineSettingsFields, OpOutput):
    pass


class UpdateMachineSettingsInput(MachineSettingsFields, OpInput):
    """Only the fields that are sent are changed."""


class UpdateProbeSettingsInput(ProbeSettingsFields, OpInput):
    """Only the fields that are sent are changed."""


class GeneralSettingsFields(BaseModel):
    safety_height: Optional[float] = Field(
        default=None, description='Z height in inches for rapid moves clear of clamps.')
    travel_height: Optional[float] = Field(
        default=None, description='Z height in inches for moves between cuts.')
    spindle_warmup_seconds: Optional[int] = Field(
        default=None, ge=0, description='Dwell after spindle start, in seconds.')
    circle_lead_in_type: Optional[LeadInType] = Field(
        default=None, description="Lead-in for circles: 'none', 'ramp' or 'trace'.")
    hexagon_lead_in_type: Optional[LeadInType] = Field(
        default=None, description="Lead-in for hexagons: 'none', 'ramp' or 'trace'.")
    line_lead_in_type: Optional[LeadInType] = Field(
        default=None, description="Lead-in for line paths: 'none', 'ramp' or 'trace'.")
    ramp_angle: Optional[float] = Field(
        default=None,
        description='Entry angle of a ramp and steepest slope of a trace, in degrees '
                    '(2-5 recommended).')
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
        description='Extra Z depth in inches on cut jobs to ensure separation.')
    rapid_clearance: Optional[float] = Field(
        default=None, ge=0,
        description='How far above the surface of the stock every rapid stays, in '
                    'inches. The tool is fed the rest of the way down. 0 lets a rapid '
                    'go to the surface itself.')
    depth_allowance: Optional[float] = Field(
        default=None, ge=0,
        description='How far below the underside of the stock a program may go, in '
                    'inches, before it is refused. Room for the cut-through buffer '
                    "and a drill's tip.")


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
    name='update_probe_settings',
    description="Change the probe's settings: the height of its puck and how far down to "
                'look for it. Only the fields sent are changed.',
    kind=OpKind.WRITE,
    input=UpdateProbeSettingsInput,
    output=MachineSettings,
    mentor_only=True,
)
def update_probe_settings(params: UpdateProbeSettingsInput, ctx: OpContext):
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
