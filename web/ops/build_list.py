"""Build list ops: what a project needs to make and to buy, what is in the bins, and orders.

AI may do all of it, for the person it is signed in as. It can't see a bin or a box, so what is in one is
what the person told it: the descriptions and guides/project-list-for-claude.md say so. An order it starts is
the person's.
"""
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import Field

from web.ops.core import NoInput, OpContext, OpInput, OpKind, OpOutput, op
from web.ops.parts import Category, ProjectIdInput, ProjectRef, Season
from web.services.build_list_service import BuildListService

Kind = Literal['cut', 'print', 'buy']
MOST = 100_000
_ITEM_ID = "Of a 'buy' line in get_build_list."


# --- Shapes ---

class BuildLine(OpOutput):
    """One thing a project needs. ``kind`` is 'cut' or 'print' (made) or 'buy'. ``have`` is how many
    are in the bin, ``from_before`` how many of those were made before the part last changed, and
    ``to_get`` what is still to make or order. ``check_lab``: nobody has looked if we have it."""
    kind: str
    id: str
    name: str
    category: Category
    need: int
    unit: str = ''
    have: int
    on_order: int
    to_get: int
    done: bool
    from_before: int = 0
    check_lab: bool = False
    store: str = ''
    url: str = ''
    note: str = ''
    asked_by: Optional[str] = None
    ordering_by: Optional[str] = None


class OrderLine(OpOutput):
    """``quantity`` is null until the order is placed."""
    item_id: str
    quantity: Optional[int] = None
    came: int = 0


class OrderRef(OpOutput):
    id: int
    store: str
    number: str = ''
    by: Optional[str] = None
    started_at: datetime
    placed_at: Optional[datetime] = None


class Order(OrderRef):
    lines: List[OrderLine]


class PrintToCount(OpOutput):
    """A print that is done, and nobody has said how many are good."""
    id: str
    printed_part_id: str
    part_name: str
    copies: int
    sent_by: Optional[str] = None


class BuildList(OpOutput):
    """``carts`` are orders someone started and hasn't placed."""
    project: ProjectRef
    lines: List[BuildLine]
    carts: List[Order]
    orders: List[Order]
    prints: List[PrintToCount]


class BuildListChanged(OpOutput):
    saved: bool = True


class OrderStarted(OpOutput):
    """``taken`` is what was left out, as someone else is ordering it."""
    order_id: int
    taken: List[str]


class LabChecked(OpOutput):
    """``already`` is the names of those someone else had just checked. They are left as they are."""
    already: List[str]


class BoughtItem(OpOutput):
    id: str
    name: str
    season: Season
    project: ProjectRef
    category: Category
    need: int
    unit: str = ''
    store: str = ''
    url: str = ''
    note: str = ''


class BoughtItemList(OpOutput):
    items: List[BoughtItem]


class BoughtItemDeleted(OpOutput):
    item_id: str
    deleted: bool = True


class Store(OpOutput):
    """``sites`` are the web addresses whose links fill it in."""
    name: str
    sites: List[str]


class StoreList(OpOutput):
    stores: List[Store]


class Change(OpOutput):
    """``can_undo``: it can still be taken back, with undo_build_change."""
    id: int
    line_id: str
    can_undo: bool
    what: str
    by: Optional[str] = None
    at: datetime


class RecentChange(Change):
    """``name`` is its line's."""
    name: str


class RecentChanges(OpOutput):
    changes: List[RecentChange]


class LineHistory(OpOutput):
    changes: List[Change]
    orders: List[OrderRef]


# --- Inputs ---

class LineRef(OpInput):
    kind: Kind = Field(description='From get_build_list.')
    id: str = Field(description='From get_build_list, list_parts or list_printed_parts.')


class ItemRef(OpInput):
    item_id: str = Field(description=_ITEM_ID)


class LineNeed(LineRef):
    need: int = Field(ge=0, le=MOST, description='How many the project needs. 0: not needed.')


class SetNeedInput(OpInput):
    lines: List[LineNeed] = Field(min_length=1, max_length=500, description='The lines to change.')


class PutInBinInput(LineRef):
    count: int = Field(ge=0, le=MOST, description='How many were added. 0: looked in the lab, found none.')


class FoundItem(ItemRef):
    count: int = Field(ge=0, le=MOST, description='How many were found, and are in the bin. 0: none.')


