import io
import bcrypt
import mongomock
import pytest
from bson import ObjectId

import app.db as dbmod
from app import create_app
from app.utils import utcnow


@pytest.fixture()
def client(monkeypatch):
    mongo = mongomock.MongoClient()
    database = mongo['farmguard_test']

    def fake_init_db(app):
        dbmod._client = mongo
        dbmod._db = database
        database.users.create_index('email', unique=True)
        database.animals.create_index([('user_id', 1), ('tag_number', 1)], unique=True)
        database.cases.create_index('prediction_id', unique=True, sparse=True)
        database.verified_labels.create_index('prediction_id', unique=True)

    monkeypatch.setattr(dbmod, 'init_db', fake_init_db)
    app = create_app()
    app.config.update(TESTING=True)

    admin_id = database.users.insert_one({
        'name': 'Admin',
        'email': 'admin@test.local',
        'password_hash': bcrypt.hashpw(b'AdminPassword123!', bcrypt.gensalt()),
        'role': 'admin',
        'status': 'active',
        'created_at': utcnow(),
    }).inserted_id

    with app.test_client() as c:
        yield c, database, str(admin_id)


def auth_header(token):
    return {'Authorization': f'Bearer {token}'}


def register_farmer(c):
    r = c.post('/api/auth/register', json={
        'name': 'Farmer One', 'email': 'farmer@test.local', 'password': 'FarmerPassword123!', 'role': 'farmer'
    })
    assert r.status_code == 201
    return r.get_json()['access_token']


def login(c, email, password):
    r = c.post('/api/auth/login', json={'email': email, 'password': password})
    assert r.status_code == 200, r.get_json()
    return r.get_json()['access_token']


def test_phase1_farmer_health_and_case_flow(client):
    c, db, _ = client
    token = register_farmer(c)
    h = auth_header(token)

    animal = c.post('/api/animals', headers=h, json={
        'name': 'Rani', 'tag_number': 'COW-001', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female', 'weight': 430
    })
    assert animal.status_code == 201
    animal_id = animal.get_json()['_id']

    healthy = c.post(f'/api/animals/{animal_id}/predict-health', headers=h, json={
        'Age': 4, 'Temperature': 38.6, 'Heart_Rate': 65, 'Respiration_Rate': 22,
        'Appetite': 'reduced', 'Activity': 'normal', 'Milk_Yield_Change': 'normal',
        'Water_Intake': 'normal', 'Weight_Change': 'stable', 'Body_Condition': 'normal', 'Rumination': 'normal'
    })
    assert healthy.status_code == 200
    assert healthy.get_json()['prediction'] == 'Healthy'
    assert healthy.get_json()['stage2']['enabled'] is False

    unhealthy = c.post(f'/api/animals/{animal_id}/predict-health', headers=h, json={
        'Age': 4, 'Temperature': 41.2, 'Heart_Rate': 125, 'Respiration_Rate': 65,
        'Appetite': 'none', 'Activity': 'lethargic', 'Milk_Yield_Change': 'major_drop',
        'Water_Intake': 'reduced', 'Weight_Change': 'loss', 'Body_Condition': 'thin', 'Rumination': 'absent'
    })
    assert unhealthy.status_code == 200
    body = unhealthy.get_json()
    assert body['prediction'] == 'Potentially Unhealthy'
    assert body['risk_level'] == 'HIGH'
    assert db.alerts.count_documents({'animal_id': animal_id}) == 1
    assert db.cases.count_documents({'animal_id': animal_id}) == 1


