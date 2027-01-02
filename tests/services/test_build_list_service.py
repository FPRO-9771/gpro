"""What a project needs, has and is waiting for, and the orders that bring it."""
from datetime import UTC, datetime, timedelta

import pytest

from web.extensions import db
from web.mcp.render import render
from web.models import BoughtItem, BuildChange, Category, PrintedPart, PrintRun, StoreOrder
from web.ops import SOURCE_MCP, SOURCE_WEB, OpConflict, OpContext, OpDenied, OpInvalid, OpNotFound, run_op
from web.services.part_service import PartService
from web.services.print_service import PrintService
from web.services.project_service import ProjectService

SAM, ANA = (OpContext(source=SOURCE_WEB, actor=name, person=name) for name in ('Sam', 'Ana'))
CLAUDE = OpContext(source=SOURCE_MCP, actor='Claude for Sam', person='Sam')
GEAR = 'https://www.andymark.com/products/gear'


@pytest.fixture
def buy(app, project):
    """Add something to buy: buy('Gear', need=4). Nobody has to check the lab unless it says."""
    def add(name='Gear', who=SAM, category='Shooter', check_lab=False, **fields):
        item, = run_op('add_bought_items', {'project_id': project.id, 'items': [
            {'name': name, 'category': category, 'check_lab': check_lab, **fields}]}, who).items
        return item.id
    return add


@pytest.fixture
def printed(app, project, category):
    """A printed part in the project."""
    part = PrintedPart(name='Hub', project_id=project.id, category_id=category.id, document_id='d', workspace_id='w',
                       element_id='e', onshape_part_id='p', model='first', size_mm=[1, 1, 1],
                       model_from=datetime.now(UTC) - timedelta(days=1))
    db.session.add(part)
    db.session.commit()
    return part


@pytest.fixture
def look(project):
    """One line of the build list, found by its id."""
    return lambda id: next(line for line in run_op('get_build_list', {'project_id': project.id}, SAM).lines
                           if line.id == id)


@pytest.fixture
def whole(project):
    return lambda: run_op('get_build_list', {'project_id': project.id}, SAM)


def numbers(line):
    return line.need, line.have, line.on_order, line.to_get


def into_bin(kind, id, count, who=SAM):
    run_op('put_in_bin', {'kind': kind, 'id': id, 'count': count}, who)


def start(*ids, who=SAM):
    return run_op('start_order', {'item_ids': ids}, who).order_id


def place(order, lines, who=SAM, store='AndyMark', number='77'):
    run_op('place_order', {'order_id': order, 'store': store, 'number': number, 'lines': [
        {'item_id': id, 'quantity': quantity} for id, quantity in lines.items()]}, who)


def came(order, lines, who=SAM):
    run_op('receive_order', {'order_id': order, 'lines': [
        {'item_id': id, 'count': count} for id, count in lines.items()]}, who)


class TestShooter:
    """The worked example the design came from."""

    def test_from_the_shelf_to_the_bin(self, buy, look, whole):
        gear = buy('Gear, 24 tooth', need=4, check_lab=True)
        assert look(gear).check_lab
        into_bin('buy', gear, 1)                        # One was on the shelf
        assert numbers(look(gear)) == (4, 1, 0, 3) and not look(gear).check_lab

        order = start(gear)
        assert look(gear).ordering_by == 'Sam'
        assert numbers(look(gear)) == (4, 1, 0, 3)      # A cart isn't on order
        place(order, {gear: 3})
        assert numbers(look(gear)) == (4, 1, 3, 0) and look(gear).ordering_by is None

        came(order, {gear: 2})                          # It comes in two boxes
        assert numbers(look(gear)) == (4, 3, 1, 0) and not look(gear).done
        came(order, {gear: 1})
        assert numbers(look(gear)) == (4, 4, 0, 0) and look(gear).done
        assert whole().orders == []

    def test_what_is_made_counts_the_same_way(self, sample_part, look):
        assert numbers(look(sample_part.id)) == (1, 0, 0, 1)
        run_op('set_need', {'lines': [{'kind': 'cut', 'id': sample_part.id, 'need': 2}]}, SAM)
        into_bin('cut', sample_part.id, 3)
        assert numbers(look(sample_part.id)) == (2, 3, 0, 0)        # Never under 0

    def test_not_needed_any_more_keeps_its_order(self, buy, look, whole):
        belt = buy('Belt')
        place(start(belt), {belt: 1})
        run_op('update_bought_item', {'item_id': belt, 'need': 0}, SAM)
        assert numbers(look(belt)) == (0, 0, 1, 0) and len(whole().orders) == 1