class CheckLabInput(OpInput):
    items: List[FoundItem] = Field(min_length=1, max_length=500, description='What was looked for.')


class LineCount(LineRef):
    have: int = Field(ge=0, le=MOST, description='How many are in the bin.')


class CountBinInput(OpInput):
    lines: List[LineCount] = Field(min_length=1, max_length=500, description='What was counted.')


class GoodPrintsInput(OpInput):
    print_id: str = Field(description="The print's id, from get_build_list.")
    good: int = Field(ge=0, description='How many came out well, and are in the bin.')


class NewItem(OpInput):
    name: str = Field(min_length=1, max_length=200, description='What it is, with its part number.')
    category: str = Field(min_length=1, max_length=100, description='As for create_part.')
    need: int = Field(default=1, ge=1, le=MOST, description='How many, spares included.')
    unit: str = Field(default='', max_length=20, description='E.g. "ft". Empty for single things.')
    url: str = Field(default='', max_length=2000, description='The exact product page. Never guess one.')
    store: str = Field(default='', max_length=100, description="Default: the link's.")
    note: str = Field(default='', max_length=500, description='What the buyer must know: size, where used.')
    check_lab: bool = Field(default=True, description='We may have it: someone looks before it is bought.')


class AddItemsInput(ProjectIdInput):
    items: List[NewItem] = Field(min_length=1, max_length=200, description='What to buy.')


class UpdateItemInput(ItemRef):
    """Only the fields that are sent are changed."""
    name: str = Field(default=None, min_length=1, max_length=200, description='New name.')
    category: str = Field(default=None, min_length=1, max_length=100, description='As for create_part.')
    need: int = Field(default=None, ge=0, le=MOST, description='How many. 0: not needed.')
    unit: str = Field(default=None, max_length=20, description='E.g. "ft".')
    url: str = Field(default=None, max_length=2000, description='The exact product page.')
    store: str = Field(default=None, max_length=100, description="Empty: the link's.")
    note: str = Field(default=None, max_length=500, description='What the buyer must know.')


class SearchItemsInput(OpInput):
    query: str = Field(min_length=1, max_length=200, description='Words that are all in the name.')


class StartOrderInput(OpInput):
    item_ids: List[str] = Field(min_length=1, max_length=500, description='Items from one store.')


class StoreOrderRef(OpInput):
    order_id: int = Field(description='From get_build_list.')


class TakeOffOrderInput(StoreOrderRef):
    item_ids: Optional[List[str]] = Field(default=None, description='Default: everything, which cancels it.')


class OrderedItem(ItemRef):
    quantity: int = Field(ge=1, le=MOST, description='How many were ordered.')


class _Placed(OpInput):
    store: str = Field(min_length=1, max_length=100, description='Where it was ordered.')
    number: str = Field(default='', max_length=100, description='Order number.')
    lines: List[OrderedItem] = Field(min_length=1, max_length=500, description='What was ordered.')


class PlaceOrderInput(StoreOrderRef, _Placed):
    pass


class RecordOrderInput(_Placed):
    pass


class CorrectedItem(ItemRef):
    quantity: int = Field(ge=0, le=MOST, description='0: not ordered.')


class CorrectOrderInput(StoreOrderRef):
    """Only the fields that are sent are changed."""
    store: str = Field(default=None, min_length=1, max_length=100, description='Where it was ordered.')
    number: str = Field(default=None, max_length=100, description='Order number.')
    lines: List[CorrectedItem] = Field(default=None, max_length=500, description='Right amounts.')


class UndoInput(OpInput):
    change_id: int = Field(description='From list_build_changes or get_build_line_history.')


class CameItem(ItemRef):
    count: int = Field(ge=0, le=MOST, description='How many went in the bin.')


class ReceiveOrderInput(StoreOrderRef):
    lines: List[CameItem] = Field(min_length=1, max_length=500, description='What came.')


class NotComingInput(StoreOrderRef):
    item_ids: List[str] = Field(min_length=1, max_length=500, description='What to stop waiting for.')


SAVED = BuildListChanged()


def _person(ctx: OpContext) -> Optional[str]:
    """Whose order it is, also when Claude acts for them."""
    return ctx.person or ctx.actor


# --- Looking ---

