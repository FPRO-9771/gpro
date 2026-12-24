"""Library ops: materials, tools and cutting parameters shared by every part."""
from typing import Dict, List, Literal, Optional, Union

from pydantic import Field, field_validator

from src.constants import CUTTING_PARAMS
from web.ops.core import (
    NoInput, OpConflict, OpContext, OpInput, OpInvalid, OpKind, OpNotFound, OpOutput,
    op, require
)
from web.services.gcode_service import GCodeService
from web.services.settings_service import SettingsService

MaterialForm = Literal['sheet', 'tube']
ToolType = Literal['drill', 'end_mill_1flute', 'end_mill_2flute']
CuttingParamName = Literal[tuple(CUTTING_PARAMS)]

# {tool_type: {tool size as a string: {param name: value}}}
GCodeStandards = Dict[str, Dict[str, Dict[str, Union[int, float]]]]

_STANDARDS_HELP = (
    'Cutting parameters by tool type, then size: {"drill": {"0.125": '
    '{"spindle_speed": 1000, "feed_rate": 2, "plunge_rate": 1, "pecking_depth": 0.05}}}. '
    'End mills have pass_depth, not pecking_depth.'
)


# --- Material shapes ---

class Material(OpOutput):
    id: str
    display_name: str
    base_material: str
    form: str
    thickness: Optional[float] = None
    outer_width: Optional[float] = None
    outer_height: Optional[float] = None
    wall_thickness: Optional[float] = None
    gcode_standards: GCodeStandards = Field(default_factory=dict)

    @field_validator('gcode_standards', mode='before')
    @classmethod
    def _empty_standards(cls, value):
        return value or {}


class MaterialList(OpOutput):
    materials: List[Material]


class MaterialDeleted(OpOutput):
    material_id: str
    deleted: bool = True


class MaterialRef(OpInput):
    material_id: str = Field(description='From list_materials.')


class CreateMaterialInput(OpInput):
    id: str = Field(min_length=1, description='Unique id, e.g. "aluminum_sheet_0125".')
    display_name: str = Field(min_length=1, description='Name to show.')
    base_material: str = Field(min_length=1, description='E.g. "aluminum".')
    form: MaterialForm = Field(description='Kind of stock.')
    thickness: Optional[float] = Field(
        default=None, gt=0, description='Sheets only.')
    outer_width: Optional[float] = Field(
        default=None, gt=0, description='Tubes only.')
    outer_height: Optional[float] = Field(
        default=None, gt=0, description='Tubes only.')
    wall_thickness: Optional[float] = Field(
        default=None, gt=0, description='Tubes only.')
    gcode_standards: GCodeStandards = Field(
        default_factory=dict, description=_STANDARDS_HELP)


class UpdateMaterialInput(OpInput):
    """Only the fields that are sent are changed."""
    material_id: str = Field(description='From list_materials.')
    display_name: str = Field(
        default=None, min_length=1, description='Name to show.')
    base_material: str = Field(
        default=None, min_length=1, description='E.g. "aluminum".')
    form: MaterialForm = Field(default=None, description='Kind of stock.')
    thickness: Optional[float] = Field(
        default=None, gt=0, description='Sheets only. Null to clear.')
    outer_width: Optional[float] = Field(
        default=None, gt=0, description='Tubes only. Null to clear.')
    outer_height: Optional[float] = Field(
        default=None, gt=0, description='Tubes only. Null to clear.')
    wall_thickness: Optional[float] = Field(
        default=None, gt=0, description='Tubes only. Null to clear.')
    gcode_standards: GCodeStandards = Field(
        default=None, description='Replaces them all. ' + _STANDARDS_HELP)


# --- Tool shapes ---

class Tool(OpOutput):
    id: int
    tool_type: str
    size: float
    size_unit: str
    description: Optional[str] = None
    tip_compensation: Optional[float] = None


class ToolList(OpOutput):
    tools: List[Tool]


class ToolDeleted(OpOutput):
    tool_id: int
    deleted: bool = True


class ToolRef(OpInput):
    tool_id: int = Field(description='From list_tools.')


class ListToolsInput(OpInput):
    tool_type: Optional[ToolType] = Field(
        default=None, description='Default: all types.')


class CreateToolInput(OpInput):
    tool_type: ToolType = Field(description='Kind of tool.')
    size: float = Field(gt=0, description='Diameter, in size_unit.')
    size_unit: Literal['in', 'mm'] = Field(default='in', description='Unit of size.')
    description: Optional[str] = Field(
        default=None, description='Label, e.g. \'1/8" drill\'.')
    tip_compensation: Optional[float] = Field(
        default=None, ge=0,
        description='Drills only: extra depth for the drill point, in inches.')


class UpdateToolInput(OpInput):
    """Only the fields that are sent are changed."""
    tool_id: int = Field(description='From list_tools.')
    description: Optional[str] = Field(
        default=None, description='Label.')
    tip_compensation: Optional[float] = Field(
        default=None, ge=0,
        description='Drills only: extra depth for the drill point, in inches.')


# --- Cutting parameter table shapes ---

class CuttingParamColumn(OpOutput):
    name: str
    label: str
    unit: str
    integer: bool


class CuttingParamTool(OpOutput):
    size: str
    description: str


class ToolTypeParams(OpOutput):
    key: str
    label: str
    step: str
    depth_param: str
    params: List[CuttingParamColumn]
    tools: List[CuttingParamTool]