class TestBin:

    def test_looking_and_finding_none_is_an_answer_once(self, buy, look):
        gear = buy(check_lab=True)
        into_bin('buy', gear, 0)
        assert not look(gear).check_lab and look(gear).to_get == 1
        with pytest.raises(OpInvalid, match='how many'):
            into_bin('buy', gear, 0)

    def test_counting_sets_it_and_says_what_it_was(self, buy, sample_part, look):
        gear = buy(need=4)
        into_bin('buy', gear, 3)
        run_op('count_bin', {'lines': [{'kind': 'buy', 'id': gear, 'have': 1},
                                       {'kind': 'cut', 'id': sample_part.id, 'have': 0}]}, ANA)
        assert look(gear).have == 1
        history = run_op('get_build_line_history', {'kind': 'buy', 'id': gear}, SAM).changes
        assert (history[0].what, history[0].by) == ('counted 1, was 3', 'Ana')
        # Counting what was right already is nothing to write down
        assert not run_op('get_build_line_history', {'kind': 'cut', 'id': sample_part.id}, SAM).changes

    def test_counting_is_all_or_nothing(self, buy, look):
        gear = buy()
        with pytest.raises(OpNotFound):
            run_op('count_bin', {'lines': [{'kind': 'buy', 'id': gear, 'have': 5},
                                           {'kind': 'cut', 'id': 'gone', 'have': 1}]}, SAM)
        db.session.rollback()
        assert look(gear).have == 0


class TestChangedParts:

    def test_need_is_not_part_of_the_design(self, sample_part):
        before = (sample_part.version, sample_part.modified_at)
        run_op('set_need', {'lines': [{'kind': 'cut', 'id': sample_part.id, 'need': 5}]}, SAM)
        db.session.expire_all()
        assert (sample_part.need, sample_part.version, sample_part.modified_at) == (5, *before)

    def test_what_was_made_before_a_change_is_said(self, sample_part, look):
        into_bin('cut', sample_part.id, 2)
        run_op('update_part', {'part_id': sample_part.id, 'material_id': None}, SAM)
        into_bin('cut', sample_part.id, 1)
        assert (look(sample_part.id).have, look(sample_part.id).from_before) == (3, 2)
        run_op('keep_older_parts', {'kind': 'cut', 'id': sample_part.id}, SAM)
        assert (look(sample_part.id).have, look(sample_part.id).from_before) == (3, 0)

    def test_a_new_name_or_place_changes_nothing_that_was_made(self, sample_part, look, project):
        into_bin('cut', sample_part.id, 2)
        run_op('update_part', {'part_id': sample_part.id, 'name': 'Side Plate'}, SAM)
        run_op('move_parts', {'part_ids': [sample_part.id], 'category': 'Arm'}, SAM)
        assert (look(sample_part.id).have, look(sample_part.id).from_before) == (2, 0)

    def test_taken_out_they_are_no_longer_old(self, sample_part, look):
        into_bin('cut', sample_part.id, 2)
        run_op('update_part', {'part_id': sample_part.id, 'material_id': None}, SAM)
        run_op('count_bin', {'lines': [{'kind': 'cut', 'id': sample_part.id, 'have': 0}]}, SAM)
        assert look(sample_part.id).from_before == 0

    def test_deleting_and_restoring_a_part_keeps_its_bin(self, sample_part, look):
        id = sample_part.id
        run_op('set_need', {'lines': [{'kind': 'cut', 'id': id, 'need': 4}]}, SAM)
        into_bin('cut', id, 2)
        PartService.delete(id)
        assert BuildChange.query.count() == 0
        PartService.restore(id)
        assert numbers(look(id)) == (4, 2, 0, 2) and look(id).from_before == 0

    def test_a_copy_needs_as_many_and_has_none(self, sample_part, look):
        run_op('set_need', {'lines': [{'kind': 'cut', 'id': sample_part.id, 'need': 4}]}, SAM)
        into_bin('cut', sample_part.id, 2)
        assert numbers(look(PartService.duplicate(sample_part.id).id)) == (4, 0, 0, 4)

    def test_deleting_a_print_takes_its_history(self, printed):
        into_bin('print', printed.id, 1)
        PrintService.delete(printed.id)
        assert BuildChange.query.count() == 0