@op(
    name='get_build_list',
    description='What a project needs: each part to cut, to 3D print and to buy, how many are in the bin and on order.',
    kind=OpKind.READ,
    input=ProjectIdInput,
    output=BuildList,
)
def get_build_list(params: ProjectIdInput, ctx: OpContext):
    return BuildListService.get(params.project_id)


@op(
    name='get_build_line_history',
    description="What people did to one line of a project's build list, the latest first, and its orders.",
    kind=OpKind.READ,
    input=LineRef,
    output=LineHistory,
)
def get_build_line_history(params: LineRef, ctx: OpContext):
    return BuildListService.history(params.kind, params.id)


@op(
    name='list_build_changes',
    description="The last things people did to a project's build list, the latest first.",
    kind=OpKind.READ,
    input=ProjectIdInput,
    output=RecentChanges,
)
def list_build_changes(params: ProjectIdInput, ctx: OpContext):
    return {'changes': BuildListService.recent(params.project_id)}


@op(
    name='undo_build_change',
    description='Take back a mistake on a build list: a count, lab check, what came, an order. Say what you undo.',
    kind=OpKind.WRITE,
    input=UndoInput,
    output=BuildListChanged,
)
def undo_build_change(params: UndoInput, ctx: OpContext):
    BuildListService.undo(params.change_id, ctx.actor)
    return SAVED


@op(
    name='list_stores',
    description='Stores things were bought from, in any project.',
    kind=OpKind.READ,
    input=NoInput,
    output=StoreList,
)
def list_stores(params: NoInput, ctx: OpContext):
    return {'stores': BuildListService.stores()}


@op(
    name='search_bought_items',
    description='Find things to buy by name, in every project of every season.',
    kind=OpKind.READ,
    input=SearchItemsInput,
    output=BoughtItemList,
)
def search_bought_items(params: SearchItemsInput, ctx: OpContext):
    return {'items': BuildListService.search(params.query.split())}


# --- The list ---

@op(
    name='set_need',
    description='Set how many of parts, prints and bought items a project needs. Not a new version of a part.',
    kind=OpKind.WRITE,
    input=SetNeedInput,
    output=BuildListChanged,
)
def set_need(params: SetNeedInput, ctx: OpContext):
    BuildListService.set_need([line.model_dump() for line in params.lines], ctx.actor)
    return SAVED


@op(
    name='add_bought_items',
    description="Add things to buy to a project's build list. Look at the list first: nothing twice.",
    kind=OpKind.WRITE,
    input=AddItemsInput,
    output=BoughtItemList,
)
def add_bought_items(params: AddItemsInput, ctx: OpContext):
    return {'items': BuildListService.add_items(
        params.project_id, [item.model_dump() for item in params.items], ctx.actor)}


@op(
    name='update_bought_item',
    description='Change something to buy. Only the fields sent change.',
    kind=OpKind.WRITE,
    input=UpdateItemInput,
    output=BoughtItem,
)
def update_bought_item(params: UpdateItemInput, ctx: OpContext):
    return BuildListService.update_item(
        params.item_id, params.model_dump(exclude_unset=True, exclude={'item_id'}), ctx.actor)


@op(
    name='delete_bought_item',
    description='Delete something to buy that was added by mistake. Refused once ordered or in a bin. Not undoable.',
    kind=OpKind.DESTRUCTIVE,
    input=ItemRef,
    output=BoughtItemDeleted,
)
def delete_bought_item(params: ItemRef, ctx: OpContext):
    BuildListService.delete_item(params.item_id)
    return {'item_id': params.item_id}


# --- The bins ---

@op(
    name='put_in_bin',
    description='Add what the user made or found to the bin. Give only numbers they said.',
    kind=OpKind.WRITE,
    input=PutInBinInput,
    output=BuildListChanged,
)
def put_in_bin(params: PutInBinInput, ctx: OpContext):
    BuildListService.put_in_bin(params.kind, params.id, params.count, ctx.actor)
    return SAVED


@op(
    name='record_lab_check',
    description='Say what the user found in the lab, of items to check there. It goes in the bins. Give only numbers they said.',
    kind=OpKind.WRITE,
    input=CheckLabInput,
    output=LabChecked,
)
def record_lab_check(params: CheckLabInput, ctx: OpContext):
    return {'already': BuildListService.check_lab([item.model_dump() for item in params.items], ctx.actor)}


