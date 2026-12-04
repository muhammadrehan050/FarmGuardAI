"""Phase 3 API integration tests.

Run inside a development environment with requirements-dev.txt installed:
    pytest -q tests/test_api_phase12.py tests/test_api_phase3.py
The tests use mongomock and do not need a real MongoDB server. Coordinates below are
synthetic test fixtures only; production code contains no fixed deployment coordinates.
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
    database = mongo['farmguard_geo_test']

    def fake_init_db(app):
        dbmod._client = mongo
        dbmod._db = database
        database.users.create_index('email', unique=True)
        database.animals.create_index([('user_id', 1), ('tag_number', 1)], unique=True)
        database.cases.create_index('prediction_id', unique=True, sparse=True)
        database.verified_labels.create_index('prediction_id', unique=True)
        database.disease_events.create_index('case_id', unique=True)

    monkeypatch.setattr(dbmod, 'init_db', fake_init_db)
    app = create_app()
    app.config.update(TESTING=True)
    database.users.insert_one({
        'name': 'Admin', 'email': 'admin@test.local',
        'password_hash': bcrypt.hashpw(b'AdminPassword123!', bcrypt.gensalt()),
        'role': 'admin', 'status': 'active', 'created_at': utcnow(),
    })
    with app.test_client() as c:
        yield c, database


def auth(token):
    return {'Authorization': f'Bearer {token}'}


def login(c, email, password):
    r = c.post('/api/auth/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.get_json()
    return r.get_json()['access_token']


def register_farmer(c, name, email):
    r = c.post('/api/auth/register', json={'name': name, 'email': email, 'password': 'FarmerPassword123!', 'role': 'farmer'})
    assert r.status_code == 201
    return r.get_json()['access_token']


def register_and_approve_vet(c):
    r = c.post('/api/auth/register', json={'name': 'Dr Geo', 'email': 'vet@test.local', 'password': 'Veterinarian123!', 'role': 'veterinarian'})
    assert r.status_code == 201 and r.get_json()['requires_approval'] is True
    admin = login(c, 'admin@test.local', 'AdminPassword123!')
    vets = c.get('/api/admin/users?role=veterinarian', headers=auth(admin)).get_json()
    vet_id = vets[0]['_id']
    assert c.patch(f'/api/admin/users/{vet_id}', headers=auth(admin), json={'status': 'active'}).status_code == 200
    return login(c, 'vet@test.local', 'Veterinarian123!'), admin


def save_browser_location(c, token, lat, lng, accuracy=15, **extra):
    body = {'latitude': lat, 'longitude': lng, 'accuracy_m': accuracy, 'source': 'browser_geolocation', 'label': 'test location', 'consent': True, **extra}
    return c.put('/api/location', headers=auth(token), json=body)


def severe_payload():
    return {
        'Age': 4, 'Temperature': 41.2, 'Heart_Rate': 125, 'Respiration_Rate': 65,
        'Appetite': 'none', 'Activity': 'lethargic', 'Milk_Yield_Change': 'major_drop',
        'Water_Intake': 'reduced', 'Weight_Change': 'loss', 'Body_Condition': 'thin', 'Rumination': 'absent',
    }


def test_location_consent_quality_and_privacy(client):
    c, db = client
    farmer = register_farmer(c, 'Farmer', 'farmer@test.local')
    no_confirm = c.put('/api/location', headers=auth(farmer), json={
        'latitude': 31.5, 'longitude': 74.3, 'source': 'manual', 'consent': True,
    })
    assert no_confirm.status_code == 400
    poor = save_browser_location(c, farmer, 31.5, 74.3, accuracy=1000)
    assert poor.status_code == 200 and poor.get_json()['usable_for_geo'] is False
    good = save_browser_location(c, farmer, 31.5, 74.3, accuracy=12)
    assert good.status_code == 200 and good.get_json()['usable_for_geo'] is True
    me = c.get('/api/auth/me', headers=auth(farmer)).get_json()
    assert 'location' not in me
    own = c.get('/api/location', headers=auth(farmer)).get_json()
    assert own['location']['point']['coordinates'] == [74.3, 31.5]


def test_nearby_vet_service_radius_case_snapshot_and_verified_geofence(client):
    c, db = client
    farmer = register_farmer(c, 'Farmer One', 'farmer1@test.local')
    neighbour = register_farmer(c, 'Farmer Two', 'farmer2@test.local')
    # Test fixtures are close to each other; production code has no fixed coordinates.
    assert save_browser_location(c, farmer, 31.5204, 74.3587).status_code == 200
    assert save_browser_location(c, neighbour, 31.5250, 74.3600).status_code == 200

    vet, admin = register_and_approve_vet(c)
    vr = save_browser_location(
        c, vet, 31.5210, 74.3590,
        service_radius_km=20, public_location=True,
        clinic_name='Geo Test Clinic', contact_phone='000-test',
    )
    assert vr.status_code == 200
    nearby = c.get('/api/nearby-vets', headers=auth(farmer))
    assert nearby.status_code == 200
    assert len(nearby.get_json()['vets']) == 1
    assert nearby.get_json()['vets'][0]['distance_km'] < 1
    assert 'point' not in nearby.get_json()['vets'][0]

    animal = c.post('/api/animals', headers=auth(farmer), json={
        'name': 'Geo Cow', 'tag_number': 'GEO-001', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'
    })
    assert animal.status_code == 201
    animal_id = animal.get_json()['_id']
    pred = c.post(f'/api/animals/{animal_id}/predict-health', headers=auth(farmer), json=severe_payload())
    assert pred.status_code == 200 and pred.get_json()['risk_level'] == 'HIGH'
    case = db.cases.find_one({'animal_id': animal_id})
    assert case and case.get('location', {}).get('usable_for_geo') is True

    cases = c.get('/api/vet/cases', headers=auth(vet)).get_json()
    assert len(cases) == 1 and cases[0]['within_service_area'] is True
    case_id = cases[0]['_id']
    claim = c.post(f'/api/vet/cases/{case_id}/claim', headers=auth(vet))
    assert claim.status_code == 200

    review = c.post(f'/api/vet/cases/{case_id}/review', headers=auth(vet), json={
        'verified_label': 'Lumpy Skin Disease',
        'diagnosis': 'Confirmed during integration test',
        'recommendation': 'Follow veterinary biosecurity guidance.',
        'disease_confirmed': True,
        'confirmed_disease': 'LSD',
    })
    assert review.status_code == 200 and review.get_json()['status'] == 'Resolved'
    assert db.disease_events.count_documents({'canonical_disease': 'Lumpy Skin Disease'}) == 1
    assert db.alerts.count_documents({'user_id': db.users.find_one({'email': 'farmer2@test.local'})['_id']}) == 0  # IDs stored as strings, checked below
    neighbour_id = str(db.users.find_one({'email': 'farmer2@test.local'})['_id'])
    assert db.alerts.count_documents({'user_id': neighbour_id, 'kind': 'location_risk'}) == 1

    risk = c.get('/api/geo/local-risk', headers=auth(neighbour)).get_json()
    assert risk['available'] is True and risk['verified_events'] == 1 and risk['risk_level'] == 'MEDIUM'
    assert risk['disease_groups'][0]['disease'] == 'Lumpy Skin Disease'

    overview = c.get('/api/admin/geo/overview', headers=auth(admin))
    assert overview.status_code == 200 and overview.get_json()['verified_disease_events'] == 1


def test_generic_label_cannot_create_disease_event(client):
    c, db = client
    farmer = register_farmer(c, 'Farmer Three', 'farmer3@test.local')
    save_browser_location(c, farmer, 30.0, 70.0)
    vet, _ = register_and_approve_vet(c)
    save_browser_location(c, vet, 30.0, 70.0, service_radius_km=20, public_location=True)
    animal_id = c.post('/api/animals', headers=auth(farmer), json={
        'name': 'Cow', 'tag_number': 'GEO-002', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'
    }).get_json()['_id']
    c.post(f'/api/animals/{animal_id}/predict-health', headers=auth(farmer), json=severe_payload())
    case_id = c.get('/api/vet/cases', headers=auth(vet)).get_json()[0]['_id']
    c.post(f'/api/vet/cases/{case_id}/claim', headers=auth(vet))
    bad = c.post(f'/api/vet/cases/{case_id}/review', headers=auth(vet), json={
        'verified_label': 'Potentially Unhealthy', 'recommendation': 'Examine animal.',
        'disease_confirmed': True, 'confirmed_disease': 'Potentially Unhealthy',
    })
    assert bad.status_code == 400
    assert db.disease_events.count_documents({}) == 0