class TestStores:

    def test_the_link_says_which_until_someone_names_it(self, buy, look):
        first, second = buy('Gear', url=GEAR), buy('Belt', url='https://andymark.com/belt')
        assert look(first).store == 'andymark.com'
        run_op('update_bought_item', {'item_id': first, 'store': 'AndyMark'}, SAM)
        assert look(second).store == 'AndyMark'         # Named once, for all of them
        assert look(buy('Hub', url=GEAR)).store == 'AndyMark'
        assert look(buy('Bolt', url=GEAR, store='andy mark')).store == 'AndyMark'
        stores = run_op('list_stores', {}, SAM).stores
        assert [(store.name, store.sites) for store in stores] == [('AndyMark', ['andymark.com'])]

    def test_bought_somewhere_other_than_the_link(self, buy, look):
        buy('Gear', url=GEAR, store='AndyMark')
        bolt = buy('Bolt', url=GEAR, store='Hardware store')
        assert look(bolt).store == 'Hardware store'
        run_op('update_bought_item', {'item_id': bolt, 'note': 'Any kind'}, SAM)
        assert look(bolt).store == 'Hardware store'
        assert look(buy('Nut')).store == ''

    @pytest.mark.parametrize('url', ['javascript:alert(1)', 'andymark.com/gear', 'file:///etc/passwd', 'https://'])
    def test_only_web_pages_are_links(self, buy, url, project):
        with pytest.raises(OpInvalid, match='https://'):
            buy(url=url)
        db.session.rollback()
        with pytest.raises(OpInvalid, match='https://'):
            run_op('update_project', {'project_id': project.id, 'links': [{'url': url}]}, SAM)


class TestCarts:

    def test_an_order_holds_its_items_not_the_store(self, buy, whole):
        gear = buy('Gear', store='AndyMark')
        mine = start(gear)
        belt = buy('Belt', store='AndyMark')        # Added later: free for anyone
        hers = start(belt, who=ANA)
        assert {(cart.id, cart.by, cart.lines[0].item_id) for cart in whole().carts} == {
            (mine, 'Sam', gear), (hers, 'Ana', belt)}

    def test_adding_to_the_one_you_have_going(self, buy, whole):
        mine = start(buy('Gear', store='AndyMark'))
        assert start(buy('Belt', store='AndyMark')) == mine
        assert start(buy('Hex shaft', store='WCP')) != mine
        assert [len(cart.lines) for cart in whole().carts] == [2, 1]

    def test_what_someone_else_just_took_is_left_out(self, buy):
        gear, belt = buy('Gear', store='AndyMark'), buy('Belt', store='AndyMark')
        start(gear, who=ANA)
        assert run_op('start_order', {'item_ids': [gear, belt]}, SAM).taken == ['Gear (Ana)']
        with pytest.raises(OpConflict, match=r'already ordering Gear \(Ana\)'):
            start(gear)

    def test_one_store_at_a_time(self, buy):
        with pytest.raises(OpInvalid, match='one store'):
            start(buy('Gear', store='AndyMark'), buy('Shaft', store='WCP'))

    def test_taking_things_off_puts_them_back(self, buy, look, whole):
        gear, belt = buy('Gear', store='AndyMark'), buy('Belt', store='AndyMark')
        order = start(gear, belt)
        run_op('take_off_order', {'order_id': order, 'item_ids': [gear]}, SAM)
        assert look(gear).ordering_by is None and look(belt).ordering_by == 'Sam'
        run_op('take_off_order', {'order_id': order}, SAM)
        assert whole().carts == [] and StoreOrder.query.count() == 0

    def test_someone_can_take_it_over_and_then_only_they_can_place_it(self, buy, look):
        gear = buy()
        order = start(gear, who=ANA)
        with pytest.raises(OpConflict, match='Ana has this order'):
            place(order, {gear: 1})
        run_op('take_over_order', {'order_id': order}, SAM)
        with pytest.raises(OpConflict, match='Sam has this order'):
            place(order, {gear: 1}, who=ANA)
        place(order, {gear: 1})
        with pytest.raises(OpConflict, match='has been placed'):
            run_op('take_over_order', {'order_id': order}, ANA)

    def test_what_was_not_ordered_goes_back(self, buy, look):
        gear, belt = buy('Gear', need=4, store='AndyMark'), buy('Belt', store='AndyMark')
        order = start(gear, belt)
        place(order, {gear: 3}, store='WCP')        # Found cheaper, and only three
        assert numbers(look(gear)) == (4, 0, 3, 1)
        assert numbers(look(belt)) == (1, 0, 0, 1) and look(belt).ordering_by is None

    def test_a_cart_stays_with_its_project(self, buy, look, whole, project):
        gear, shop = buy(), ProjectService.create('Shop')
        start(gear)
        run_op('move_parts', {'bought_item_ids': [gear], 'category': 'Arm'}, SAM)
        assert look(gear).ordering_by == 'Sam'
        run_op('move_parts', {'bought_item_ids': [gear], 'project_id': shop.id}, SAM)
        there = run_op('get_build_list', {'project_id': shop.id}, SAM)
        assert whole().lines == [] and there.carts == [] and there.lines[0].id == gear
        assert StoreOrder.query.count() == 0


