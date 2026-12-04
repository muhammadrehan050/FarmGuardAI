"""FarmGuardAI security, negative-input, and edge-case API tests.

These tests use mongomock and do not modify the real MongoDB database.
They intentionally send invalid or unauthorized requests to verify that
the application fails safely.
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
    database = mongo["farmguard_security_test"]

    def fake_init_db(app):
        dbmod._client = mongo
        dbmod._db = database

        database.users.create_index("email", unique=True)
        database.animals.create_index(
            [("user_id", 1), ("tag_number", 1)],
            unique=True,
        )
        database.cases.create_index(
            "prediction_id",
            unique=True,
            sparse=True,
        )
        database.verified_labels.create_index(
            "prediction_id",
            unique=True,
        )
        database.disease_events.create_index(
            "case_id",
            unique=True,
        )

    monkeypatch.setattr(dbmod, "init_db", fake_init_db)

    app = create_app()
    app.config.update(TESTING=True)

    database.users.insert_one(
        {
            "name": "Security Test Admin",
            "email": "admin@test.local",
            "password_hash": bcrypt.hashpw(
                b"AdminPassword123!",
                bcrypt.gensalt(),
            ),
            "role": "admin",
            "status": "active",
            "created_at": utcnow(),
        }
    )

    with app.test_client() as c:
        yield c, database


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def assert_rejected(response):
    """Any controlled 4xx response is considered a safe rejection."""
    assert 400 <= response.status_code < 500, (
        f"Expected a controlled 4xx rejection, "
        f"got {response.status_code}: {response.get_data(as_text=True)}"
    )


def login(c, email, password):
    response = c.post(
        "/api/auth/login",
        json={
            "email": email,
            "password": password,
        },
    )

    assert response.status_code == 200, response.get_json()
    return response.get_json()["access_token"]


def register_farmer(c, name, email):
    response = c.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "FarmerPassword123!",
            "role": "farmer",
        },
    )

    assert response.status_code == 201, response.get_json()
    return response.get_json()["access_token"]


def register_and_approve_vet(c, db, name, email):
    response = c.post(
        "/api/auth/register",
        json={
            "name": name,
            "email": email,
            "password": "Veterinarian123!",
            "role": "veterinarian",
        },
    )

    assert response.status_code == 201, response.get_json()
    assert response.get_json()["requires_approval"] is True

    admin_token = login(
        c,
        "admin@test.local",
        "AdminPassword123!",
    )

    vet = db.users.find_one({"email": email})
    assert vet is not None

    approve = c.patch(
        f"/api/admin/users/{vet['_id']}",
        headers=auth(admin_token),
        json={"status": "active"},
    )

    assert approve.status_code == 200, approve.get_json()

    return login(
        c,
        email,
        "Veterinarian123!",
    )


def save_browser_location(
    c,
    token,
    lat,
    lng,
    accuracy=15,
    **extra,
):
    body = {
        "latitude": lat,
        "longitude": lng,
        "accuracy_m": accuracy,
        "source": "browser_geolocation",
        "label": "security test location",
        "consent": True,
        **extra,
    }

    return c.put(
        "/api/location",
        headers=auth(token),
        json=body,
    )


def create_animal(c, farmer_token, tag):
    response = c.post(
        "/api/animals",
        headers=auth(farmer_token),
        json={
            "name": f"Test Cow {tag}",
            "tag_number": tag,
            "species": "Cattle",
            "breed": "Sahiwal",
            "gender": "Female",
        },
    )

    assert response.status_code == 201, response.get_json()
    return response.get_json()["_id"]


def severe_payload():
    return {
        "Age": 4,
        "Temperature": 41.2,
        "Heart_Rate": 125,
        "Respiration_Rate": 65,
        "Appetite": "none",
        "Activity": "lethargic",
        "Milk_Yield_Change": "major_drop",
        "Water_Intake": "reduced",
        "Weight_Change": "loss",
        "Body_Condition": "thin",
        "Rumination": "absent",
    }


# -------------------------------------------------------------------
# AUTHENTICATION / AUTHORIZATION
# -------------------------------------------------------------------


def test_wrong_password_is_rejected(client):
    c, _ = client

    register_farmer(
        c,
        "Wrong Password Farmer",
        "wrong-password@test.local",
    )

    response = c.post(
        "/api/auth/login",
        json={
            "email": "wrong-password@test.local",
            "password": "DefinitelyWrongPassword!",
        },
    )

    assert_rejected(response)

    body = response.get_json() or {}
    assert "access_token" not in body


def test_protected_routes_reject_missing_token(client):
    c, _ = client

    responses = [
        c.get("/api/auth/me"),
        c.get("/api/animals"),
        c.get("/api/vet/cases"),
        c.get("/api/admin/users"),
        c.get("/api/reports/pdf"),
    ]

    for response in responses:
        assert_rejected(response)


def test_farmer_cannot_access_admin_or_vet_routes(client):
    c, _ = client

    farmer = register_farmer(
        c,
        "Normal Farmer",
        "normal-farmer@test.local",
    )

    admin_response = c.get(
        "/api/admin/users",
        headers=auth(farmer),
    )

    vet_response = c.get(
        "/api/vet/cases",
        headers=auth(farmer),
    )

    assert_rejected(admin_response)
    assert_rejected(vet_response)


def test_pending_veterinarian_cannot_login(client):
    c, _ = client

    register = c.post(
        "/api/auth/register",
        json={
            "name": "Pending Vet",
            "email": "pending-vet@test.local",
            "password": "Veterinarian123!",
            "role": "veterinarian",
        },
    )

    assert register.status_code == 201
    assert register.get_json()["requires_approval"] is True

    login_attempt = c.post(
        "/api/auth/login",
        json={
            "email": "pending-vet@test.local",
            "password": "Veterinarian123!",
        },
    )

    assert_rejected(login_attempt)


# -------------------------------------------------------------------
# OWNERSHIP / DATA ISOLATION
# -------------------------------------------------------------------


def test_farmer_cannot_predict_for_another_farmers_animal(client):
    c, _ = client

    farmer_one = register_farmer(
        c,
        "Farmer Owner",
        "owner@test.local",
    )

    farmer_two = register_farmer(
        c,
        "Different Farmer",
        "different@test.local",
    )

    animal_id = create_animal(
        c,
        farmer_one,
        "SEC-OWN-001",
    )

    response = c.post(
        f"/api/animals/{animal_id}/predict-health",
        headers=auth(farmer_two),
        json=severe_payload(),
    )

    assert_rejected(response)


def test_invalid_animal_id_fails_safely(client):
    c, _ = client

    farmer = register_farmer(
        c,
        "Invalid ID Farmer",
        "invalid-id@test.local",
    )

    response = c.post(
        "/api/animals/not-a-valid-object-id/predict-health",
        headers=auth(farmer),
        json=severe_payload(),
    )

    assert_rejected(response)


# -------------------------------------------------------------------
# LOCATION VALIDATION
# -------------------------------------------------------------------


def test_invalid_latitude_and_longitude_are_rejected(client):
    c, _ = client

    farmer = register_farmer(
        c,
        "Location Farmer",
        "location@test.local",
    )

    invalid_latitude = save_browser_location(
        c,
        farmer,
        91.0,
        74.0,
    )

    invalid_longitude = save_browser_location(
        c,
        farmer,
        31.0,
        181.0,
    )

    assert_rejected(invalid_latitude)
    assert_rejected(invalid_longitude)


def test_location_without_consent_is_rejected(client):
    c, _ = client

    farmer = register_farmer(
        c,
        "Consent Farmer",
        "consent@test.local",
    )

    response = c.put(
        "/api/location",
        headers=auth(farmer),
        json={
            "latitude": 31.5,
            "longitude": 74.3,
            "accuracy_m": 15,
            "source": "browser_geolocation",
            "label": "no-consent test",
            "consent": False,
        },
    )

    assert_rejected(response)


def test_manual_location_requires_real_world_confirmation(client):
    c, _ = client

    farmer = register_farmer(
        c,
        "Manual Farmer",
        "manual@test.local",
    )

    response = c.put(
        "/api/location",
        headers=auth(farmer),
        json={
            "latitude": 31.5,
            "longitude": 74.3,
            "source": "manual",
            "label": "manual test",
            "consent": True,
        },
    )

    assert_rejected(response)


# -------------------------------------------------------------------
# PDF AUTHORIZATION
# -------------------------------------------------------------------


def test_pdf_report_is_farmer_only(client):
    c, _ = client

    admin = login(
        c,
        "admin@test.local",
        "AdminPassword123!",
    )

    admin_response = c.get(
        "/api/reports/pdf",
        headers=auth(admin),
    )

    assert_rejected(admin_response)

    farmer = register_farmer(
        c,
        "PDF Farmer",
        "pdf-farmer@test.local",
    )

    farmer_response = c.get(
        "/api/reports/pdf",
        headers=auth(farmer),
    )

    assert farmer_response.status_code == 200
    assert farmer_response.data.startswith(b"%PDF-")


# -------------------------------------------------------------------
# VETERINARY SERVICE-RADIUS SECURITY
# -------------------------------------------------------------------


def test_out_of_radius_vet_cannot_claim_geo_case(client):
    c, db = client

    farmer = register_farmer(
        c,
        "Geo Farmer",
        "geo-farmer@test.local",
    )

    assert save_browser_location(
        c,
        farmer,
        31.5204,
        74.3587,
    ).status_code == 200

    vet = register_and_approve_vet(
        c,
        db,
        "Far Away Vet",
        "far-vet@test.local",
    )

    assert save_browser_location(
        c,
        vet,
        33.6844,
        73.0479,
        service_radius_km=5,
        public_location=True,
        clinic_name="Far Away Test Clinic",
    ).status_code == 200

    animal_id = create_animal(
        c,
        farmer,
        "SEC-GEO-001",
    )

    prediction = c.post(
        f"/api/animals/{animal_id}/predict-health",
        headers=auth(farmer),
        json=severe_payload(),
    )

    assert prediction.status_code == 200
    assert prediction.get_json()["risk_level"] == "HIGH"

    case = db.cases.find_one(
        {"animal_id": animal_id}
    )

    assert case is not None

    claim = c.post(
        f"/api/vet/cases/{case['_id']}/claim",
        headers=auth(vet),
    )

    assert_rejected(claim)


# -------------------------------------------------------------------
# CASE OWNERSHIP / DOUBLE CLAIM
# -------------------------------------------------------------------


def test_second_vet_cannot_claim_already_claimed_case(client):
    c, db = client

    farmer = register_farmer(
        c,
        "Case Farmer",
        "case-farmer@test.local",
    )

    assert save_browser_location(
        c,
        farmer,
        31.5204,
        74.3587,
    ).status_code == 200

    vet_one = register_and_approve_vet(
        c,
        db,
        "Vet One",
        "vet-one@test.local",
    )

    vet_two = register_and_approve_vet(
        c,
        db,
        "Vet Two",
        "vet-two@test.local",
    )

    assert save_browser_location(
        c,
        vet_one,
        31.5210,
        74.3590,
        service_radius_km=20,
        public_location=True,
        clinic_name="Vet One Clinic",
    ).status_code == 200

    assert save_browser_location(
        c,
        vet_two,
        31.5215,
        74.3595,
        service_radius_km=20,
        public_location=True,
        clinic_name="Vet Two Clinic",
    ).status_code == 200

    animal_id = create_animal(
        c,
        farmer,
        "SEC-CLAIM-001",
    )

    prediction = c.post(
        f"/api/animals/{animal_id}/predict-health",
        headers=auth(farmer),
        json=severe_payload(),
    )

    assert prediction.status_code == 200

    case = db.cases.find_one(
        {"animal_id": animal_id}
    )

    assert case is not None
    case_id = str(case["_id"])

    first_claim = c.post(
        f"/api/vet/cases/{case_id}/claim",
        headers=auth(vet_one),
    )

    assert first_claim.status_code == 200

    second_claim = c.post(
        f"/api/vet/cases/{case_id}/claim",
        headers=auth(vet_two),
    )

    assert_rejected(second_claim)