@op(
    name='count_bin',
    description='Set how many are in the bin, when the user counted or the number is wrong. Give only numbers they said.',
    kind=OpKind.WRITE,
    input=CountBinInput,
    output=BuildListChanged,
)
def count_bin(params: CountBinInput, ctx: OpContext):
    BuildListService.count_bin([line.model_dump() for line in params.lines], ctx.actor)
    return SAVED


@op(
    name='keep_older_parts',
    description='Say that parts made before the last change are still fine. Only if the user says so.',
    kind=OpKind.WRITE,
    input=LineRef,
    output=BuildListChanged,
)
def keep_older_parts(params: LineRef, ctx: OpContext):
    BuildListService.keep_older(params.kind, params.id, ctx.actor)
    return SAVED


@op(
    name='count_good_prints',
    description='Say how many of a finished 3D print the user says are good. They go in the bin.',
    kind=OpKind.WRITE,
    input=GoodPrintsInput,
    output=BuildListChanged,
)
def count_good_prints(params: GoodPrintsInput, ctx: OpContext):
    BuildListService.good_prints(params.print_id, params.good, ctx.actor)
    return SAVED


# --- Orders ---

@op(
    name='start_order',
    description='Say the user is about to order these, so nobody else does. It buys nothing. Only if they say they will.',
    kind=OpKind.WRITE,
    input=StartOrderInput,
    output=OrderStarted,
)
def start_order(params: StartOrderInput, ctx: OpContext):
    return BuildListService.start_order(params.item_ids, ctx.actor, _person(ctx))


@op(
    name='take_over_order',
    description="Make someone else's order, not placed yet, the user's.",
    kind=OpKind.WRITE,
    input=StoreOrderRef,
    output=BuildListChanged,
)
def take_over_order(params: StoreOrderRef, ctx: OpContext):
    BuildListService.take_over(params.order_id, ctx.actor, _person(ctx))
    return SAVED


@op(
    name='take_off_order',
    description="Take items off the user's order, if it isn't placed yet, or cancel it.",
    kind=OpKind.WRITE,
    input=TakeOffOrderInput,
    output=BuildListChanged,
)
def take_off_order(params: TakeOffOrderInput, ctx: OpContext):
    BuildListService.take_off(params.order_id, params.item_ids, ctx.actor, _person(ctx))
    return SAVED


@op(
    name='place_order',
    description="Say the user has placed their started order, and how many of each. What is left out is to be bought again.",
    kind=OpKind.WRITE,
    input=PlaceOrderInput,
    output=BuildListChanged,
)
def place_order(params: PlaceOrderInput, ctx: OpContext):
    BuildListService.place(params.order_id, params.store, params.number,
                           [line.model_dump() for line in params.lines], ctx.actor, _person(ctx))
    return SAVED


@op(
    name='record_order',
    description='Write down an order a person already placed. It buys nothing.',
    kind=OpKind.WRITE,
    input=RecordOrderInput,
    output=OrderRef,
)
def record_order(params: RecordOrderInput, ctx: OpContext):
    return BuildListService.record(params.store, params.number, [line.model_dump() for line in params.lines],
                                   ctx.actor, _person(ctx))


@op(
    name='correct_order',
    description="Correct a placed order's store, number or amounts.",
    kind=OpKind.WRITE,
    input=CorrectOrderInput,
    output=OrderRef,
)
def correct_order(params: CorrectOrderInput, ctx: OpContext):
    return BuildListService.correct(
        params.order_id, params.model_dump(exclude_unset=True, exclude={'order_id'}), ctx.actor)


@op(
    name='receive_order',
    description='Say what the user says came of an order and is in the bins. The rest stays on order.',
    kind=OpKind.WRITE,
    input=ReceiveOrderInput,
    output=BuildListChanged,
)
def receive_order(params: ReceiveOrderInput, ctx: OpContext):
    BuildListService.receive(params.order_id, [line.model_dump() for line in params.lines], ctx.actor)
    return SAVED


@op(
    name='stop_waiting_for_items',
    description='Say the rest of some items on an order is not coming: it is to be bought again.',
    kind=OpKind.WRITE,
    input=NotComingInput,
    output=BuildListChanged,
)
def stop_waiting_for_items(params: NotComingInput, ctx: OpContext):
    BuildListService.not_coming(params.order_id, params.item_ids, ctx.actor)
    return SAVED