class TestOrders:

    def test_no_more_comes_than_was_ordered(self, buy, look):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 4})
        came(order, {gear: 3})
        with pytest.raises(OpInvalid, match='Only 1 of Gear'):
            came(order, {gear: 2})
        with pytest.raises(OpInvalid, match='at least one'):
            came(order, {gear: 0})
        assert look(gear).have == 3

    def test_what_is_not_coming_is_bought_again(self, buy, look, whole):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 4})
        came(order, {gear: 1})
        run_op('stop_waiting_for_items', {'order_id': order, 'item_ids': [gear]}, SAM)
        assert numbers(look(gear)) == (4, 1, 0, 3) and whole().orders == []

    def test_only_what_is_on_the_order(self, buy):
        gear, belt = buy('Gear', store='AndyMark'), buy('Belt', store='AndyMark')
        order = start(gear)
        with pytest.raises(OpInvalid, match='on this order'):
            place(order, {belt: 1})
        place(order, {gear: 1})
        with pytest.raises(OpInvalid, match='not on this order'):
            came(order, {belt: 1})

    def test_the_orders_of_a_line_are_in_its_history(self, buy):
        gear = buy()
        place(start(gear), {gear: 1})
        history = run_op('get_build_line_history', {'kind': 'buy', 'id': gear}, SAM)
        assert [(order.store, order.number, order.by) for order in history.orders] == [('AndyMark', '77', 'Sam')]
        assert [change.what for change in history.changes] == [
            'ordered 1 from AndyMark', 'started ordering this', 'added this']

    def test_a_number_that_comes_later_is_put_right(self, buy, look, whole):
        gear = buy(need=4)
        order = start(gear)
        with pytest.raises(OpInvalid, match='not placed yet'):
            run_op('correct_order', {'order_id': order, 'number': '1'}, CLAUDE)
        place(order, {gear: 4}, number='to come')
        fixed = run_op('correct_order', {'order_id': order, 'number': 'AM-9'}, CLAUDE)
        assert (fixed.store, fixed.number) == ('AndyMark', 'AM-9')
        assert numbers(look(gear)) == (4, 0, 4, 0) and len(whole().orders) == 1     # Not a second order
        history = run_op('get_build_line_history', {'kind': 'buy', 'id': gear}, SAM).changes
        assert (history[0].what, history[0].by) == (
            'corrected the order AndyMark to come: it is AndyMark AM-9', 'Claude for Sam')

    def test_only_a_mistake_can_be_deleted(self, buy):
        gear, belt = buy('Gear'), buy('Belt')
        start(belt)
        run_op('delete_bought_item', {'item_id': belt}, SAM)
        assert StoreOrder.query.count() == 0
        place(start(gear), {gear: 1})
        with pytest.raises(OpConflict, match='set how many are needed to 0'):
            run_op('delete_bought_item', {'item_id': gear}, SAM)
        assert [item.name for item in BoughtItem.query] == ['Gear']


