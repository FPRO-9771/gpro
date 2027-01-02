"""What a project needs, has and is waiting for: its parts to cut and to print, and what it buys.

The one place that does the arithmetic (plans/project-home/README.md):

- *have* is how many are in the bin: the sum of a line's ``BuildChange`` rows;
- *on order* is what placed orders are still to bring;
- *to get* is what is needed less both, and never under 0.

A line is found by its kind, 'cut', 'print' or 'buy', and its id.
"""
import re
import threading
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple

from web.extensions import db
from web.models import BoughtItem, BuildChange, OrderLine, Part, PrintedPart, PrintRun, StoreOrder
from web.services import web_links
from web.services.errors import ConflictError, InvalidError, NotFoundError
from web.services.project_service import ProjectService
from web.services.settings_service import SettingsService

CUT, PRINT, BUY = 'cut', 'print', 'buy'
# Each kind's model, the BuildChange column with its id, and what to call one
KINDS = {
    CUT: (Part, 'part_id', 'Part'),
    PRINT: (PrintedPart, 'printed_part_id', 'Printed part'),
    BUY: (BoughtItem, 'item_id', 'Item to buy'),
}
OLDER = 'older'     # made_from, for a print of a model that has been replaced since
# BuildChange.undo: what undoing it puts right, as well as how many are in the bin.
# A count sets a number whatever was done before, so what came before one can't be undone until it is
UNDO_BIN, UNDO_COUNT = 'bin', 'count'
UNDO_LAB = 'lab'        # It is to be looked for in the lab again
UNDO_PRINT = 'print'    # GPRO asks again how many are good
UNDO_ORDER = 'order'    # How many are on the order
LATEST = (BuildChange.at.desc(), BuildChange.id.desc())
RECENT = 50     # How many of a project's changes are listed

_ordering = threading.Lock()    # GPRO is one process: nobody else takes an item while it is checked


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)   # as the database gives them back


def _amount(number: int, record: Any) -> str:
    """'2', '25 ft'."""
    return f'{number} {getattr(record, "unit", "")}'.strip()


def _plain(name: str) -> str:
    return re.sub(r'[\W_]', '', name.lower())


def _made_from(kind: str, record: Any) -> Optional[str]:
    """What tells this version of a part from the one before."""
    return {CUT: lambda: str(record.version), PRINT: lambda: record.model}.get(kind, lambda: None)()