class MaterialCuttingParams(OpOutput):
    id: str
    display_name: str
    base_material: str
    form: str
    depth_known: bool
    cut_depths: Dict[str, Dict[str, float]]
    gcode_standards: GCodeStandards


class CuttingParamsTable(OpOutput):
    tool_types: List[ToolTypeParams]
    materials: List[MaterialCuttingParams]


class CuttingParamChange(OpInput):
    material_id: str = Field(description='From list_materials.')
    tool_type: ToolType = Field(description='Kind of tool.')
    size: str = Field(
        description='Tool size as get_material shows it, e.g. "0.125".')
    param: CuttingParamName = Field(description='The parameter to change.')
    value: Optional[float] = Field(
        gt=0, description='Null to clear.')


class UpdateCuttingParamsInput(OpInput):
    changes: List[CuttingParamChange] = Field(
        min_length=1,
        description='A material and tool must end up with all of their parameters or none.')


# --- Material ops ---

@op(
    name='list_materials',
    description='List the materials (sheet and tube stock).',
    kind=OpKind.READ,
    input=NoInput,
    output=MaterialList,
)
def list_materials(params: NoInput, ctx: OpContext):
    return {'materials': SettingsService.get_all_materials()}


@op(
    name='get_material',
    description='Get a material with its cutting parameters.',
    kind=OpKind.READ,
    input=MaterialRef,
    output=Material,
)
def get_material(params: MaterialRef, ctx: OpContext):
    return require(SettingsService.get_material(params.material_id), 'Material')


@op(
    name='create_material',
    description='Add a material to the shared library. Lengths are inches.',
    kind=OpKind.WRITE,
    input=CreateMaterialInput,
    output=Material,
)
def create_material(params: CreateMaterialInput, ctx: OpContext):
    if SettingsService.get_material(params.id):
        raise OpConflict(f"A material with id '{params.id}' already exists")
    return SettingsService.create_material(params.model_dump())


@op(
    name='update_material',
    description='Change a material, for every part that uses it. Only the fields '
                'sent change. Lengths are inches.',
    kind=OpKind.WRITE,
    input=UpdateMaterialInput,
    output=Material,
)
def update_material(params: UpdateMaterialInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'material_id'})
    return require(SettingsService.update_material(params.material_id, changes), 'Material')


@op(
    name='delete_material',
    description='Permanently delete a material. Refused while any part uses it.',
    kind=OpKind.DESTRUCTIVE,
    input=MaterialRef,
    output=MaterialDeleted,
)
def delete_material(params: MaterialRef, ctx: OpContext):
    require(SettingsService.get_material(params.material_id), 'Material')
    if not SettingsService.delete_material(params.material_id):
        raise OpConflict('Cannot delete material: it is in use by parts')
    return {'material_id': params.material_id}


# --- Tool ops ---

@op(
    name='list_tools',
    description='List the drills and end mills.',
    kind=OpKind.READ,
    input=ListToolsInput,
    output=ToolList,
)
def list_tools(params: ListToolsInput, ctx: OpContext):
    if params.tool_type:
        return {'tools': SettingsService.get_tools_by_type(params.tool_type)}
    return {'tools': SettingsService.get_all_tools()}


@op(
    name='create_tool',
    description='Add a drill or end mill to the shared library.',
    kind=OpKind.WRITE,
    input=CreateToolInput,
    output=Tool,
)
def create_tool(params: CreateToolInput, ctx: OpContext):
    return SettingsService.create_tool(params.model_dump())


@op(
    name='update_tool',
    description="Change a tool's label or tip compensation, for every part that "
                'uses it. Only the fields sent change.',
    kind=OpKind.WRITE,
    input=UpdateToolInput,
    output=Tool,
)
def update_tool(params: UpdateToolInput, ctx: OpContext):
    changes = params.model_dump(exclude_unset=True, exclude={'tool_id'})
    return require(SettingsService.update_tool(params.tool_id, changes), 'Tool')


@op(
    name='delete_tool',
    description='Permanently delete a tool from the shared library.',
    kind=OpKind.DESTRUCTIVE,
    input=ToolRef,
    output=ToolDeleted,
)
def delete_tool(params: ToolRef, ctx: OpContext):
    if not SettingsService.delete_tool(params.tool_id):
        raise OpNotFound('Tool not found')
    return {'tool_id': params.tool_id}


# --- Cutting parameter table ops ---

@op(
    name='get_cutting_params_table',
    description='Get the cutting parameters of every material and tool, to '
                'compare them.',
    kind=OpKind.READ,
    input=NoInput,
    output=CuttingParamsTable,
)
def get_cutting_params_table(params: NoInput, ctx: OpContext):
    return GCodeService.get_cutting_params_table()


@op(
    name='update_cutting_params',
    description='Change cutting parameters, for every part that uses the '
                'materials. All changes are applied or none.',
    kind=OpKind.WRITE,
    input=UpdateCuttingParamsInput,
    output=CuttingParamsTable,
)
def update_cutting_params(params: UpdateCuttingParamsInput, ctx: OpContext):
    errors = SettingsService.update_cutting_params(
        [change.model_dump() for change in params.changes])
    if errors:
        raise OpInvalid(
            '; '.join(f"{error['field']}: {error['message']}" for error in errors),
            details=errors)
    return GCodeService.get_cutting_params_table()