def done_to(id, kind='buy'):
    return run_op('get_build_line_history', {'kind': kind, 'id': id}, SAM).changes


def undo(id, which=0, kind='buy', who=SAM):
    """Undo one of the things done to a line: the last, unless it says."""
    run_op('undo_build_change', {'change_id': done_to(id, kind)[which].id}, who)


class TestMistakes:

    @pytest.mark.parametrize('found', [0, 1])
    def test_a_wrong_lab_check_is_to_be_checked_again(self, buy, look, found):
        gear = buy(need=6, check_lab=True)
        run_op('record_lab_check', {'items': [{'item_id': gear, 'count': found}]}, SAM)
        undo(gear, who=ANA)
        assert look(gear).check_lab and look(gear).have == 0
        last = done_to(gear)[0]
        assert last.what.startswith('undid: ') and last.by == 'Ana' and not last.can_undo
        with pytest.raises(OpConflict, match='has been already'):
            undo(gear, 1)
        run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 6}]}, SAM)
        assert look(gear).done

    def test_said_to_be_here_when_it_was_on_order(self, buy, look):
        strap = buy(check_lab=True)
        run_op('record_lab_check', {'items': [{'item_id': strap, 'count': 1}]}, SAM)
        run_op('record_order', {'store': 'AndyMark', 'lines': [{'item_id': strap, 'quantity': 1}]}, CLAUDE)
        undo(strap, 1)
        assert numbers(look(strap)) == (1, 0, 1, 0) and not look(strap).check_lab

    def test_a_box_counted_wrong_is_still_to_come(self, buy, look):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 4})
        came(order, {gear: 4})
        undo(gear)
        assert numbers(look(gear)) == (4, 0, 4, 0)
        came(order, {gear: 1})
        assert numbers(look(gear)) == (4, 1, 3, 0)

    def test_it_is_coming_after_all(self, buy, look):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 4})
        run_op('stop_waiting_for_items', {'order_id': order, 'item_ids': [gear]}, SAM)
        undo(gear)
        assert numbers(look(gear)) == (4, 0, 4, 0)

    def test_an_order_that_was_never_placed(self, buy, look):
        gear = buy(need=4)
        place(start(gear), {gear: 4})
        undo(gear)
        assert numbers(look(gear)) == (4, 0, 0, 4)
        assert run_op('get_build_line_history', {'kind': 'buy', 'id': gear}, SAM).orders == []
        run_op('delete_bought_item', {'item_id': gear}, SAM)
        assert StoreOrder.query.count() == 0

    def test_what_came_has_to_go_back_before_its_order(self, buy, look):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 4})
        came(order, {gear: 1})
        with pytest.raises(OpInvalid, match='went in the bin'):
            undo(gear, 1)
        db.session.rollback()
        assert numbers(look(gear)) == (4, 1, 3, 0)

    def test_what_was_done_before_a_count_waits_for_it(self, buy, look):
        gear = buy(need=6, check_lab=True)
        run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 1}]}, SAM)
        run_op('count_bin', {'lines': [{'kind': 'buy', 'id': gear, 'have': 6}]}, SAM)
        assert [change.can_undo for change in done_to(gear)] == [True, False, False]
        with pytest.raises(OpConflict, match='counted after that'):
            undo(gear, 1)
        undo(gear)
        assert look(gear).have == 1 and done_to(gear)[2].can_undo

    def test_amounts_on_an_order(self, buy, look):
        gear, belt = buy('Gear', need=4, store='AndyMark'), buy('Belt', store='AndyMark')
        order = start(gear, belt)
        place(order, {gear: 1, belt: 1})
        run_op('correct_order', {'order_id': order, 'lines': [
            {'item_id': gear, 'quantity': 3}, {'item_id': belt, 'quantity': 0}]}, CLAUDE)
        assert numbers(look(gear)) == (4, 0, 3, 1) and numbers(look(belt)) == (1, 0, 0, 1)
        assert done_to(gear)[0].what == 'corrected how many were ordered from AndyMark: 3, not 1'
        came(order, {gear: 2})
        with pytest.raises(OpInvalid, match='2 of Gear from this order'):
            run_op('correct_order', {'order_id': order, 'lines': [{'item_id': gear, 'quantity': 1}]}, SAM)

    def test_changes_to_an_order_are_undone_latest_first(self, buy, look):
        gear = buy(need=4)
        order = start(gear)
        place(order, {gear: 3})
        run_op('correct_order', {'order_id': order, 'lines': [{'item_id': gear, 'quantity': 4}]}, SAM)
        assert [change.can_undo for change in done_to(gear)][:2] == [True, False]
        with pytest.raises(OpConflict, match='corrected after that'):
            undo(gear, 1)
        undo(gear)
        assert look(gear).on_order == 3
        undo(gear, 2)
        assert numbers(look(gear)) == (4, 0, 0, 4)

    def test_recent_changes_are_this_projects_with_names(self, buy, sample_part, project):
        other = ProjectService.create('Shop')
        run_op('add_bought_items', {'project_id': other.id, 'items': [{'name': 'Bolt', 'category': 'Arm'}]}, SAM)
        gear = buy()
        into_bin('cut', sample_part.id, 2)
        changes = run_op('list_build_changes', {'project_id': project.id}, SAM).changes
        assert [(change.name, change.what, change.line_id) for change in changes] == [
            (sample_part.name, 'put 2 in the bin', sample_part.id), ('Gear', 'added this', gear)]
        run_op('undo_build_change', {'change_id': changes[0].id}, SAM)
        assert not any(change.can_undo for change in done_to(sample_part.id, 'cut'))