class BuildListService:

    # --- Looking ---

    @staticmethod
    def require(kind: str, id: str) -> Any:
        """The part, print or item of a line, or NotFoundError."""
        model, _, label = KINDS[kind]
        record = db.session.get(model, id)
        if not record:
            raise NotFoundError(label)
        return record

    @staticmethod
    def get(project_id: int) -> Dict:
        """
        Everything a project needs.

        Returns:
            'project'; 'lines', by category then name; 'carts' (orders not placed yet) and 'orders'
            (placed, with something still to come), each with its 'lines' from this project; and
            'prints': those done that nobody has said how many are good of
        """
        project = ProjectService.require(project_id)
        orders = BuildListService._orders(project_id)
        coming, carts = defaultdict(int), {}
        for order in orders:
            for line in order['lines']:
                if order['placed_at']:
                    coming[line['item_id']] += line['quantity'] - line['came']
                else:
                    carts[line['item_id']] = order
        lines = []
        for kind, (model, column, _) in KINDS.items():
            records = model.query.filter_by(project_id=project_id).all()
            have, old = BuildListService._have(kind, records)
            lines += [BuildListService._line(kind, record, have[record.id], old[record.id],
                                             coming[record.id], carts.get(record.id)) for record in records]
        lines.sort(key=lambda line: (line['category'].name.lower(), line['name'].lower()))
        return {
            'project': project, 'lines': lines,
            'carts': [order for order in orders if not order['placed_at']],
            'orders': [{**order, 'lines': still} for order in orders if order['placed_at']
                       for still in [[line for line in order['lines'] if line['came'] < line['quantity']]] if still],
            'prints': [run for run in PrintRun.query.join(PrintedPart).filter(
                PrintedPart.project_id == project_id, PrintRun.state == 'done', PrintRun.good.is_(None))
                .order_by(PrintRun.changed_at) if run.ask_good]}

    @staticmethod
    def _have(kind: str, records: List) -> Tuple[Dict[str, int], Dict[str, int]]:
        """By id: how many of each are in the bin, and how many of those are from before it changed."""
        column = getattr(BuildChange, KINDS[kind][1])
        now = {record.id: _made_from(kind, record) for record in records}
        have, old = defaultdict(int), defaultdict(int)
        for id, made_from, total in db.session.query(
                column, BuildChange.made_from, db.func.sum(BuildChange.change)).filter(
                column.in_(now)).group_by(column, BuildChange.made_from):
            have[id] += total
            if made_from != now[id]:
                old[id] += total
        return have, defaultdict(int, {id: max(0, min(count, have[id])) for id, count in old.items()})

    @staticmethod
    def _line(kind: str, record: Any, have: int, old: int, coming: int, cart: Optional[Dict]) -> Dict:
        done = have >= record.need
        line = {'kind': kind, 'id': record.id, 'name': record.name, 'category': record.category,
                'need': record.need, 'have': have, 'on_order': coming, 'done': done,
                'to_get': max(0, record.need - have - coming), 'from_before': old}
        if kind == BUY:
            line.update({key: getattr(record, key) for key in ('unit', 'url', 'store', 'note', 'asked_by')},
                        check_lab=not record.lab_checked and not done,
                        ordering_by=cart['by'] if cart else None)
        return line

    @staticmethod
    def _came(lines: Iterable[OrderLine]) -> Dict[int, int]:
        """How many of each order line have gone in a bin, by its id."""
        return defaultdict(int, db.session.query(
            BuildChange.order_line_id, db.func.sum(BuildChange.change)).filter(
            BuildChange.order_line_id.in_([line.id for line in lines])).group_by(
            BuildChange.order_line_id).all())

    @staticmethod
    def _orders(project_id: int) -> List[Dict]:
        """Every order with something of a project's on it, with only those lines, oldest first."""
        lines = (OrderLine.query.join(BoughtItem).filter(BoughtItem.project_id == project_id)
                 .order_by(OrderLine.order_id, OrderLine.id).all())
        came, orders = BuildListService._came(lines), {}
        for line in lines:
            order = line.order
            shown = orders.setdefault(order.id, {
                **{key: getattr(order, key) for key in ('id', 'store', 'number', 'by', 'started_at', 'placed_at')},
                'lines': []})
            shown['lines'].append({'item_id': line.item_id, 'quantity': line.quantity, 'came': came[line.id]})
        return list(orders.values())

    @staticmethod
    def history(kind: str, id: str) -> Dict:
        """What was done to a line, the latest first, and the orders it is or was on."""
        BuildListService.require(kind, id)
        orders = []
        if kind == BUY:
            orders = (StoreOrder.query.join(OrderLine).filter(
                OrderLine.item_id == id, OrderLine.quantity > 0, StoreOrder.placed_at.is_not(None)).order_by(
                StoreOrder.placed_at.desc()).all())
        return {'changes': BuildListService._changes(BuildChange.query.filter(
                    getattr(BuildChange, KINDS[kind][1]) == id).order_by(*LATEST)),
                'orders': orders}

    @staticmethod
    def recent(project_id: int) -> List[Dict]:
        """The last things done to any line of a project, the latest first, each with its line's 'name'."""
        ProjectService.require(project_id)
        names = {}
        for model, _, _ in KINDS.values():
            names.update(db.session.query(model.id, model.name).filter(model.project_id == project_id).all())
        changes = BuildListService._changes(BuildChange.query.filter(db.or_(
            *(getattr(BuildChange, column).in_(db.session.query(model.id).filter(model.project_id == project_id))
              for model, column, _ in KINDS.values()))).order_by(*LATEST).limit(RECENT))
        return [{**change, 'name': names[change['line_id']]} for change in changes]

    @staticmethod
    def _line_of(change: BuildChange) -> Tuple[str, str]:
        """The kind and id of the line a change was to."""
        return next((kind, getattr(change, column)) for kind, (_, column, _) in KINDS.items()
                    if getattr(change, column))

    @staticmethod
    def _overtaken(change: BuildChange) -> bool:
        """Whether something done later, which still stands, has to be undone first: for how many are on
        an order the next change to it, and for the bin a count."""
        kind, id = BuildListService._line_of(change)
        later = BuildChange.query.filter(getattr(BuildChange, KINDS[kind][1]) == id, BuildChange.id > change.id)
        if change.undo == UNDO_ORDER:
            later = later.filter_by(undo=UNDO_ORDER, order_line_id=change.order_line_id)
        else:
            later = later.filter_by(undo=UNDO_COUNT)
        return db.session.query(later.exists()).scalar()

    @staticmethod
    def _changes(query: Any) -> List[Dict]:
        """Changes as they are shown, the latest first, and whether each can be undone."""
        return [{'id': change.id, 'line_id': BuildListService._line_of(change)[1], 'what': change.what,
                 'by': change.by, 'at': change.at,
                 'can_undo': bool(change.undo) and not BuildListService._overtaken(change)}
                for change in query]

    @staticmethod
    def undo(change_id: int, by: Optional[str]) -> None:
        """Take back something done by mistake, and everything that went with it. It stays in the
        history, with who undid it."""
        change = db.session.get(BuildChange, change_id)
        if not change:
            raise NotFoundError('Change')
        if not change.undo:
            raise ConflictError("That can't be undone, or has been already.")
        if BuildListService._overtaken(change):
            raise ConflictError('The order was corrected after that. Undo that first.' if change.undo == UNDO_ORDER
                                else 'The bin was counted after that. Put in the right number instead.')
        kind, id = BuildListService._line_of(change)
        record, how = BuildListService.require(kind, id), change.undo
        line = db.session.get(OrderLine, change.order_line_id) if change.order_line_id else None
        if change.ordered:
            BuildListService._set_quantity(line, line.quantity - change.ordered)
        # Two people may have pressed it at once
        if not BuildChange.query.filter_by(id=change_id, undo=how).update({'undo': None}):
            db.session.rollback()
            raise ConflictError('Someone has just undone that.')
        if how == UNDO_LAB:
            # Once it has been ordered, looking for it is no use
            record.lab_checked = OrderLine.query.join(StoreOrder).filter(
                OrderLine.item_id == id, OrderLine.quantity > 0, StoreOrder.placed_at.is_not(None)).count() > 0
        if how == UNDO_PRINT:
            PrintRun.query.filter_by(id=change.print_id).update({'good': None})
        BuildListService._note(kind, record, by, f'undid: {change.what}', -change.change, made_from=change.made_from,
                               order_line_id=change.order_line_id, ordered=-change.ordered)
        db.session.commit()

    # --- What is in the bin ---

    @staticmethod
    def _note(kind: str, record: Any, by: Optional[str], what: str, change: int = 0, **more) -> None:
        """Write down what someone did. The only way how many there are ever changes."""
        db.session.add(BuildChange(**{KINDS[kind][1]: record.id, 'what': what[:300], 'change': change, 'by': by,
                                      'at': _now(), 'made_from': _made_from(kind, record), **more}))

    @staticmethod
    def put_in_bin(kind: str, id: str, count: int, by: Optional[str]) -> None:
        """Add to what is in the bin. For an item nobody has looked in the lab for, this is that
        check, and 0 means there were none."""
        record = BuildListService.require(kind, id)
        checking = kind == BUY and not record.lab_checked
        if not count and not checking:
            raise InvalidError('Say how many you put in the bin.')
        if kind == BUY:
            record.lab_checked = True
        BuildListService._note(kind, record, by, f'put {_amount(count, record)} in the bin' if count
                               else 'checked the lab: none', count, undo=UNDO_LAB if checking else UNDO_BIN)
        db.session.commit()

    @staticmethod
    def check_lab(found: List[Dict], by: Optional[str]) -> List[str]:
        """
        Say what was found in the lab: 'count' of each 'item_id', now in its bin. 0 is none.

        Returns:
            The names of those someone else had checked a moment before. They are left as they are,
            as both may have counted the same ones
        """
        already = []
        for each in found:
            item = BuildListService.require(BUY, each['item_id'])
            if item.lab_checked:
                already.append(item.name)
                continue
            item.lab_checked = True
            count = each['count']
            BuildListService._note(BUY, item, by, f'found {_amount(count, item)} in the lab, now in the bin' if count
                                   else 'checked the lab: none', count, undo=UNDO_LAB)
        db.session.commit()
        return already

    @staticmethod
    def count_bin(counts: List[Dict], by: Optional[str]) -> None:
        """Set what each line (kind, id) has to what was counted (have). All of them, or none."""
        for counted in counts:
            kind = counted['kind']
            record = BuildListService.require(kind, counted['id'])
            have = BuildListService._have(kind, [record])[0][record.id]
            if counted['have'] != have:
                BuildListService._note(kind, record, by, f'counted {_amount(counted["have"], record)}, was {have}',
                                       counted['have'] - have, undo=UNDO_COUNT)
        db.session.commit()

    @staticmethod
    def keep_older(kind: str, id: str, by: Optional[str]) -> None:
        """Take what was made before a part changed as good for it as it is now."""
        record = BuildListService.require(kind, id)
        BuildListService._carry_over(kind, record)
        BuildListService._note(kind, record, by, 'said the ones from before the last change are fine')
        db.session.commit()

    @staticmethod
    def _carry_over(kind: str, record: Any, made_from: Optional[str] = None) -> None:
        """Count what was made from an older version, or from ``made_from``, as made from this one."""
        rows = BuildChange.query.filter(getattr(BuildChange, KINDS[kind][1]) == record.id)
        if made_from is not None:
            rows = rows.filter(BuildChange.made_from == made_from)
        rows.update({'made_from': _made_from(kind, record)}, synchronize_session=False)

    @staticmethod
    def refiled(part: Part, version: int) -> None:
        """A part went from ``version`` to the one it has without changing shape: it was renamed, or
        moved. What was made is still right."""
        BuildListService._carry_over(CUT, part, str(version))

    @staticmethod
    def set_need(lines: List[Dict], by: Optional[str]) -> None:
        """Set how many of each line (kind, id) are needed (need). 0 is not needed. All, or none."""
        for line in lines:
            BuildListService._set_need(line['kind'], BuildListService.require(line['kind'], line['id']),
                                       line['need'], by)
        db.session.commit()

    @staticmethod
    def _set_need(kind: str, record: Any, need: int, by: Optional[str]) -> None:
        if need == record.need:
            return
        BuildListService._note(kind, record, by, f'changed how many are needed from {record.need} to {need}')
        model = KINDS[kind][0]
        # Not through the record: that would move a part's modified_at, and its design is the same
        db.session.query(model).filter_by(id=record.id).update(
            {'need': need, **({'modified_at': model.modified_at} if kind == CUT else {})}, synchronize_session=False)
        db.session.expire(record, ['need'])

    @staticmethod
    def good_prints(print_id: str, good: int, by: Optional[str]) -> None:
        """Say how many of a print came out well. They go in the bin."""
        run = db.session.get(PrintRun, print_id)
        if not run:
            raise NotFoundError('Print')
        if not run.ask_good:
            raise ConflictError('Someone has already said how many are good.' if run.good is not None
                                else 'That print is not one to count.')
        if good > run.copies:
            raise InvalidError(f'Only {run.copies} {"was" if run.copies == 1 else "were"} printed.')
        run.good = good
        part = run.printed_part
        BuildListService._note(
            PRINT, part, by, f'put {good} in the bin, of {run.copies} printed', good,
            made_from=part.model if run.created_at >= part.model_from else OLDER, print_id=run.id, undo=UNDO_PRINT)
        db.session.commit()

    @staticmethod
    def forget(kind: str, id: str) -> None:
        """Delete a line's history, before the line itself is. Doesn't commit."""
        BuildChange.query.filter(getattr(BuildChange, KINDS[kind][1]) == id).delete(synchronize_session=False)

    # --- What to buy ---

    @staticmethod
    def stores() -> List[Dict]:
        """Every store used so far, by 'name', and the 'sites' whose links fill it in."""
        sites = {}
        for store, url in db.session.query(BoughtItem.store, BoughtItem.url).filter(
                BoughtItem.store != '', BoughtItem.url != '').order_by(BoughtItem.created_at):
            sites[web_links.site(url)] = store      # The latest is what people call it now
        names = {store for model in (BoughtItem, StoreOrder)
                 for store, in db.session.query(model.store).filter(model.store != '').distinct()}
        return [{'name': name, 'sites': sorted(site for site, store in sites.items() if store == name)}
                for name in sorted(names, key=str.lower)]

    @staticmethod
    def _store(name: str, url: str = '') -> str:
        """A store as it is already spelled here. With no name, the one a link is to."""
        name, known = name.strip(), BuildListService.stores()
        if name:
            return next((store['name'] for store in known if _plain(store['name']) == _plain(name) != ''), name)
        site = web_links.site(url)
        return next((store['name'] for store in known if site and site in store['sites']), site)

    @staticmethod
    def _require_items(ids: Iterable[str]) -> List[BoughtItem]:
        return [BuildListService.require(BUY, id) for id in dict.fromkeys(ids)]

    @staticmethod
    def add_items(project_id: int, items: List[Dict], by: Optional[str]) -> List[BoughtItem]:
        """Add things to buy, all or none. The project starts counting, if it wasn't."""
        project = ProjectService.require(project_id)
        ProjectService.start_counting(project)
        added = []
        for data in items:
            url = web_links.check(data['url']) if data['url'].strip() else ''
            item = BoughtItem(
                project=project, category=SettingsService.get_or_create_category(data['category']),
                name=data['name'].strip(), need=data['need'], unit=data['unit'].strip(), url=url,
                store=BuildListService._store(data['store'], url), note=data['note'].strip(),
                lab_checked=not data['check_lab'], asked_by=by, created_at=_now())
            if not item.name:
                raise InvalidError('Say what to buy.')
            db.session.add(item)
            db.session.flush()
            BuildListService._note(BUY, item, by, 'added this')
            added.append(item)
        db.session.commit()
        return added

    @staticmethod
    def update_item(id: str, data: Dict, by: Optional[str]) -> BoughtItem:
        """Change the fields of an item that are in ``data``."""
        item = BuildListService.require(BUY, id)
        new = {key: data[key].strip() for key in ('name', 'url', 'store', 'note', 'unit') if key in data}
        if new.get('name') == '':
            raise InvalidError('Say what to buy.')
        if new.get('url'):
            new['url'] = web_links.check(new['url'])
        if 'store' in new or ('url' in new and not item.store):
            new['store'] = BuildListService._store(new.get('store', ''), new.get('url', item.url))
            if new['store'] and item.store == web_links.site(item.url) != new['store']:
                BuildListService._name_store(item.store, new['store'])
        words = {'url': 'product link', 'note': 'what to know before ordering'}
        for key, value in new.items():
            if value != getattr(item, key):
                setattr(item, key, value)
                BuildListService._note(BUY, item, by, f'changed the {words.get(key, key)}')
        if 'category' in data:
            item.category = SettingsService.get_or_create_category(data['category'])
        if 'need' in data:
            BuildListService._set_need(BUY, item, data['need'], by)
        db.session.commit()
        return item

    @staticmethod
    def _name_store(site: str, name: str) -> None:
        """Someone has given a store a name, where there was only its web address: everywhere, so that
        it isn't two lists."""
        BoughtItem.query.filter_by(store=site).update({'store': name}, synchronize_session='fetch')
        StoreOrder.query.filter_by(store=site).update({'store': name}, synchronize_session='fetch')

    @staticmethod
    def delete_item(id: str) -> None:
        """Delete an item added by mistake. One that was ordered, or is here, is kept: it isn't needed."""
        item = BuildListService.require(BUY, id)
        lines = OrderLine.query.filter_by(item_id=id).all()
        if any(line.order.placed_at and line.quantity for line in lines) or BuildListService._have(BUY, [item])[0][id]:
            raise ConflictError(f"'{item.name}' has been ordered or is in the bin. If it isn't needed any more, "
                                'set how many are needed to 0.')
        BuildListService._take_off(lines)
        BuildListService.forget(BUY, id)
        db.session.delete(item)
        db.session.commit()

    @staticmethod
    def search(words: List[str]) -> List[BoughtItem]:
        """Items to buy, of any season, whose name has every word."""
        query = BoughtItem.query
        for word in words:
            query = query.filter(db.func.lower(BoughtItem.name).contains(word.lower(), autoescape=True))
        return query.order_by(db.func.lower(BoughtItem.name)).all()

    # --- Ordering ---

    @staticmethod
    def _cart_line(item_id: str) -> Optional[OrderLine]:
        return OrderLine.query.join(StoreOrder).filter(
            OrderLine.item_id == item_id, StoreOrder.placed_at.is_(None)).first()

    @staticmethod
    def _require_cart(order_id: int, person: Optional[str]) -> StoreOrder:
        """An order of this person's that isn't placed yet."""
        order = BuildListService._require_order(order_id)
        if order.placed_at:
            raise ConflictError('That order has been placed.')
        if order.by != person:
            raise ConflictError(f'{order.by or "Someone else"} has this order now. Take it over first.')
        return order

    @staticmethod
    def _require_order(order_id: int) -> StoreOrder:
        order = db.session.get(StoreOrder, order_id)
        if not order:
            raise NotFoundError('Order')
        return order

    @staticmethod
    def _take_off(lines: List[OrderLine]) -> None:
        """Take lines off their orders. An order with none left goes too."""
        for line in lines:
            order = line.order
            order.lines.remove(line)
            if not order.lines:
                db.session.delete(order)
        db.session.flush()

    @staticmethod
    def leave_carts(items: List[BoughtItem]) -> None:
        """Take items off orders that aren't placed, as they move to another project. Doesn't commit."""
        BuildListService._take_off([line for item in items for line in [BuildListService._cart_line(item.id)] if line])

    @staticmethod
    def start_order(item_ids: List[str], by: Optional[str], person: Optional[str]) -> Dict:
        """
        Put items on an order of this ``person``'s: the one they have going from that store, or a new one.
        ``by`` is who did it, for the history: Claude, it may be, but the order is the person's.

        What someone else took a moment ago is left out.

        Returns:
            'order_id', and 'taken': what was left out, as 'Gear, 24 tooth (Ana)'
        """
        with _ordering:
            items = BuildListService._require_items(item_ids)
            if len({(item.project_id, item.store) for item in items}) != 1:
                raise InvalidError('An order is from one store, for one project.')
            free, taken = [], []
            for item in items:
                line = BuildListService._cart_line(item.id)
                if not line:
                    free.append(item)
                elif line.order.by != person:
                    taken.append(f'{item.name} ({line.order.by or "someone"})')
            if not free:
                raise ConflictError(f'Someone is already ordering {", ".join(taken)}.' if taken
                                    else 'These are on your order already.')
            store, project_id = items[0].store, items[0].project_id
            order = StoreOrder.query.join(OrderLine).join(BoughtItem).filter(
                StoreOrder.placed_at.is_(None), StoreOrder.by == person, StoreOrder.store == store,
                BoughtItem.project_id == project_id).first()
            if not order:
                order = StoreOrder(store=store, by=person, started_at=_now())
                db.session.add(order)
            for item in free:
                order.lines.append(OrderLine(item=item))
                BuildListService._note(BUY, item, by, 'started ordering this')
            db.session.commit()
            return {'order_id': order.id, 'taken': taken}

    @staticmethod
    def take_over(order_id: int, by: Optional[str], person: Optional[str]) -> None:
        """Make someone's order, not placed yet, this person's."""
        order = BuildListService._require_order(order_id)
        if order.placed_at:
            raise ConflictError('That order has been placed.')
        for line in order.lines:
            BuildListService._note(BUY, line.item, by, f'took over ordering this from {order.by or "someone"}')
        order.by, order.started_at = person, _now()
        db.session.commit()

    @staticmethod
    def take_off(order_id: int, item_ids: Optional[List[str]], by: Optional[str], person: Optional[str]) -> None:
        """Take items off an order that isn't placed, or with None, all of them."""
        order = BuildListService._require_cart(order_id, person)
        lines = [line for line in order.lines if item_ids is None or line.item_id in item_ids]
        for line in lines:
            BuildListService._note(BUY, line.item, by, 'is not ordering this after all')
        BuildListService._take_off(lines)
        db.session.commit()

    @staticmethod
    def place(order_id: int, store: str, number: str, bought: List[Dict], by: Optional[str],
              person: Optional[str]) -> None:
        """An order has been placed: 'quantity' of each 'item_id'. What isn't in ``bought`` goes back
        to be bought."""
        order = BuildListService._require_cart(order_id, person)
        quantities = {line['item_id']: line['quantity'] for line in bought}
        if not quantities or set(quantities) - {line.item_id for line in order.lines}:
            raise InvalidError('Say how many you ordered, of things on this order.')
        BuildListService._take_off([line for line in order.lines if line.item_id not in quantities])
        BuildListService._placed(order, store, number, quantities, by)
        db.session.commit()

    @staticmethod
    def record(store: str, number: str, bought: List[Dict], by: Optional[str], person: Optional[str]) -> StoreOrder:
        """Write down an order that a ``person`` has already placed, with nothing started here."""
        quantities = {line['item_id']: line['quantity'] for line in bought}
        items = BuildListService._require_items(quantities)
        carts = [line for item in items for line in [BuildListService._cart_line(item.id)] if line]
        others = sorted({line.order.by or 'Someone' for line in carts if line.order.by != person})
        if others:
            raise ConflictError(f'{" and ".join(others)} started ordering some of these in GPRO. Ask them first, so '
                                'nothing is bought twice.')
        BuildListService._take_off(carts)
        order = StoreOrder(by=by, started_at=_now(), lines=[OrderLine(item=item) for item in items])
        db.session.add(order)
        BuildListService._placed(order, store, number, quantities, by)
        db.session.commit()
        return order

    @staticmethod
    def _placed(order: StoreOrder, store: str, number: str, quantities: Dict[str, int], by: Optional[str]) -> None:
        order.store = BuildListService._store(store)
        if not order.store:
            raise InvalidError('Say which store it is from.')
        order.number, order.placed_at = number.strip(), _now()
        db.session.flush()      # Gives the lines their ids
        for line in order.lines:
            line.quantity = quantities[line.item_id]
            line.item.lab_checked = True    # It has been bought: looking for it now is no use
            BuildListService._note(
                BUY, line.item, by, f'ordered {_amount(line.quantity, line.item)} from {order.store}',
                order_line_id=line.id, ordered=line.quantity, undo=UNDO_ORDER)

    @staticmethod
    def _set_quantity(line: OrderLine, quantity: int) -> None:
        """Change how many an order line is for: no fewer than have come."""
        here = BuildListService._came([line])[line.id]
        if quantity < here:
            raise InvalidError(f'{_amount(here, line.item)} of {line.item.name} from this order went in the bin. '
                               'If that is wrong, undo it first.')
        line.quantity = quantity

    @staticmethod
    def correct(order_id: int, data: Dict, by: Optional[str]) -> StoreOrder:
        """Put right the store, the number, or how many were ordered ('lines': 'quantity' of each
        'item_id', 0 if it wasn't) of an order that is placed: what is in ``data``."""
        order = BuildListService._require_order(order_id)
        if not order.placed_at:
            raise InvalidError('That order is not placed yet.')
        was = f'{order.store} {order.number}'.strip()
        if 'store' in data:
            order.store = BuildListService._store(data['store'])
            if not order.store:
                raise InvalidError('Say which store it is from.')
        if 'number' in data:
            order.number = data['number'].strip()
        now = f'{order.store} {order.number}'.strip()
        if now != was:
            for line in order.lines:
                BuildListService._note(BUY, line.item, by, f'corrected the order {was}: it is {now}')
        quantities = {line['item_id']: line['quantity'] for line in data.get('lines', [])}
        for line in BuildListService._placed_lines(order_id, list(quantities)).values():
            was, quantity = line.quantity, quantities[line.item_id]
            if quantity != was:
                BuildListService._set_quantity(line, quantity)
                BuildListService._note(
                    BUY, line.item, by, f'corrected how many were ordered from {order.store}: '
                    f'{_amount(quantity, line.item)}, not {was}',
                    order_line_id=line.id, ordered=quantity - was, undo=UNDO_ORDER)
        db.session.commit()
        return order

    @staticmethod
    def receive(order_id: int, came: List[Dict], by: Optional[str]) -> None:
        """Put what came of an order ('count' of each 'item_id') in the bins. The rest stays on order."""
        lines = BuildListService._placed_lines(order_id, [each['item_id'] for each in came])
        here = BuildListService._came(lines.values())
        if not any(each['count'] for each in came):
            raise InvalidError('Say how many of at least one came.')
        for each in came:
            line = lines[each['item_id']]
            if each['count'] > line.quantity - here[line.id]:
                raise InvalidError(f'Only {_amount(line.quantity - here[line.id], line.item)} of {line.item.name} '
                                   'are still to come on this order.')
            if each['count']:
                BuildListService._note(BUY, line.item, by, f'put {_amount(each["count"], line.item)} in the bin, from '
                                       f'{line.order.store} {line.order.number}'.strip(), each['count'],
                                       order_line_id=line.id, undo=UNDO_BIN)
        db.session.commit()

    @staticmethod
    def not_coming(order_id: int, item_ids: List[str], by: Optional[str]) -> None:
        """Stop waiting for what is left of some lines: canceled, or sold out. They are to be bought again."""
        lines = BuildListService._placed_lines(order_id, item_ids)
        here = BuildListService._came(lines.values())
        for line in lines.values():
            missing = line.quantity - here[line.id]
            if missing:
                line.quantity = here[line.id]
                BuildListService._note(BUY, line.item, by, f'said {_amount(missing, line.item)} are not coming from '
                                       f'{line.order.store}', order_line_id=line.id, ordered=-missing, undo=UNDO_ORDER)
        db.session.commit()

    @staticmethod
    def _placed_lines(order_id: int, item_ids: List[str]) -> Dict[str, OrderLine]:
        """The lines of these items on a placed order, by item id."""
        order = BuildListService._require_order(order_id)
        lines = {line.item_id: line for line in order.lines if line.item_id in item_ids}
        if not order.placed_at or set(item_ids) - set(lines):
            raise InvalidError('That is not on this order.')
        return lines
