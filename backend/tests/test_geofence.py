"""Live farm geofencing API tests.

These tests use mongomock and synthetic coordinates only.
No real user location or production MongoDB database is accessed.

Run:
    python -m pytest -q tests/test_geofence.py
"""

import bcrypt
import mongomock
import pytest

import app.db as dbmod
from app import create_app
from app.utils import utcnow


@pytest.fixture()
def client(monkeypatch):
    mongo = mongomock.MongoClient()
    database = mongo['farmguard_geofence_test']

    def fake_init_db(app):
        dbmod._client = mongo
        dbmod._db = database

        database.users.create_index('email', unique=True)
        database.animals.create_index(
            [('user_id', 1), ('tag_number', 1)],
            unique=True,
        )
        database.cases.create_index(
            'prediction_id',
            unique=True,
            sparse=True,
        )
        database.verified_labels.create_index(
            'prediction_id',
            unique=True,
        )
        database.disease_events.create_index(
            'case_id',
            unique=True,
        )

    monkeypatch.setattr(dbmod, 'init_db', fake_init_db)

    app = create_app()
    app.config.update(TESTING=True)

    database.users.insert_one({
        'name': 'Admin',
        'email': 'admin@test.local',
        'password_hash': bcrypt.hashpw(
            b'AdminPassword123!',
            bcrypt.gensalt(),
        ),
        'role': 'admin',
        'status': 'active',
        'created_at': utcnow(),
        'updated_at': utcnow(),
    })

    with app.test_client() as c:
        yield c, database


def auth(token):
    return {
        'Authorization': f'Bearer {token}'
    }


def login(c, email, password):
    response = c.post(
        '/api/auth/login',
        json={
            'email': email,
            'password': password,
        },
    )

    assert response.status_code == 200, response.get_json()
    return response.get_json()['access_token']


def register_farmer(
    c,
    name='Geofence Farmer',
    email='geofence@test.local',
):
    response = c.post(
        '/api/auth/register',
        json={
            'name': name,
            'email': email,
            'password': 'FarmerPassword123!',
            'role': 'farmer',
        },
    )

    assert response.status_code == 201, response.get_json()
    return response.get_json()['access_token']


def save_browser_location(
    c,
    token,
    latitude=31.500000,
    longitude=74.300000,
    accuracy=10,
):
    return c.put(
        '/api/location',
        headers=auth(token),
        json={
            'latitude': latitude,
            'longitude': longitude,
            'accuracy_m': accuracy,
            'source': 'browser_geolocation',
            'label': 'Geofence Test Farm',
            'consent': True,
        },
    )


def configure_geofence(
    c,
    token,
    radius_m=100,
    hysteresis_m=10,
    max_accuracy_m=30,
    required_confirmations=3,
):
    return c.put(
        '/api/geofence',
        headers=auth(token),
        json={
            'enabled': True,
            'radius_m': radius_m,
            'hysteresis_m': hysteresis_m,
            'max_accuracy_m': max_accuracy_m,
            'required_confirmations': required_confirmations,
        },
    )


def post_position(
    c,
    token,
    latitude,
    longitude,
    accuracy=10,
    consent=True,
):
    return c.post(
        '/api/geofence/position',
        headers=auth(token),
        json={
            'latitude': latitude,
            'longitude': longitude,
            'accuracy_m': accuracy,
            'consent': consent,
        },
    )


def initialise_inside(c, token):
    results = []

    for _ in range(3):
        response = post_position(
            c,
            token,
            latitude=31.500000,
            longitude=74.300000,
            accuracy=10,
        )

        assert response.status_code == 200, response.get_json()
        results.append(response.get_json())

    assert results[0]['state'] == 'unknown'
    assert results[0]['pending_state'] == 'inside'
    assert results[0]['pending_count'] == 1

    assert results[1]['state'] == 'unknown'
    assert results[1]['pending_state'] == 'inside'
    assert results[1]['pending_count'] == 2

    assert results[2]['state'] == 'inside'
    assert results[2]['initialized'] is True
    assert results[2]['pending_state'] is None
    assert results[2]['pending_count'] == 0

    return results


