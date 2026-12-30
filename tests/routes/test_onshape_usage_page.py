"""The Onshape Usage page, and the line that says what is left."""
from tests.conftest import sign_in
from web.services.onshape_usage import OnshapeUsage


def use(calls, who='Sam', user_id='sam'):
    with OnshapeUsage.spending(who, user_id, False, 'upload'):
        OnshapeUsage.about('Side <Plate>')
        for _ in range(calls):
            OnshapeUsage.record('POST', '/api/x', 200)


def test_the_page_before_and_after_any_calls(client):
    page = client.get('/settings/onshape').get_data(as_text=True)
    assert '2,500' in page and 'No calls lately' in page and 'None yet' in page
    use(7)
    page = client.get('/settings/onshape').get_data(as_text=True)
    assert '2,493' in page and 'Upload a part: Side &lt;Plate&gt;' in page and 'Sam' in page


def test_a_mentor_corrects_the_count_and_sets_limits(client):
    client.post('/settings/onshape/used', data={'used': '2100'})
    client.post('/settings/onshape/limits', data={
        'yearly_calls': '5000', 'renews_month': '3', 'renews_day': '1', 'daily_per_person': '10', 'daily_team': '40'})
    allowance = OnshapeUsage.summary('sam')
    assert (allowance['yearly_calls'], allowance['daily_per_person'], allowance['daily_team']) == (5000, 10, 40)
    assert (allowance['renews'].month, allowance['renews'].day) == (3, 1)
    client.post('/settings/onshape/limits', data={'renews_month': '2', 'renews_day': '31'})
    assert OnshapeUsage.summary('sam')['renews'].month == 3
    assert 'value="5000"' in client.get('/settings/onshape').get_data(as_text=True)


def test_students_do_not_see_the_page(app, add_user):
    client = app.test_client()
    sign_in(client, add_user('Pat'))
    assert client.get('/settings/onshape').headers['Location'] == '/'
    client.post('/settings/onshape/used', data={'used': '2000'})
    assert OnshapeUsage.summary()['used'] == 0
    assert 'Onshape Usage' not in client.get('/settings/').get_data(as_text=True)
