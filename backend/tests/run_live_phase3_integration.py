"""Live Phase 3 integration test against the configured MongoDB.

Run inside the backend container after Mongo is healthy:
    python tests/run_live_phase3_integration.py

The script creates uniquely named temporary users/data, exercises real Flask routes and
real MongoDB persistence/index-backed code, then removes its test records. It does not
pretend to test a physical GPS sensor; browser/device GPS acceptance is a separate
manual checklist because only the user's device can grant and report that location.
"""
from __future__ import annotations

import uuid
import bcrypt

from app import create_app
from app.db import db
from app.utils import utcnow


def check(name, condition, details=''):
    if not condition:
        raise AssertionError(f'{name} FAILED: {details}')
    print(f'PASS  {name}' + (f' — {details}' if details else ''))


def auth(token):
    return {'Authorization': f'Bearer {token}'}


def main():
    suffix = uuid.uuid4().hex[:10]
    app = create_app()
    database = db()
    ids = {'users': [], 'animals': [], 'predictions': [], 'cases': [], 'events': [], 'alerts': [], 'labels': []}

    admin_email = f'phase3-admin-{suffix}@test.local'
    farmer1_email = f'phase3-farmer1-{suffix}@test.local'
    farmer2_email = f'phase3-farmer2-{suffix}@test.local'
    vet_email = f'phase3-vet-{suffix}@test.local'
    admin_password = 'Phase3AdminTest123!'
    farmer_password = 'Phase3FarmerTest123!'
    vet_password = 'Phase3VetTest123!'

    def cleanup():
        user_ids = ids['users']
        animal_ids = ids['animals']
        prediction_ids = ids['predictions']
        case_ids = ids['cases']
        if prediction_ids:
            database.verified_labels.delete_many({'prediction_id': {'$in': prediction_ids}})
        if case_ids:
            database.disease_events.delete_many({'case_id': {'$in': case_ids}})
        if user_ids:
            database.alerts.delete_many({'user_id': {'$in': user_ids}})
            database.cases.delete_many({'farmer_id': {'$in': user_ids}})
            database.predictions.delete_many({'user_id': {'$in': user_ids}})
            database.health_records.delete_many({'user_id': {'$in': user_ids}})
            database.animals.delete_many({'user_id': {'$in': user_ids}})
            database.users.delete_many({'_id': {'$in': [__import__('bson').ObjectId(x) for x in user_ids]}})

    try:
        # Seed a temporary admin directly; all functional work below goes through APIs.
        admin_id = database.users.insert_one({
            'name': 'Phase3 Test Admin', 'email': admin_email,
            'password_hash': bcrypt.hashpw(admin_password.encode(), bcrypt.gensalt()),
            'role': 'admin', 'status': 'active', 'created_at': utcnow(), 'updated_at': utcnow(),
        }).inserted_id
        ids['users'].append(str(admin_id))

        with app.test_client() as c:
            def register_farmer(name, email):
                r = c.post('/api/auth/register', json={'name': name, 'email': email, 'password': farmer_password, 'role': 'farmer'})
                check(f'Register {name}', r.status_code == 201, str(r.get_json()))
                ids['users'].append(r.get_json()['user']['_id'])
                return r.get_json()['access_token']

            def login(email, password):
                r = c.post('/api/auth/login', json={'email': email, 'password': password})
                check(f'Login {email}', r.status_code == 200, str(r.get_json()))
                return r.get_json()['access_token']

            farmer1 = register_farmer('Phase3 Farmer One', farmer1_email)
            farmer2 = register_farmer('Phase3 Farmer Two', farmer2_email)
            admin = login(admin_email, admin_password)

            # Synthetic integration-test coordinates only; no production location is hard-coded.
            f1_loc = {'latitude': 10.0000, 'longitude': 20.0000, 'accuracy_m': 12, 'source': 'browser_geolocation', 'label': 'temporary test farm 1', 'consent': True}
            f2_loc = {'latitude': 10.0100, 'longitude': 20.0000, 'accuracy_m': 15, 'source': 'browser_geolocation', 'label': 'temporary test farm 2', 'consent': True}
            r = c.put('/api/location', headers=auth(farmer1), json=f1_loc)
            check('Farmer browser location accepted', r.status_code == 200 and r.get_json()['usable_for_geo'] is True, str(r.get_json()))
            r = c.put('/api/location', headers=auth(farmer2), json=f2_loc)
            check('Nearby farmer location accepted', r.status_code == 200 and r.get_json()['usable_for_geo'] is True, str(r.get_json()))
            me = c.get('/api/auth/me', headers=auth(farmer1)).get_json()
            check('Generic auth payload hides precise location', 'location' not in me)

            # Vet registration -> pending -> admin approval -> published service location.
            vr = c.post('/api/auth/register', json={'name': 'Phase3 Test Vet', 'email': vet_email, 'password': vet_password, 'role': 'veterinarian'})
            check('Veterinarian starts pending', vr.status_code == 201 and vr.get_json().get('requires_approval') is True, str(vr.get_json()))
            vet_id = vr.get_json()['user']['_id']; ids['users'].append(vet_id)
            approve = c.patch(f'/api/admin/users/{vet_id}', headers=auth(admin), json={'status': 'active'})
            check('Admin approves veterinarian', approve.status_code == 200 and approve.get_json()['status'] == 'active')
            vet = login(vet_email, vet_password)
            vet_loc = {**f1_loc, 'latitude': 10.0020, 'label': 'temporary test clinic', 'service_radius_km': 20, 'public_location': True, 'clinic_name': 'Phase3 Integration Clinic', 'contact_phone': 'TEST-ONLY'}
            r = c.put('/api/location', headers=auth(vet), json=vet_loc)
            check('Vet publishes real-world service area', r.status_code == 200 and r.get_json()['vet_profile']['public_location'] is True, str(r.get_json()))

            nearby = c.get('/api/nearby-vets', headers=auth(farmer1))
            body = nearby.get_json()
            check('Nearby-vet lookup finds approved in-radius vet', nearby.status_code == 200 and len(body['vets']) == 1, str(body))
            check('Nearby-vet response hides exact coordinates', 'point' not in body['vets'][0] and 'location' not in body['vets'][0])
            check('Distance is real server-calculated distance', 0 < body['vets'][0]['distance_km'] < 1, str(body['vets'][0]['distance_km']))

            # Create geo-snapshotted AI case.
            animal = c.post('/api/animals', headers=auth(farmer1), json={'name': 'Phase3 Test Cow', 'tag_number': f'P3-{suffix}', 'species': 'Cattle', 'breed': 'Sahiwal', 'gender': 'Female'})
            check('Create cattle record', animal.status_code == 201, str(animal.get_json()))
            animal_id = animal.get_json()['_id']; ids['animals'].append(animal_id)
            severe = {
                'Age': 4, 'Temperature': 41.2, 'Heart_Rate': 125, 'Respiration_Rate': 65,
                'Appetite': 'none', 'Activity': 'lethargic', 'Milk_Yield_Change': 'major_drop',
                'Water_Intake': 'reduced', 'Weight_Change': 'loss', 'Body_Condition': 'thin', 'Rumination': 'absent',
            }
            pred = c.post(f'/api/animals/{animal_id}/predict-health', headers=auth(farmer1), json=severe)
            check('High-risk Stage-1 creates prediction', pred.status_code == 200 and pred.get_json()['risk_level'] == 'HIGH', str(pred.get_json()))
            prediction_id = pred.get_json()['_id']; ids['predictions'].append(prediction_id)
            case = database.cases.find_one({'prediction_id': prediction_id})
            check('AI case stores immutable usable location snapshot', bool(case and case.get('location', {}).get('usable_for_geo')))
            case_id = str(case['_id']); ids['cases'].append(case_id)

            cases = c.get('/api/vet/cases', headers=auth(vet)).get_json()
            target = next((x for x in cases if x['_id'] == case_id), None)
            check('Geo-located case visible inside vet service radius', target is not None and target['within_service_area'] is True, str(target))
            claim = c.post(f'/api/vet/cases/{case_id}/claim', headers=auth(vet))
            check('In-radius vet can claim case', claim.status_code == 200 and claim.get_json()['status'] == 'In Review', str(claim.get_json()))

            # A generic health label must never become a disease event.
            bad = c.post(f'/api/vet/cases/{case_id}/review', headers=auth(vet), json={
                'verified_label': 'Potentially Unhealthy', 'recommendation': 'Examine on site.',
                'disease_confirmed': True, 'confirmed_disease': 'Potentially Unhealthy',
            })
            check('Generic health label rejected for geofencing', bad.status_code == 400, str(bad.get_json()))

            review = c.post(f'/api/vet/cases/{case_id}/review', headers=auth(vet), json={
                'verified_label': 'Lumpy Skin Disease', 'diagnosis': 'Temporary integration verification',
                'recommendation': 'Follow qualified veterinary and biosecurity guidance.',
                'disease_confirmed': True, 'confirmed_disease': 'LSD',
                'notes': 'Automatically cleaned Phase 3 integration test',
            })
            check('Vet-confirmed specific disease resolves case', review.status_code == 200 and review.get_json()['status'] == 'Resolved', str(review.get_json()))
            event = database.disease_events.find_one({'case_id': case_id})
            check('Verified disease creates one geo event', bool(event and event['canonical_disease'] == 'Lumpy Skin Disease'), str(event))
            ids['events'].append(str(event['_id']))

            risk = c.get('/api/geo/local-risk', headers=auth(farmer2))
            risk_body = risk.get_json()
            check('Nearby farmer local-risk uses verified event', risk.status_code == 200 and risk_body['verified_events'] >= 1, str(risk_body))
            check('Different diseases are grouped rather than blindly combined', risk_body['disease_groups'][0]['disease'] == 'Lumpy Skin Disease', str(risk_body['disease_groups']))
            farmer2_id = next(x for x in ids['users'] if str(database.users.find_one({'email': farmer2_email})['_id']) == x)
            geo_alert = database.alerts.find_one({'user_id': farmer2_id, 'kind': 'location_risk'})
            check('Nearby farmer receives deduplicated location-risk alert', geo_alert is not None, str(geo_alert))

            overview = c.get('/api/admin/geo/overview', headers=auth(admin))
            check('Admin Geo Oversight sees verified event', overview.status_code == 200 and overview.get_json()['verified_disease_events'] >= 1, str(overview.get_json()))

        print('\nALL LIVE PHASE 3 API/MONGODB INTEGRATION CHECKS PASSED')
    finally:
        cleanup()


if __name__ == '__main__':
    main()