def initialise_and_exit(c, token):
    initialise_inside(c, token)

    # Roughly 130+ metres east of the synthetic farm centre.
    # This is safely beyond:
    #
    # radius 100 m + hysteresis 10 m = 110 m exit threshold.
    outside_longitude = 74.301400

    results = []

    for _ in range(3):
        response = post_position(
            c,
            token,
            latitude=31.500000,
            longitude=outside_longitude,
            accuracy=10,
        )

        assert response.status_code == 200, response.get_json()
        results.append(response.get_json())

    assert results[0]['state'] == 'inside'
    assert results[0]['pending_state'] == 'outside'
    assert results[0]['pending_count'] == 1
    assert results[0]['transition'] is None

    assert results[1]['state'] == 'inside'
    assert results[1]['pending_state'] == 'outside'
    assert results[1]['pending_count'] == 2
    assert results[1]['transition'] is None

    assert results[2]['state'] == 'outside'
    assert results[2]['transition'] == 'exited'
    assert results[2]['pending_state'] is None
    assert results[2]['pending_count'] == 0

    return results


def test_geofence_requires_usable_farm_location(client):
    c, db = client

    farmer = register_farmer(c)

    response = configure_geofence(c, farmer)

    assert response.status_code == 400
    assert 'farm location' in response.get_json()['error'].lower()

    poor_location = save_browser_location(
        c,
        farmer,
        accuracy=1000,
    )

    assert poor_location.status_code == 200
    assert poor_location.get_json()['usable_for_geo'] is False

    response = configure_geofence(c, farmer)

    assert response.status_code == 400


def test_geofence_configuration_uses_fixed_saved_farm_center(client):
    c, db = client

    farmer = register_farmer(c)

    location_response = save_browser_location(
        c,
        farmer,
        latitude=31.500000,
        longitude=74.300000,
        accuracy=10,
    )

    assert location_response.status_code == 200
    assert location_response.get_json()['usable_for_geo'] is True

    response = configure_geofence(c, farmer)

    assert response.status_code == 200

    data = response.get_json()
    geofence = data['geofence']

    assert geofence['enabled'] is True
    assert geofence['radius_m'] == 100
    assert geofence['hysteresis_m'] == 10
    assert geofence['max_accuracy_m'] == 30
    assert geofence['required_confirmations'] == 3
    assert geofence['state'] == 'unknown'

    # GeoJSON order is [longitude, latitude].
    assert geofence['center']['coordinates'] == [
        74.300000,
        31.500000,
    ]

    saved = c.get(
        '/api/geofence',
        headers=auth(farmer),
    )

    assert saved.status_code == 200

    saved_geofence = saved.get_json()['geofence']

    assert saved_geofence['center']['coordinates'] == [
        74.300000,
        31.500000,
    ]