class TestClaude:

    def test_writes_the_list_and_an_order_a_person_placed(self, buy, look):
        gear = buy(need=3, who=CLAUDE, check_lab=True)
        order = run_op('record_order', {'store': 'DigiKey', 'number': '9', 'lines': [
            {'item_id': gear, 'quantity': 3}]}, CLAUDE)
        assert (order.store, order.by) == ('DigiKey', 'Claude for Sam')
        assert numbers(look(gear)) == (3, 0, 3, 0) and not look(gear).check_lab

    def test_an_order_finishes_its_own_persons_cart_and_nobody_elses(self, buy, whole):
        gear, belt = buy('Gear'), buy('Belt')
        start(gear)
        start(belt, who=ANA)
        with pytest.raises(OpConflict, match='Ana started ordering'):
            run_op('record_order', {'store': 'WCP', 'lines': [{'item_id': belt, 'quantity': 1}]}, CLAUDE)
        run_op('record_order', {'store': 'WCP', 'lines': [{'item_id': gear, 'quantity': 1}]}, CLAUDE)
        assert [cart.by for cart in whole().carts] == ['Ana']

    def test_puts_right_what_it_is_told(self, buy, look):
        angle, strap = buy('Angle', need=6, check_lab=True), buy('Strap', check_lab=True)
        run_op('record_lab_check', {'items': [{'item_id': angle, 'count': 1}, {'item_id': strap, 'count': 1}]}, SAM)
        run_op('count_bin', {'lines': [{'kind': 'buy', 'id': angle, 'have': 6}]}, CLAUDE)
        undo(strap, who=CLAUDE)
        assert look(angle).done and look(strap).check_lab
        assert done_to(angle)[0].by == done_to(strap)[0].by == 'Claude for Sam'

    def test_an_order_it_starts_is_the_persons(self, buy, whole):
        gear, belt = buy('Gear', store='AndyMark'), buy('Belt', store='AndyMark')
        order = start(gear, who=CLAUDE)
        assert start(belt) == order and [cart.by for cart in whole().carts] == ['Sam']
        assert done_to(gear)[0].by == 'Claude for Sam'
        with pytest.raises(OpConflict, match='Sam has this order'):
            place(order, {gear: 1}, who=ANA)
        run_op('take_off_order', {'order_id': order, 'item_ids': [belt]}, CLAUDE)
        place(order, {gear: 1})             # Started by Claude, placed on the page
        assert whole().carts == []

    def test_takes_an_order_over_for_the_person(self, buy, whole):
        order = start(buy(), who=ANA)
        run_op('take_over_order', {'order_id': order}, CLAUDE)
        assert [cart.by for cart in whole().carts] == ['Sam']