def test_phase2_vet_approval_claim_and_verification(client, monkeypatch):
    c, db, _ = client
    farmer_token = register_farmer(c)
    farmer_h = auth_header(farmer_token)
    animal_id = c.post('/api/animals', headers=farmer_h, json={
        'name': 'Gauri', 'tag_number': 'COW-002', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'
    }).get_json()['_id']

    # Create an AI case through Stage 1.
    pred = c.post(f'/api/animals/{animal_id}/predict-health', headers=farmer_h, json={
        'Age': 5, 'Temperature': 41.0, 'Heart_Rate': 122, 'Respiration_Rate': 61,
        'Appetite': 'none', 'Activity': 'lethargic', 'Milk_Yield_Change': 'major_drop',
        'Water_Intake': 'reduced', 'Weight_Change': 'loss', 'Body_Condition': 'thin', 'Rumination': 'absent'
    })
    assert pred.status_code == 200

    # Vet registration is pending by default.
    vr = c.post('/api/auth/register', json={
        'name': 'Dr Vet', 'email': 'vet@test.local', 'password': 'Veterinarian123!', 'role': 'veterinarian'
    })
    assert vr.status_code == 201 and vr.get_json()['requires_approval'] is True
    assert c.post('/api/auth/login', json={'email': 'vet@test.local', 'password': 'Veterinarian123!'}).status_code == 403

    # Admin approves the vet.
    admin_token = login(c, 'admin@test.local', 'AdminPassword123!')
    users = c.get('/api/admin/users?role=veterinarian', headers=auth_header(admin_token)).get_json()
    vet_id = users[0]['_id']
    approve = c.patch(f'/api/admin/users/{vet_id}', headers=auth_header(admin_token), json={'status': 'active'})
    assert approve.status_code == 200

    vet_token = login(c, 'vet@test.local', 'Veterinarian123!')
    vet_h = auth_header(vet_token)
    cases = c.get('/api/vet/cases', headers=vet_h)
    assert cases.status_code == 200 and len(cases.get_json()) == 1
    case_id = cases.get_json()[0]['_id']

    claim = c.post(f'/api/vet/cases/{case_id}/claim', headers=vet_h)
    assert claim.status_code == 200 and claim.get_json()['status'] == 'In Review'
    review = c.post(f'/api/vet/cases/{case_id}/review', headers=vet_h, json={
        'verified_label': 'Needs clinical examination',
        'diagnosis': 'Provisional veterinary note',
        'recommendation': 'Isolate and arrange an on-site examination.',
        'notes': 'FYP verification workflow test',
    })
    assert review.status_code == 200 and review.get_json()['status'] == 'Resolved'
    assert db.verified_labels.count_documents({'verified_by': vet_id}) == 1
    assert db.alerts.count_documents({'kind': 'vet_review'}) == 1


def test_image_endpoint_can_create_review_case(client, monkeypatch):
    c, db, _ = client
    farmer_token = register_farmer(c)
    h = auth_header(farmer_token)
    animal_id = c.post('/api/animals', headers=h, json={
        'name': 'Image Cow', 'tag_number': 'IMG-001', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'
    }).get_json()['_id']

    import app.routes as routes
    monkeypatch.setattr(routes, 'analyze_image', lambda path: {
        'screening_type': 'vision', 'prediction': 'LSD', 'raw_prediction': 'LSD',
        'confidence': .96, 'confidence_band': 'HIGH', 'review_required': False,
        'review_reasons': [], 'probabilities': {'FMD': .01, 'IBK': .01, 'LSD': .96, 'Normal': .02},
        'model_name': 'test', 'model_version': 'test', 'model_source': 'test',
        'image_sha256': __import__('hashlib').sha256(__import__('pathlib').Path(path).read_bytes()).hexdigest(),
    })
    r = c.post(
        f'/api/animals/{animal_id}/analyze-image', headers=h,
        data={'image': (io.BytesIO(__import__('pathlib').Path(__file__).with_name('fixtures').joinpath('valid_screening.jpg').read_bytes()), 'cow.jpg')},
        content_type='multipart/form-data',
    )
    assert r.status_code == 200
    assert r.get_json()['risk_level'] == 'HIGH'
    assert db.cases.count_documents({'animal_id': animal_id, 'source_type': 'image'}) == 1


def test_invalid_image_rejected_without_side_effects(client, monkeypatch):
    c, db, _ = client
    h = auth_header(register_farmer(c))
    animal_id = c.post('/api/animals', headers=h, json={'name': 'Invalid Image Cow', 'tag_number': 'IMG-002', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'}).get_json()['_id']
    import app.routes as routes
    def forbidden_inference(path):
        raise AssertionError('Invalid image reached AI inference')
    monkeypatch.setattr(routes, 'analyze_image', forbidden_inference)
    collections = [db.predictions, db.alerts, db.cases]
    before = [x.count_documents({}) for x in collections]
    r = c.post(f'/api/animals/{animal_id}/analyze-image', headers=h, data={'image': (io.BytesIO(b'invalid-image-bytes'), 'invalid.jpg')}, content_type='multipart/form-data')
    assert r.status_code == 400, r.get_json()
    assert [x.count_documents({}) for x in collections] == before