def test_live_position_requires_consent_and_good_accuracy(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    no_consent = post_position(
        c,
        farmer,
        latitude=31.500000,
        longitude=74.300000,
        accuracy=10,
        consent=False,
    )

    assert no_consent.status_code == 400
    assert 'consent' in no_consent.get_json()['error'].lower()

    poor_accuracy = post_position(
        c,
        farmer,
        latitude=31.500000,
        longitude=74.300000,
        accuracy=80,
    )

    assert poor_accuracy.status_code == 200

    result = poor_accuracy.get_json()

    assert result['accepted'] is False
    assert result['required_accuracy_m'] == 30
    assert result['state'] == 'unknown'

    stored_user = db.users.find_one({
        'email': 'geofence@test.local'
    })

    assert stored_user['geofence']['state'] == 'unknown'
    assert stored_user['geofence']['last_checked_at'] is None


def test_initial_inside_state_requires_three_consecutive_readings(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    initialise_inside(c, farmer)

    user = db.users.find_one({
        'email': 'geofence@test.local'
    })

    geofence = user['geofence']

    assert geofence['state'] == 'inside'
    assert geofence['pending_state'] is None
    assert geofence['pending_count'] == 0
    assert geofence['last_distance_m'] == 0.0
    assert geofence['last_accuracy_m'] == 10.0

    # Initial state establishment is not a boundary transition.
    assert db.geofence_events.count_documents({}) == 0
    assert db.alerts.count_documents({
        'kind': 'geofence_exit'
    }) == 0


def test_hysteresis_prevents_boundary_jitter(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    initialise_inside(c, farmer)

    # Roughly 95 metres east.
    #
    # It is close to the configured 100 m boundary but still below the
    # 110 m exit threshold because hysteresis is 10 m.
    response = post_position(
        c,
        farmer,
        latitude=31.500000,
        longitude=74.301000,
        accuracy=10,
    )

    assert response.status_code == 200

    result = response.get_json()

    assert result['accepted'] is True
    assert result['state'] == 'inside'
    assert result['candidate_state'] == 'inside'
    assert result['pending_state'] is None
    assert result['pending_count'] == 0
    assert result['transition'] is None

    assert db.geofence_events.count_documents({}) == 0


def test_confirmed_exit_creates_event_and_farmer_alert(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    results = initialise_and_exit(c, farmer)

    final_result = results[-1]

    assert final_result['distance_m'] > 110
    assert final_result['state'] == 'outside'
    assert final_result['transition'] == 'exited'
    assert final_result['event'] is not None
    assert final_result['event']['event_type'] == 'exited'

    events = list(db.geofence_events.find({}))

    assert len(events) == 1
    assert events[0]['event_type'] == 'exited'
    assert events[0]['distance_m'] > 110
    assert events[0]['radius_m'] == 100

    alerts = list(db.alerts.find({
        'kind': 'geofence_exit'
    }))

    assert len(alerts) == 1

    alert = alerts[0]

    assert alert['severity'] == 'MEDIUM'
    assert alert['status'] == 'New'
    assert alert['title'] == 'Farm geofence exit detected'
    assert alert.get('geofence_event_id')

    api_alerts = c.get(
        '/api/alerts',
        headers=auth(farmer),
    )

    assert api_alerts.status_code == 200

    returned_alerts = api_alerts.get_json()

    assert any(
        alert_item.get('kind') == 'geofence_exit'
        for alert_item in returned_alerts
    )


def test_confirmed_reentry_creates_enter_event(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    initialise_and_exit(c, farmer)

    results = []

    for _ in range(3):
        response = post_position(
            c,
            farmer,
            latitude=31.500000,
            longitude=74.300000,
            accuracy=10,
        )

        assert response.status_code == 200, response.get_json()
        results.append(response.get_json())

    assert results[0]['state'] == 'outside'
    assert results[0]['pending_state'] == 'inside'
    assert results[0]['pending_count'] == 1

    assert results[1]['state'] == 'outside'
    assert results[1]['pending_state'] == 'inside'
    assert results[1]['pending_count'] == 2

    assert results[2]['state'] == 'inside'
    assert results[2]['transition'] == 'entered'
    assert results[2]['pending_state'] is None
    assert results[2]['pending_count'] == 0

    events = list(db.geofence_events.find({}))

    event_types = [
        event['event_type']
        for event in events
    ]

    assert event_types.count('exited') == 1
    assert event_types.count('entered') == 1

    # Exit creates an alert, re-entry does not create another exit alert.
    assert db.alerts.count_documents({
        'kind': 'geofence_exit'
    }) == 1

    history = c.get(
        '/api/geofence/events',
        headers=auth(farmer),
    )

    assert history.status_code == 200

    history_data = history.get_json()

    assert len(history_data) == 2

    returned_types = {
        event['event_type']
        for event in history_data
    }

    assert returned_types == {
        'entered',
        'exited',
    }


def test_removing_farm_location_removes_active_geofence(client):
    c, db = client

    farmer = register_farmer(c)

    assert save_browser_location(
        c,
        farmer,
    ).status_code == 200

    assert configure_geofence(
        c,
        farmer,
    ).status_code == 200

    before = c.get(
        '/api/geofence',
        headers=auth(farmer),
    )

    assert before.status_code == 200
    assert before.get_json()['geofence'] is not None

    removed = c.delete(
        '/api/location',
        headers=auth(farmer),
    )

    assert removed.status_code == 200

    after = c.get(
        '/api/geofence',
        headers=auth(farmer),
    )

    assert after.status_code == 200
    assert after.get_json()['geofence'] is None

    user = db.users.find_one({
        'email': 'geofence@test.local'
    })

    assert 'location' not in user
    assert 'geofence' not in user


def test_geofence_routes_are_farmer_only(client):
    c, db = client

    admin = login(
        c,
        'admin@test.local',
        'AdminPassword123!',
    )

    get_response = c.get(
        '/api/geofence',
        headers=auth(admin),
    )

    put_response = c.put(
        '/api/geofence',
        headers=auth(admin),
        json={
            'radius_m': 100,
        },
    )

    position_response = c.post(
        '/api/geofence/position',
        headers=auth(admin),
        json={
            'latitude': 31.5,
            'longitude': 74.3,
            'accuracy_m': 10,
            'consent': True,
        },
    )

    history_response = c.get(
        '/api/geofence/events',
        headers=auth(admin),
    )

    assert get_response.status_code == 403
    assert put_response.status_code == 403
    assert position_response.status_code == 403
    assert history_response.status_code == 403