class TestPrints:

    @pytest.fixture
    def run(self, project, printed):
        """A print of four that has just finished, in a project that counts."""
        def made(**fields):
            run = PrintRun(printed_part_id=printed.id, part_name='Hub', printer_name='A1', sent_by='Sam', file='f',
                           spool=0, copies=4, seconds=1, grams=1, **{'state': 'done', **fields})
            db.session.add(run)
            db.session.commit()
            return run
        run_op('update_project', {'project_id': project.id, 'counting': True}, SAM)
        return made

    def test_the_good_ones_go_in_the_bin_once(self, run, printed, look, whole):
        done = run()
        asked, = whole().prints
        assert (asked.id, asked.copies, asked.sent_by) == (done.id, 4, 'Sam')
        with pytest.raises(OpInvalid, match='Only 4 were printed'):
            run_op('count_good_prints', {'print_id': done.id, 'good': 5}, SAM)
        run_op('count_good_prints', {'print_id': done.id, 'good': 3}, ANA)
        assert look(printed.id).have == 3 and whole().prints == []
        with pytest.raises(OpConflict, match='already said'):
            run_op('count_good_prints', {'print_id': done.id, 'good': 3}, SAM)

    def test_a_wrong_answer_is_asked_again(self, run, printed, look, whole):
        done = run()
        run_op('count_good_prints', {'print_id': done.id, 'good': 4}, SAM)
        undo(printed.id, kind='print')
        assert look(printed.id).have == 0 and [each.id for each in whole().prints] == [done.id]
        run_op('count_good_prints', {'print_id': done.id, 'good': 3}, SAM)
        assert look(printed.id).have == 3

    def test_none_good_is_an_answer(self, run, printed, look, whole):
        run_op('count_good_prints', {'print_id': run().id, 'good': 0}, SAM)
        assert look(printed.id).have == 0 and whole().prints == []

    def test_not_asked_about_old_or_unfinished_prints(self, run, whole):
        run(changed_at=datetime.now(UTC) - timedelta(days=3))
        run(state='failed')
        run(state='printing')
        assert whole().prints == []

    def test_not_asked_where_nothing_is_counted(self, run, project):
        done = run()
        run_op('update_project', {'project_id': project.id, 'counting': False}, SAM)
        assert not done.ask_good

    def test_a_print_of_the_model_before_is_from_before(self, run, printed, look):
        done = run()
        printed.model, printed.model_from = 'second', datetime.now(UTC) + timedelta(seconds=5)
        db.session.commit()
        run_op('count_good_prints', {'print_id': done.id, 'good': 4}, SAM)
        assert (look(printed.id).have, look(printed.id).from_before) == (4, 4)


class TestProjectPage:

    def test_description_and_links(self, app, project):
        run_op('update_project', {'project_id': project.id, 'description': ' A robot. ', 'links': [
            {'name': 'Build guide', 'url': ' https://docs.google.com/x ', 'note': 'Start here'},
            {'url': 'https://www.andymark.com/gear'}]}, CLAUDE)
        page = run_op('get_project', {'project_id': project.id}, SAM)
        assert page.description == 'A robot.' and page.counting_since is None
        assert [(link.name, link.url) for link in page.links] == [
            ('Build guide', 'https://docs.google.com/x'), ('andymark.com', 'https://www.andymark.com/gear')]
        run_op('update_project', {'project_id': project.id, 'name': 'SVP'}, SAM)
        assert len(run_op('get_project', {'project_id': project.id}, SAM).links) == 2       # Not sent, not changed
        run_op('update_project', {'project_id': project.id, 'links': []}, SAM)
        assert run_op('get_project', {'project_id': project.id}, SAM).links == []

    def test_adding_something_to_buy_starts_counting(self, buy, project):
        buy()
        assert run_op('get_project', {'project_id': project.id}, SAM).counting_since

    def test_a_list_of_things_to_buy_is_not_an_empty_project(self, buy, project):
        buy()
        with pytest.raises(OpConflict, match='still has parts'):
            run_op('delete_project', {'project_id': project.id}, SAM)

    def test_a_project_with_links_can_be_deleted(self, app, project):
        run_op('update_project', {'project_id': project.id, 'links': [{'url': GEAR}]}, SAM)
        run_op('delete_project', {'project_id': project.id}, SAM)

    def test_adding_is_all_or_nothing(self, app, project):
        with pytest.raises(OpInvalid):
            run_op('add_bought_items', {'project_id': project.id, 'items': [
                {'name': 'Gear', 'category': 'Shooter'}, {'name': 'Belt', 'category': 'Shooter', 'url': 'nope'}]}, SAM)
        db.session.rollback()
        assert BoughtItem.query.count() == 0 and not Category.query.filter_by(name='Shooter').first()

    def test_search(self, buy):
        buy('Gear, 24 tooth')
        buy('50% gear')
        found = run_op('search_bought_items', {'query': '24 GEAR'}, SAM).items
        assert [(item.name, item.project.name) for item in found] == [('Gear, 24 tooth', 'Robot')]
        assert len(run_op('search_bought_items', {'query': '%'}, SAM).items) == 1


def test_claude_is_shown_the_list_as_tables(buy, whole, sample_part):
    gear = buy('Gear', need=4, url=GEAR, store='AndyMark', note='1/2 in hex bore')
    place(start(gear), {gear: 3})
    shown = render('get_build_list', whole(), {})
    assert f'cut|{sample_part.id}|Test Part|Drivetrain|1|0|0|1' in shown
    assert f'buy|{gear}|Gear|Shooter|4|0|3|1|AndyMark|{GEAR}|1/2 in hex bore|Sam' in shown
    assert '|AndyMark|77|Sam|' in shown and shown.endswith('3 Gear')


def test_claude_is_shown_what_it_needs_to_act(buy, whole, printed):
    first, other = buy('M3 nut', store='McMaster'), buy('M3 nut', store='McMaster', category='Arm')
    cart = start(first)
    db.session.add(PrintRun(printed_part_id=printed.id, part_name='Hub', printer_name='A1', sent_by='Sam', file='f',
                            spool=0, copies=4, seconds=1, grams=1, state='done'))
    db.session.commit()
    place(start(other, who=ANA), {other: 2}, who=ANA)
    shown = render('get_build_list', whole(), {})
    assert f'{cart}|McMaster|Sam|' in shown and '|M3 nut (Shooter)' in shown and '|2 M3 nut (Arm)' in shown
    assert 'how many are good' in shown and '|Hub|4|Sam' in shown
    change = done_to(other)[0]
    history = render('get_build_line_history',
                     run_op('get_build_line_history', {'kind': 'buy', 'id': other}, CLAUDE), {})
    assert f'{change.id}|' in history and 'Ana|ordered 2 from AndyMark' in history and '|AndyMark|77|Ana|' in history
    recent = render('list_build_changes', run_op('list_build_changes', {'project_id': whole().project.id}, CLAUDE), {})
    assert f'M3 nut|{change.id}|' in recent


class TestCheckingTheLab:

    def test_many_at_once_and_none_is_an_answer(self, buy, look):
        gear, belt = buy('Gear', need=4, check_lab=True), buy('Belt', check_lab=True)
        done = run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 3}, {'item_id': belt, 'count': 0}]}, SAM)
        assert done.already == []
        assert numbers(look(gear)) == (4, 3, 0, 1) and numbers(look(belt)) == (1, 0, 0, 1)
        assert not look(gear).check_lab and not look(belt).check_lab
        history = run_op('get_build_line_history', {'kind': 'buy', 'id': gear}, SAM).changes
        assert history[0].what == 'found 3 in the lab, now in the bin'

    def test_two_people_at_the_shelf_do_not_count_the_same_ones_twice(self, buy, look):
        gear, belt = buy('Gear', need=4, check_lab=True), buy('Belt', check_lab=True)
        run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 3}]}, ANA)
        done = run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 3}, {'item_id': belt, 'count': 1}]}, SAM)
        assert done.already == ['Gear'] and look(gear).have == 3 and look(belt).have == 1

    def test_all_or_none(self, buy, look):
        gear = buy(check_lab=True)
        with pytest.raises(OpNotFound):
            run_op('record_lab_check', {'items': [{'item_id': gear, 'count': 1}, {'item_id': 'gone', 'count': 1}]}, SAM)
        db.session.rollback()
        assert look(gear).check_lab and look(gear).have == 0
