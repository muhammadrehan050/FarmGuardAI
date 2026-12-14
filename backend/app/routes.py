from pathlib import Path
from copy import deepcopy
from datetime import timedelta
import io
import hashlib
import json
import uuid

import bcrypt
from flask import current_app, Blueprint, jsonify, request, g, send_file
from flask_jwt_extended import create_access_token
from pymongo.errors import DuplicateKeyError

from .authz import public_user, role_required
from .config import Config
from .db import db
from .ml import (
    analyze_image,
    disease_stage2_status,
    predict_disease_stage2,
    predict_health_screening,
    risk_for,
    tabular_status,
    vision_status,
)
from .utils import oid, require_fields, serialize, utcnow
from .geo import (
    canonical_disease_label,
    distance_between_points,
    haversine_km,
    is_specific_disease_label,
    location_document,
    location_is_usable,
    operational_risk_level,
    validate_accuracy,
    validate_coordinates,
)

api = Blueprint('api', __name__)
ALLOWED_EXT = {'.jpg', '.jpeg', '.png', '.webp'}
VALID_USER_ROLES = {'farmer', 'veterinarian', 'admin'}
VALID_USER_STATUSES = {'active', 'pending', 'disabled'}


from .external_vets import ExternalVetDiscoveryError, google_maps_search_url, search_nearby_veterinarians
from .report_pdf import build_farmer_report_pdf

GEO_SETTINGS_ID = 'geo'


def _default_geo_settings():
    return {
        'max_gps_accuracy_m': Config.GEO_MAX_GPS_ACCURACY_M,
        'default_vet_radius_km': Config.GEO_DEFAULT_VET_RADIUS_KM,
        'max_vet_radius_km': Config.GEO_MAX_VET_RADIUS_KM,
        'risk_radius_km': Config.GEO_RISK_RADIUS_KM,
        'risk_window_days': Config.GEO_RISK_WINDOW_DAYS,
        'risk_medium_count': Config.GEO_RISK_MEDIUM_COUNT,
        'risk_high_count': Config.GEO_RISK_HIGH_COUNT,
        'alert_radius_km': Config.GEO_ALERT_RADIUS_KM,
        'external_vet_search_radius_km': Config.OSM_VET_SEARCH_RADIUS_KM,
        'external_vet_max_results': Config.OSM_VET_MAX_RESULTS,
    }


def _geo_settings():
    settings = _default_geo_settings()
    stored = db().system_settings.find_one({'_id': GEO_SETTINGS_ID}) or {}
    for key in settings:
        if key in stored:
            settings[key] = stored[key]
    return settings


def _location_snapshot(user_id):
    user = _user_by_id(user_id)
    loc = deepcopy((user or {}).get('location'))
    return loc if location_is_usable(loc) else None


def _location_point(location):
    return (location or {}).get('point') if location_is_usable(location) else None


def _distance_km(origin_location, target_location):
    if not location_is_usable(origin_location) or not location_is_usable(target_location):
        return None
    try:
        return distance_between_points(origin_location['point'], target_location['point'])
    except Exception:
        return None


def _nearby_docs(collection, location, max_distance_km, base_query=None, limit=500):
    """Use MongoDB's 2dsphere query in production, with a Python fallback for tests."""
    if not location_is_usable(location):
        return []
    point = location['point']
    base_query = dict(base_query or {})
    query = dict(base_query)
    query['location.point'] = {
        '$near': {
            '$geometry': point,
            '$maxDistance': float(max_distance_km) * 1000.0,
        }
    }
    try:
        return list(collection.find(query).limit(limit))
    except (NotImplementedError, AttributeError):
        # mongomock and some restricted test doubles do not implement $near.
        result = []
        for doc in collection.find(base_query).limit(limit * 3):
            d = _distance_km(location, doc.get('location'))
            if d is not None and d <= float(max_distance_km):
                result.append((d, doc))
        result.sort(key=lambda x: x[0])
        return [doc for _, doc in result[:limit]]


def _nearby_vets_for_location(location, limit=20):
    settings = _geo_settings()
    candidates = _nearby_docs(
        db().users,
        location,
        settings['max_vet_radius_km'],
        {
            'role': 'veterinarian',
            'status': 'active',
            'vet_profile.public_location': True,
            'location.usable_for_geo': True,
        },
        limit=500,
    )
    out = []
    for vet in candidates:
        distance = _distance_km(location, vet.get('location'))
        radius = float((vet.get('vet_profile') or {}).get('service_radius_km') or settings['default_vet_radius_km'])
        if distance is None or distance > radius:
            continue
        profile = vet.get('vet_profile') or {}
        out.append({
            'vet_id': str(vet['_id']),
            'name': vet.get('name'),
            'email': vet.get('email'),
            'clinic_name': profile.get('clinic_name') or '',
            'contact_phone': profile.get('contact_phone') or '',
            'distance_km': round(distance, 2),
            'service_radius_km': radius,
            'location_label': (vet.get('location') or {}).get('label') or '',
        })
    out.sort(key=lambda x: x['distance_km'])
    return out[:limit]


def _events_near_location(location):
    settings = _geo_settings()
    cutoff = utcnow() - timedelta(days=int(settings['risk_window_days']))
    events = _nearby_docs(
        db().disease_events,
        location,
        settings['risk_radius_km'],
        {'verified_at': {'$gte': cutoff}},
        limit=1000,
    )
    enriched = []
    for event in events:
        distance = _distance_km(location, event.get('location'))
        if distance is None:
            continue
        item = serialize(event)
        item.pop('location', None)
        item['distance_km'] = round(distance, 2)
        enriched.append(item)
    enriched.sort(key=lambda x: x['distance_km'])
    return enriched


def _local_geo_risk(location):
    settings = _geo_settings()
    if not location_is_usable(location):
        return {
            'available': False,
            'risk_level': 'UNKNOWN',
            'reason': 'A usable real-world location is required for local risk assessment.',
            'settings': settings,
        }
    events = _events_near_location(location)
    groups = {}
    for event in events:
        disease = event.get('canonical_disease') or event.get('confirmed_disease') or 'Unknown'
        groups.setdefault(disease, []).append(event)
    group_rows = []
    highest_count = 0
    for disease, rows in groups.items():
        highest_count = max(highest_count, len(rows))
        group_rows.append({
            'disease': disease,
            'verified_events': len(rows),
            'nearest_distance_km': min(x['distance_km'] for x in rows),
        })
    group_rows.sort(key=lambda x: (-x['verified_events'], x['nearest_distance_km']))
    risk = operational_risk_level(
        highest_count,
        medium_count=settings['risk_medium_count'],
        high_count=settings['risk_high_count'],
    )
    return {
        'available': True,
        'risk_level': risk,
        'verified_events': len(events),
        'disease_groups': group_rows,
        'nearest_event_km': events[0]['distance_km'] if events else None,
        'radius_km': settings['risk_radius_km'],
        'window_days': settings['risk_window_days'],
        'method': 'Verified veterinarian-confirmed disease events within the configured radius/window.',
    }


def _vet_case_summary(case, vet_user):
    out = _case_summary(case)
    distance = _distance_km(vet_user.get('location'), case.get('location'))
    profile = vet_user.get('vet_profile') or {}
    settings = _geo_settings()
    radius = float(profile.get('service_radius_km') or settings['default_vet_radius_km'])
    out['distance_km'] = round(distance, 2) if distance is not None else None
    out['service_radius_km'] = radius
    out['within_service_area'] = distance is not None and distance <= radius
    out['geo_match'] = (
        'within_service_area' if out['within_service_area']
        else 'outside_service_area' if distance is not None
        else 'location_unavailable'
    )
    return out


def _create_disease_event(case, review, vet_user):
    if not review.get('disease_confirmed'):
        return None
    disease = canonical_disease_label(review.get('confirmed_disease'))
    if not is_specific_disease_label(disease):
        raise ValueError('A specific confirmed disease name is required for geofencing')
    location = deepcopy(case.get('location'))
    if not location_is_usable(location):
        return None
    doc = {
        'case_id': str(case['_id']),
        'prediction_id': case.get('prediction_id'),
        'animal_id': case.get('animal_id'),
        'farmer_id': case.get('farmer_id'),
        'verified_by': str(vet_user['_id']),
        'confirmed_disease': disease,
        'canonical_disease': disease,
        'location': location,
        'verified_at': utcnow(),
        'source': 'veterinarian_verified_case',
    }
    try:
        r = db().disease_events.insert_one(doc)
        doc['_id'] = r.inserted_id
    except DuplicateKeyError:
        doc = db().disease_events.find_one({'case_id': str(case['_id'])})
    _notify_location_risk(doc)
    return doc


def _notify_location_risk(event):
    if not event or not location_is_usable(event.get('location')):
        return
    settings = _geo_settings()
    farmers = _nearby_docs(
        db().users,
        event['location'],
        settings['alert_radius_km'],
        {'role': 'farmer', 'status': 'active', 'location.usable_for_geo': True},
        limit=2000,
    )
    for farmer in farmers:
        distance = _distance_km(farmer.get('location'), event['location'])
        if distance is None or distance > float(settings['alert_radius_km']):
            continue
        event_id = str(event['_id'])
        farmer_id = str(farmer['_id'])
        if db().alerts.find_one({'user_id': farmer_id, 'kind': 'location_risk', 'geo_event_id': event_id}):
            continue
        is_origin_farmer = farmer_id == str(event.get('farmer_id'))
        farmer_risk = _local_geo_risk(farmer.get('location'))
        severity = farmer_risk.get('risk_level') if farmer_risk.get('risk_level') in {'MEDIUM', 'HIGH'} else 'MEDIUM'
        _create_alert(
            farmer_id,
            event.get('animal_id') if is_origin_farmer else None,
            event.get('prediction_id') if is_origin_farmer else None,
            severity,
            'Verified disease activity nearby',
            f"A veterinarian-confirmed {event['canonical_disease']} event was recorded about {distance:.1f} km from your saved location. Current operational proximity level: {severity}. Review local biosecurity and veterinary guidance.",
            kind='location_risk',
            extra={'geo_event_id': event_id, 'distance_km': round(distance, 2), 'canonical_disease': event['canonical_disease'], 'geo_risk_level': severity},
        )


def _user_by_id(user_id):
    user_oid = oid(user_id)
    return db().users.find_one({'_id': user_oid}) if user_oid else None


def owned_animal(uid, animal_id):
    aid = oid(animal_id)
    return db().animals.find_one({'_id': aid, 'user_id': uid}) if aid else None


def _animal_summary(animal_id):
    a = db().animals.find_one({'_id': oid(animal_id)})
    if not a:
        return None
    return serialize({k: a.get(k) for k in ('_id', 'name', 'tag_number', 'species', 'breed', 'gender', 'weight', 'status')})


def _case_summary(case):
    out = serialize(case)
    loc = case.get('location')
    out.pop('location', None)
    out['location_available'] = location_is_usable(loc)
    out['animal'] = _animal_summary(case.get('animal_id'))
    farmer = _user_by_id(case.get('farmer_id'))
    out['farmer'] = public_user(farmer) if farmer else None
    if case.get('assigned_vet_id'):
        vet = _user_by_id(case.get('assigned_vet_id'))
        out['assigned_vet'] = public_user(vet) if vet else None
    return out


def _create_alert(uid, animal_id, prediction_id, severity, title, message, kind='ai', extra=None):
    doc = {
        'user_id': uid,
        'animal_id': animal_id,
        'prediction_id': prediction_id,
        'severity': severity,
        'title': title,
        'message': message,
        'kind': kind,
        'status': 'New',
        'created_at': utcnow(),
    }
    if extra:
        doc.update(extra)
    try:
        r = db().alerts.insert_one(doc)
        doc['_id'] = r.inserted_id
        return doc
    except DuplicateKeyError:
        if extra and extra.get('geo_event_id'):
            return db().alerts.find_one({'user_id': uid, 'kind': kind, 'geo_event_id': extra['geo_event_id']})
        raise


def _ensure_case(uid, animal_id, prediction_doc):
    prediction_id = str(prediction_doc['_id'])
    existing = db().cases.find_one({'prediction_id': prediction_id})
    if existing:
        return existing
    case = {
        'farmer_id': uid,
        'animal_id': animal_id,
        'prediction_id': prediction_id,
        'source_type': prediction_doc.get('type'),
        'severity': prediction_doc.get('risk_level', 'MEDIUM'),
        'suspected_label': prediction_doc.get('raw_prediction') or prediction_doc.get('prediction'),
        'ai_confidence': prediction_doc.get('confidence'),
        'status': 'Open',
        'assigned_vet_id': None,
        'location': deepcopy(prediction_doc.get('location')) if location_is_usable(prediction_doc.get('location')) else None,
        'created_at': utcnow(),
        'updated_at': utcnow(),
    }
    try:
        r = db().cases.insert_one(case)
        case['_id'] = r.inserted_id
        return case
    except DuplicateKeyError:
        return db().cases.find_one({'prediction_id': prediction_id})


def _image_prediction_identity(uid, animal_id, result):
    # Include the actual screening outcome so changed review/risk policies do not
    # silently reuse a different clinical decision-support result.
    return {
        'user_id': uid, 'animal_id': animal_id, 'type': 'image',
        'image_sha256': result['image_sha256'],
        'model_name': result['model_name'], 'model_version': result['model_version'],
        'prediction': result['prediction'], 'raw_prediction': result.get('raw_prediction'),
        'review_required': bool(result.get('review_required')),
        'review_reasons': result.get('review_reasons', []),
        'risk_level': risk_for(result),
    }


def _ensure_image_side_effects(doc):
    if doc['risk_level'] not in {'HIGH', 'MEDIUM'}:
        return
    uid, animal_id, pid = doc['user_id'], doc['animal_id'], str(doc['_id'])
    # Existing legacy alerts count too, including resolved alerts. A retry must
    # never reopen an alert or an already reviewed case.
    query = {'user_id': uid, 'animal_id': animal_id, 'prediction_id': pid, 'kind': 'ai'}
    if not db().alerts.find_one(query):
        risk = doc['risk_level']
        label = doc.get('raw_prediction') or doc.get('prediction')
        review_text = ' Veterinary review is required.' if doc.get('review_required') else ''
        try:
            _create_alert(uid, animal_id, pid, risk, f'{risk.title()} AI health risk',
                          f"AI screening indicates {label} ({float(doc.get('confidence') or 0)*100:.1f}% model confidence).{review_text}",
                          extra={'phase4c_alert_key': pid})
        except DuplicateKeyError:
            if not db().alerts.find_one(query):
                raise
    _ensure_case(uid, animal_id, doc)


def _record_image_once(uid, animal_id, result, path):
    identity = _image_prediction_identity(uid, animal_id, result)
    key = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    # Prefer the newest matching historical record, without altering history.
    existing = db().predictions.find_one({'phase4c_image_key': key})
    if existing is None:
        existing = db().predictions.find_one(identity, sort=[('created_at', -1), ('_id', -1)])
    if existing is not None:
        path.unlink(missing_ok=True)
        _ensure_image_side_effects(existing)
        return existing, True
    doc = {'animal_id': animal_id, 'user_id': uid, 'type': 'image',
           'risk_level': risk_for(result), 'created_at': utcnow(), **result,
           'image_file': path.name, 'phase4c_image_key': key}
    snapshot = _location_snapshot(uid)
    if snapshot:
        doc['location'] = snapshot
    try:
        doc['_id'] = db().predictions.insert_one(doc).inserted_id
    except DuplicateKeyError:
        winner = db().predictions.find_one({'phase4c_image_key': key})
        if winner is None:
            raise
        path.unlink(missing_ok=True)
        _ensure_image_side_effects(winner)
        return winner, True
    _ensure_image_side_effects(doc)
    return doc, False


def _record_prediction(uid, animal_id, prediction_type, result, inputs=None, image_path=None):
    risk = risk_for(result)
    doc = {
        'animal_id': animal_id,
        'user_id': uid,
        'type': prediction_type,
        'risk_level': risk,
        'created_at': utcnow(),
        **result,
    }
    snapshot = _location_snapshot(uid)
    if snapshot:
        doc['location'] = snapshot
    if inputs is not None:
        doc['inputs'] = inputs
    if image_path is not None:
        doc['image_file'] = Path(image_path).name
    r = db().predictions.insert_one(doc)
    doc['_id'] = r.inserted_id

    if risk in {'HIGH', 'MEDIUM'}:
        label = result.get('raw_prediction') or result.get('prediction')
        review_text = ' Veterinary review is required.' if result.get('review_required') else ''
        _create_alert(
            uid,
            animal_id,
            str(r.inserted_id),
            risk,
            f'{risk.title()} AI health risk',
            f"AI screening indicates {label} ({float(result.get('confidence') or 0)*100:.1f}% model confidence).{review_text}",
        )
        _ensure_case(uid, animal_id, doc)
    return doc


@api.get('/health')
def health():
    return jsonify({'status': 'ok', 'service': 'FarmGuardAI API', 'phase1': 'implemented', 'phase2': 'implemented', 'phase3': 'implemented'})


@api.post('/auth/register')
def register():
    p = request.get_json(silent=True) or {}
    missing = require_fields(p, ['name', 'email', 'password'])
    if missing:
        return jsonify({'error': 'Missing fields', 'fields': missing}), 400
    if len(str(p['password'])) < 8:
        return jsonify({'error': 'Password must be at least 8 characters'}), 400

    role = str(p.get('role') or 'farmer').strip().lower()
    if role not in {'farmer', 'veterinarian'}:
        return jsonify({'error': 'Public registration supports Farmer or Veterinarian only'}), 400
    email = str(p['email']).strip().lower()
    status = 'active' if role == 'farmer' else 'pending'
    doc = {
        'name': str(p['name']).strip(),
        'email': email,
        'password_hash': bcrypt.hashpw(str(p['password']).encode(), bcrypt.gensalt()),
        'role': role,
        'status': status,
        'created_at': utcnow(),
        'updated_at': utcnow(),
    }
    try:
        r = db().users.insert_one(doc)
    except DuplicateKeyError:
        return jsonify({'error': 'Email already registered'}), 409
    doc['_id'] = r.inserted_id
    if status != 'active':
        return jsonify({
            'user': public_user(doc),
            'requires_approval': True,
            'message': 'Veterinarian account created and is awaiting administrator approval.',
        }), 201
    token = create_access_token(identity=str(r.inserted_id))
    return jsonify({'access_token': token, 'user': public_user(doc)}), 201


@api.post('/auth/login')
def login():
    p = request.get_json(silent=True) or {}
    user = db().users.find_one({'email': str(p.get('email') or '').strip().lower()})
    if not user or not bcrypt.checkpw(str(p.get('password') or '').encode(), user['password_hash']):
        return jsonify({'error': 'Invalid credentials'}), 401
    status = str(user.get('status', 'active')).lower()
    if status == 'pending':
        return jsonify({'error': 'Veterinarian account is awaiting administrator approval'}), 403
    if status != 'active':
        return jsonify({'error': 'Account is disabled'}), 403
    token = create_access_token(identity=str(user['_id']))
    return jsonify({'access_token': token, 'user': public_user(user)})


@api.get('/auth/me')
@role_required('farmer', 'veterinarian', 'admin')
def me():
    return jsonify(public_user(g.current_user))


# ------------------------- Phase 3 real-world location -------------------------

@api.get('/location')
@role_required('farmer', 'veterinarian')
def get_my_location():
    user = _user_by_id(str(g.current_user['_id']))
    return jsonify({
        'location': serialize((user or {}).get('location')),
        'vet_profile': serialize((user or {}).get('vet_profile')) if user and user.get('role') == 'veterinarian' else None,
        'settings': _geo_settings(),
    })


@api.put('/location')
@role_required('farmer', 'veterinarian')
def save_my_location():
    p = request.get_json(silent=True) or {}
    settings = _geo_settings()
    try:
        loc = location_document(
            p.get('latitude'), p.get('longitude'),
            source=p.get('source'),
            accuracy_m=p.get('accuracy_m'),
            label=p.get('label') or '',
            consent=bool(p.get('consent')),
            confirmed_real_world=bool(p.get('confirmed_real_world')),
            max_browser_accuracy_m=settings['max_gps_accuracy_m'],
        )
    except ValueError as e:
        return jsonify({'error': str(e)}), 400

    update = {'location': loc, 'updated_at': utcnow()}
    if g.current_user.get('role') == 'veterinarian':
        profile = dict(g.current_user.get('vet_profile') or {})
        if 'service_radius_km' in p:
            try:
                radius = float(p['service_radius_km'])
            except (TypeError, ValueError):
                return jsonify({'error': 'service_radius_km must be a number'}), 400
            if radius <= 0 or radius > float(settings['max_vet_radius_km']):
                return jsonify({'error': f"service_radius_km must be > 0 and <= {settings['max_vet_radius_km']}"}), 400
            profile['service_radius_km'] = radius
        else:
            profile.setdefault('service_radius_km', settings['default_vet_radius_km'])
        profile['clinic_name'] = str(p.get('clinic_name', profile.get('clinic_name', '')) or '').strip()[:160]
        profile['contact_phone'] = str(p.get('contact_phone', profile.get('contact_phone', '')) or '').strip()[:60]
        requested_public = bool(p.get('public_location', profile.get('public_location', False)))
        if requested_public and not loc.get('usable_for_geo'):
            return jsonify({'error': 'Location quality is not sufficient to publish a veterinary service area'}), 400
        profile['public_location'] = requested_public
        update['vet_profile'] = profile

    db().users.update_one({'_id': g.current_user['_id']}, {'$set': update})
    user = _user_by_id(str(g.current_user['_id']))
    return jsonify({
        'location': serialize(user.get('location')),
        'vet_profile': serialize(user.get('vet_profile')) if user.get('role') == 'veterinarian' else None,
        'usable_for_geo': bool((user.get('location') or {}).get('usable_for_geo')),
    })


@api.delete('/location')
@role_required('farmer', 'veterinarian')
def delete_my_location():
    update = {'updated_at': utcnow()}
    if g.current_user.get('role') == 'veterinarian':
        profile = dict(g.current_user.get('vet_profile') or {})
        profile['public_location'] = False
        update['vet_profile'] = profile

    unset_fields = {'location': ''}
    if g.current_user.get('role') == 'farmer':
        # A farm geofence cannot remain active without its saved farm center.
        unset_fields['geofence'] = ''

    db().users.update_one(
        {'_id': g.current_user['_id']},
        {'$unset': unset_fields, '$set': update},
    )
    return jsonify({'ok': True})


# ------------------------- Live farm geofencing -------------------------


@api.get('/geofence')
@role_required('farmer')
def get_my_geofence():
    user = _user_by_id(str(g.current_user['_id']))
    return jsonify({
        'geofence': serialize(deepcopy((user or {}).get('geofence'))),
    })


@api.put('/geofence')
@role_required('farmer')
def save_my_geofence():
    uid = str(g.current_user['_id'])
    user = _user_by_id(uid)
    location = (user or {}).get('location')

    if not location_is_usable(location):
        return jsonify({
            'error': 'Save a usable real-world farm location before creating a geofence'
        }), 400

    p = request.get_json(silent=True) or {}

    try:
        radius_m = float(p.get('radius_m', 100))
        hysteresis_m = float(p.get('hysteresis_m', 10))
        max_accuracy_m = float(p.get('max_accuracy_m', 30))
        required_confirmations = int(p.get('required_confirmations', 3))
    except (TypeError, ValueError):
        return jsonify({
            'error': 'Invalid geofence configuration values'
        }), 400

    if radius_m < 10 or radius_m > 10000:
        return jsonify({
            'error': 'radius_m must be between 10 and 10000 metres'
        }), 400

    if hysteresis_m < 0 or hysteresis_m >= radius_m:
        return jsonify({
            'error': 'hysteresis_m must be >= 0 and smaller than radius_m'
        }), 400

    if max_accuracy_m < 5 or max_accuracy_m > 250:
        return jsonify({
            'error': 'max_accuracy_m must be between 5 and 250 metres'
        }), 400

    if required_confirmations < 1 or required_confirmations > 10:
        return jsonify({
            'error': 'required_confirmations must be between 1 and 10'
        }), 400

    now = utcnow()
    previous = (user or {}).get('geofence') or {}

    geofence = {
        'enabled': bool(p.get('enabled', True)),
        # Snapshot the current saved farm location. Live GPS updates never move
        # this center; the farmer must explicitly reconfigure the fence.
        'center': deepcopy(location['point']),
        'center_label': location.get('label') or 'Farm location',
        'center_source': location.get('source'),
        'center_accuracy_m': location.get('accuracy_m'),
        'radius_m': radius_m,
        'hysteresis_m': hysteresis_m,
        'max_accuracy_m': max_accuracy_m,
        'required_confirmations': required_confirmations,
        'state': 'unknown',
        'pending_state': None,
        'pending_count': 0,
        'last_distance_m': None,
        'last_accuracy_m': None,
        'last_checked_at': None,
        'created_at': previous.get('created_at') or now,
        'updated_at': now,
    }

    db().users.update_one(
        {'_id': g.current_user['_id']},
        {
            '$set': {
                'geofence': geofence,
                'updated_at': now,
            }
        },
    )

    return jsonify({
        'geofence': serialize(geofence),
        'message': 'Farm geofence configured from the saved real-world farm location.',
    })


@api.post('/geofence/position')
@role_required('farmer')
def process_geofence_position():
    uid = str(g.current_user['_id'])
    user = _user_by_id(uid)
    geofence = deepcopy((user or {}).get('geofence') or {})

    if not geofence:
        return jsonify({
            'error': 'Configure a farm geofence first'
        }), 400

    if not geofence.get('enabled'):
        return jsonify({
            'error': 'Farm geofence is disabled'
        }), 400

    center = geofence.get('center') or {}
    coordinates = center.get('coordinates')

    if (
        center.get('type') != 'Point'
        or not isinstance(coordinates, (list, tuple))
        or len(coordinates) != 2
    ):
        return jsonify({
            'error': 'Stored geofence center is invalid'
        }), 400

    p = request.get_json(silent=True) or {}

    if not bool(p.get('consent')):
        return jsonify({
            'error': 'Location consent is required for live geofence tracking'
        }), 400

    try:
        latitude, longitude = validate_coordinates(
            p.get('latitude'),
            p.get('longitude'),
        )
        accuracy_m = validate_accuracy(p.get('accuracy_m'))
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    if accuracy_m is None:
        return jsonify({
            'error': 'Live geofence tracking requires device accuracy_m'
        }), 400

    max_accuracy_m = float(geofence.get('max_accuracy_m', 30))

    # Poor GPS readings must never change the current or pending geofence state.
    if accuracy_m > max_accuracy_m:
        return jsonify({
            'accepted': False,
            'reason': 'Location accuracy is too low for geofence evaluation.',
            'accuracy_m': round(accuracy_m, 2),
            'required_accuracy_m': max_accuracy_m,
            'state': geofence.get('state', 'unknown'),
            'pending_state': geofence.get('pending_state'),
            'pending_count': int(geofence.get('pending_count', 0)),
        })

    center_longitude = coordinates[0]
    center_latitude = coordinates[1]

    try:
        distance_m = haversine_km(
            center_latitude,
            center_longitude,
            latitude,
            longitude,
        ) * 1000.0
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400

    radius_m = float(geofence.get('radius_m', 100))
    hysteresis_m = float(geofence.get('hysteresis_m', 10))
    required = int(geofence.get('required_confirmations', 3))

    current_state = str(geofence.get('state') or 'unknown').lower()
    if current_state not in {'unknown', 'inside', 'outside'}:
        current_state = 'unknown'

    # Hysteresis prevents GPS jitter around the exact fence boundary.
    #
    # Example: 100 m radius + 10 m hysteresis
    # INSIDE  -> must exceed 110 m to become an OUTSIDE candidate.
    # OUTSIDE -> must go below 90 m to become an INSIDE candidate.
    if current_state == 'inside':
        candidate_state = (
            'outside'
            if distance_m > radius_m + hysteresis_m
            else 'inside'
        )
    elif current_state == 'outside':
        candidate_state = (
            'inside'
            if distance_m < max(0.0, radius_m - hysteresis_m)
            else 'outside'
        )
    else:
        candidate_state = (
            'inside'
            if distance_m <= radius_m
            else 'outside'
        )

    pending_state = geofence.get('pending_state')
    pending_count = int(geofence.get('pending_count', 0))

    transition = None
    initialized = False

    if current_state == 'unknown':
        if pending_state == candidate_state:
            pending_count += 1
        else:
            pending_state = candidate_state
            pending_count = 1

        if pending_count >= required:
            current_state = candidate_state
            pending_state = None
            pending_count = 0
            initialized = True

    elif candidate_state == current_state:
        pending_state = None
        pending_count = 0

    else:
        if pending_state == candidate_state:
            pending_count += 1
        else:
            pending_state = candidate_state
            pending_count = 1

        if pending_count >= required:
            previous_state = current_state
            current_state = candidate_state
            pending_state = None
            pending_count = 0

            if previous_state == 'inside' and current_state == 'outside':
                transition = 'exited'
            elif previous_state == 'outside' and current_state == 'inside':
                transition = 'entered'

    now = utcnow()

    # Privacy-by-design: do not persist the device's continuous coordinate trail.
    # Only the calculated distance/accuracy and confirmed transition events remain.
    geofence['state'] = current_state
    geofence['pending_state'] = pending_state
    geofence['pending_count'] = pending_count
    geofence['last_distance_m'] = round(distance_m, 2)
    geofence['last_accuracy_m'] = round(accuracy_m, 2)
    geofence['last_checked_at'] = now
    geofence['updated_at'] = now

    event_doc = None

    if transition:
        event_doc = {
            'user_id': uid,
            'event_type': transition,
            'distance_m': round(distance_m, 2),
            'accuracy_m': round(accuracy_m, 2),
            'radius_m': radius_m,
            'hysteresis_m': hysteresis_m,
            'center_label': geofence.get('center_label') or 'Farm location',
            'created_at': now,
        }

        result = db().geofence_events.insert_one(event_doc)
        event_doc['_id'] = result.inserted_id

        if transition == 'exited':
            _create_alert(
                uid,
                None,
                None,
                'MEDIUM',
                'Farm geofence exit detected',
                (
                    f"The tracked device was confirmed outside the "
                    f"{radius_m:.0f} m farm geofence at approximately "
                    f"{distance_m:.0f} m from the saved farm center."
                ),
                kind='geofence_exit',
                extra={
                    'geofence_event_id': str(result.inserted_id),
                    'distance_m': round(distance_m, 2),
                    'radius_m': radius_m,
                },
            )

    db().users.update_one(
        {'_id': g.current_user['_id']},
        {
            '$set': {
                'geofence': geofence,
                'updated_at': now,
            }
        },
    )

    return jsonify({
        'accepted': True,
        'state': current_state,
        'candidate_state': candidate_state,
        'pending_state': pending_state,
        'pending_count': pending_count,
        'required_confirmations': required,
        'distance_m': round(distance_m, 2),
        'accuracy_m': round(accuracy_m, 2),
        'radius_m': radius_m,
        'hysteresis_m': hysteresis_m,
        'initialized': initialized,
        'transition': transition,
        'event': serialize(event_doc) if event_doc else None,
    })


@api.get('/geofence/events')
@role_required('farmer')
def list_my_geofence_events():
    uid = str(g.current_user['_id'])

    events = list(
        db().geofence_events
        .find({'user_id': uid})
        .sort('created_at', -1)
        .limit(100)
    )

    return jsonify([serialize(event) for event in events])


@api.get('/nearby-vets')
@role_required('farmer')
def nearby_vets():
    user = _user_by_id(str(g.current_user['_id']))
    loc = (user or {}).get('location')
    if not location_is_usable(loc):
        return jsonify({'error': 'Save a usable real-world farm location before searching for nearby veterinarians'}), 400
    return jsonify({'vets': _nearby_vets_for_location(loc), 'origin_accuracy_m': loc.get('accuracy_m')})


@api.get('/external-vets')
@role_required('farmer')
def external_vets():
    user = _user_by_id(str(g.current_user['_id']))
    loc = (user or {}).get('location')
    if not location_is_usable(loc):
        return jsonify({'error': 'Save a usable real-world farm location before searching external veterinary listings'}), 400

    coords = loc['point']['coordinates']
    latitude, longitude = coords[1], coords[0]
    maps_search_url = google_maps_search_url(latitude, longitude)
    settings = _geo_settings()
    try:
        radius = float(request.args.get("radius_km", settings["external_vet_search_radius_km"]))
        if not 0.2 <= radius <= 50:
            raise ValueError()
    except (ValueError, TypeError):
        return jsonify({"error": "Search radius must be between 0.2 and 50 km"}), 400

    if current_app.config.get('EXTERNAL_VET_PROVIDER', 'osm_overpass') != 'osm_overpass':
        return jsonify({
            'enabled': False,
            'source': 'external',
            'vets': [],
            'google_maps_search_url': maps_search_url,
            'message': 'No supported external veterinary discovery provider is configured.',
        })

    try:
        vets, provider_url = search_nearby_veterinarians(
            latitude=latitude,
            longitude=longitude,
            radius_km=radius,
            max_results=settings['external_vet_max_results'],
            overpass_urls=current_app.config.get('OVERPASS_API_URLS', ''),
            timeout_seconds=current_app.config.get('OVERPASS_TIMEOUT_SECONDS', 12),
            cache_ttl_seconds=current_app.config.get('OVERPASS_CACHE_TTL_SECONDS', 300),
            user_agent=current_app.config.get('OVERPASS_USER_AGENT', 'FarmGuardAI/1.0 veterinary-discovery'),
        )
    except ExternalVetDiscoveryError as exc:
        return jsonify({
            'enabled': True,
            'source': 'openstreetmap',
            'vets': [],
            'google_maps_search_url': maps_search_url,
            'error': str(exc),
        }), 502

    return jsonify({
        'enabled': True,
        'source': 'openstreetmap',
        'provider': 'OpenStreetMap / Geofabrik (local directory)',
        'provider_endpoint': None,
        'search_radius_km': radius,
        'stale': provider_url == 'stale_cache',
        'vets': vets,
        'google_maps_search_url': maps_search_url,
        'attribution': '© OpenStreetMap contributors',
        'attribution_url': 'https://www.openstreetmap.org/copyright',
        'disclaimer': 'External map listings are public suggestions, not FarmGuardAI-approved veterinarians. Verify cattle/buffalo expertise and current availability before relying on a listing.',
    })


@api.get('/government-veterinary-contacts')
@role_required('farmer')
def government_veterinary_contacts():
    import json
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / 'geo_data' / 'government_veterinary_contacts.json'
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(payload['facilities'], list):
            raise ValueError('Invalid directory')
    except (OSError, ValueError, KeyError, TypeError):
        return jsonify({'error': 'Government contact directory unavailable'}), 503
    return jsonify(payload)


@api.get('/geo/local-risk')
@role_required('farmer')
def local_geo_risk():
    user = _user_by_id(str(g.current_user['_id']))
    return jsonify(_local_geo_risk((user or {}).get('location')))


# ------------------------- Farmer workflows -------------------------

@api.get('/animals')
@role_required('farmer')
def list_animals():
    uid = str(g.current_user['_id'])
    q = str(request.args.get('q') or '').strip()
    f = {'user_id': uid}
    if q:
        f['$or'] = [
            {'name': {'$regex': q, '$options': 'i'}},
            {'tag_number': {'$regex': q, '$options': 'i'}},
            {'breed': {'$regex': q, '$options': 'i'}},
        ]
    return jsonify([serialize(x) for x in db().animals.find(f).sort('created_at', -1)])


@api.post('/animals')
@role_required('farmer')
def create_animal():
    uid = str(g.current_user['_id'])
    p = request.get_json(silent=True) or {}
    missing = require_fields(p, ['name', 'tag_number', 'species', 'breed', 'gender'])
    if missing:
        return jsonify({'error': 'Missing fields', 'fields': missing}), 400
    raw_species = str(p.get('species') or '').strip().lower()
    if raw_species in ('cow', 'cattle', 'bovine'):
        species = 'Cattle'
    elif raw_species in ('buffalo', 'water buffalo'):
        species = 'Buffalo'
    else:
        return jsonify({'error': 'FarmGuardAI supports only Cattle and Buffalo'}), 400

    doc = {k: p.get(k) for k in ['name', 'tag_number', 'breed', 'gender', 'date_of_birth', 'weight', 'status', 'notes']}
    doc['species'] = species
    doc.update({'user_id': uid, 'status': doc.get('status') or 'Active', 'created_at': utcnow(), 'updated_at': utcnow()})
    try:
        r = db().animals.insert_one(doc)
    except DuplicateKeyError:
        return jsonify({'error': 'Tag number already exists'}), 409
    doc['_id'] = r.inserted_id
    return jsonify(serialize(doc)), 201


@api.get('/animals/<animal_id>')
@role_required('farmer')
def get_animal(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    out = serialize(a)
    out['health_records'] = [serialize(x) for x in db().health_records.find({'animal_id': str(a['_id'])}).sort('recorded_at', -1).limit(20)]
    out['predictions'] = [serialize(x) for x in db().predictions.find({'animal_id': str(a['_id'])}).sort('created_at', -1).limit(20)]
    return jsonify(out)


@api.put('/animals/<animal_id>')
@role_required('farmer')
def update_animal(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    p = request.get_json(silent=True) or {}
    allowed = ['name', 'breed', 'gender', 'date_of_birth', 'weight', 'status', 'notes']
    upd = {k: p[k] for k in allowed if k in p}
    upd['updated_at'] = utcnow()
    db().animals.update_one({'_id': a['_id']}, {'$set': upd})
    return jsonify({'ok': True})


@api.delete('/animals/<animal_id>')
@role_required('farmer')
def delete_animal(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    db().animals.delete_one({'_id': a['_id']})
    return jsonify({'ok': True})


@api.get('/animals/<animal_id>/health-records')
@role_required('farmer')
def list_health(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    return jsonify([serialize(x) for x in db().health_records.find({'animal_id': animal_id}).sort('recorded_at', -1)])


@api.post('/animals/<animal_id>/health-records')
@role_required('farmer')
def add_health(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    p = request.get_json(silent=True) or {}
    fields = [
        'temperature', 'heart_rate', 'respiration_rate', 'weight', 'appetite', 'activity',
        'milk_yield_change', 'water_intake', 'weight_change', 'body_condition', 'rumination',
        'symptoms', 'notes',
    ]
    doc = {k: p.get(k) for k in fields}
    doc.update({'animal_id': animal_id, 'user_id': uid, 'recorded_at': utcnow()})
    r = db().health_records.insert_one(doc)
    doc['_id'] = r.inserted_id
    return jsonify(serialize(doc)), 201


@api.post('/animals/<animal_id>/predict-health')
@role_required('farmer')
def run_prediction(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    p = request.get_json(silent=True) or {}
    required = [
        'Age', 'Temperature', 'Heart_Rate', 'Respiration_Rate', 'Appetite', 'Activity',
        'Milk_Yield_Change', 'Water_Intake', 'Weight_Change', 'Body_Condition', 'Rumination',
    ]
    missing = require_fields(p, required)
    if missing:
        return jsonify({'error': 'Missing Stage-1 health input fields', 'fields': missing}), 400
    p['Species'] = a.get('species')
    try:
        result = predict_health_screening(p)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        return jsonify({'error': str(e)}), 503

    # Stage 2 is gated and only becomes active when verified non-synthetic labelled
    # disease data/model metadata is installed. It is never silently substituted by
    # the old synthetic direct-disease classifier.
    result['stage2'] = (
        predict_disease_stage2(p)
        if result['prediction'] == 'Potentially Unhealthy'
        else {'enabled': False, 'reason': 'Stage-2 is not needed for a Healthy Stage-1 result.'}
    )
    doc = _record_prediction(uid, animal_id, 'health_screening', result, inputs=result.get('inputs_used', p))
    return jsonify(serialize(doc))


@api.post('/animals/<animal_id>/analyze-image')
@role_required('farmer')
def image_analysis(animal_id):
    uid = str(g.current_user['_id'])
    a = owned_animal(uid, animal_id)
    if not a:
        return jsonify({'error': 'Animal not found'}), 404
    f = request.files.get('image')
    if not f:
        return jsonify({'error': 'image is required'}), 400
    ext = Path(f.filename or '').suffix.lower()
    if ext not in ALLOWED_EXT:
        return jsonify({'error': 'Unsupported image format'}), 400

    Config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = Config.UPLOAD_DIR / f'{uuid.uuid4().hex}{ext}'
    try:
        f.save(path)
        from .imageguard_phase4 import analyze as guard_analyze
        guard = guard_analyze(path, max_bytes=Config.MAX_CONTENT_LENGTH, min_side=Config.VISION_MIN_SIDE)
        if guard.get('verdict') != 'accept':
            path.unlink(missing_ok=True)
            message = guard.get('error') or ' '.join(guard.get('warnings') or []) or 'Please upload a clearer single-animal photograph.'
            return jsonify({'error': message, 'image_guard': guard}), 400
        result = analyze_image(path)
        result['image_guard'] = guard
    except ValueError as e:
        path.unlink(missing_ok=True)
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        path.unlink(missing_ok=True)
        return jsonify({'error': str(e)}), 503

    # The current disease image dataset/model is cattle-trained. Keep buffalo in
    # project scope without pretending cross-species validation: buffalo visual
    # outputs are surfaced as review-required until a buffalo disease image set is
    # independently evaluated.
    if str(a.get('species', '')).lower() == 'buffalo':
        result['raw_prediction'] = result.get('raw_prediction') or result.get('prediction')
        result['prediction'] = 'Review Required'
        result['review_required'] = True
        reasons = list(result.get('review_reasons') or [])
        if 'buffalo_vision_model_not_independently_validated' not in reasons:
            reasons.append('buffalo_vision_model_not_independently_validated')
        result['review_reasons'] = reasons
        result['scope_note'] = 'Buffalo is supported by FarmGuardAI records and health screening, but this cattle-trained disease image model is not independently validated on buffalo disease images.'

    explanation = result.pop('gradcam', None)
    try:
        doc, reused = _record_image_once(uid, animal_id, result, path)
    except Exception:
        # A database acknowledgement may have been lost after insertion. Keep
        # the upload rather than risk deleting a file referenced by a record.
        current_app.logger.exception('Image persistence failed; retry same image safely')
        return jsonify({'error': 'Image result could not be fully saved. Retry the same image safely.'}), 503
    doc['duplicate_reused'] = reused
    # Guard and explanation reflect the current validated upload. Historical
    # predictions may predate ImageGuard or Grad-CAM.
    doc['image_guard'] = guard
    if explanation is not None:
        doc['gradcam'] = explanation  # response only; do not persist image bytes
    return jsonify(serialize(doc))


@api.get('/alerts')
@role_required('farmer')
def alerts():
    uid = str(g.current_user['_id'])
    status = request.args.get('status')
    f = {'user_id': uid}
    if status:
        f['status'] = status
    return jsonify([serialize(x) for x in db().alerts.find(f).sort('created_at', -1).limit(100)])


@api.patch('/alerts/<alert_id>')
@role_required('farmer')
def patch_alert(alert_id):
    uid = str(g.current_user['_id'])
    aid = oid(alert_id)
    status = (request.get_json(silent=True) or {}).get('status')
    if not aid:
        return jsonify({'error': 'Invalid alert id'}), 400
    if status not in ['New', 'Acknowledged', 'Resolved']:
        return jsonify({'error': 'Invalid status'}), 400
    r = db().alerts.update_one({'_id': aid, 'user_id': uid}, {'$set': {'status': status}})
    return jsonify({'ok': bool(r.matched_count)})


@api.get('/cases')
@role_required('farmer')
def farmer_cases():
    uid = str(g.current_user['_id'])
    return jsonify([_case_summary(x) for x in db().cases.find({'farmer_id': uid}).sort('created_at', -1).limit(100)])


@api.post('/predictions/<prediction_id>/request-vet-review')
@role_required('farmer')
def request_vet_review(prediction_id):
    uid = str(g.current_user['_id'])
    pred = db().predictions.find_one({'_id': oid(prediction_id), 'user_id': uid})
    if not pred:
        return jsonify({'error': 'Prediction not found'}), 404
    case = _ensure_case(uid, pred['animal_id'], pred)
    return jsonify(_case_summary(case)), 201


@api.get('/dashboard')
@role_required('farmer', 'veterinarian', 'admin')
def dashboard():
    role = g.current_user.get('role', 'farmer')
    uid = str(g.current_user['_id'])
    if role == 'farmer':
        total = db().animals.count_documents({'user_id': uid})
        alerts_new = db().alerts.count_documents({'user_id': uid, 'status': 'New'})
        high = db().alerts.count_documents({'user_id': uid, 'status': 'New', 'severity': 'HIGH'})
        open_cases = db().cases.count_documents({'farmer_id': uid, 'status': {'$ne': 'Resolved'}})
        recent_alerts = [serialize(x) for x in db().alerts.find({'user_id': uid}).sort('created_at', -1).limit(5)]
        current = _user_by_id(uid) or {}
        loc = current.get('location')
        geo = {
            'location_configured': location_is_usable(loc),
            'nearby_vets': len(_nearby_vets_for_location(loc, limit=20)) if location_is_usable(loc) else 0,
            'local_risk': _local_geo_risk(loc),
        }
        return jsonify({
            'role': role,
            'total_animals': total,
            'active_alerts': alerts_new,
            'high_risk_alerts': high,
            'open_vet_cases': open_cases,
            'recent_alerts': recent_alerts,
            'models': {'tabular': tabular_status(), 'vision': vision_status()},
            'geo': geo,
        })
    if role == 'veterinarian':
        current = _user_by_id(uid) or {}
        visible_open = []
        for case in db().cases.find({'status': {'$in': ['Open', 'In Review']}, '$or': [{'assigned_vet_id': None}, {'assigned_vet_id': uid}]}).limit(1000):
            if case.get('assigned_vet_id') == uid:
                visible_open.append(case)
                continue
            if location_is_usable(case.get('location')):
                profile = current.get('vet_profile') or {}
                summary = _vet_case_summary(case, current)
                if location_is_usable(current.get('location')) and profile.get('public_location') and summary['within_service_area']:
                    visible_open.append(case)
            else:
                visible_open.append(case)
        available = len(visible_open)
        assigned = db().cases.count_documents({'assigned_vet_id': uid, 'status': {'$ne': 'Resolved'}})
        reviewed = db().verified_labels.count_documents({'verified_by': uid})
        return jsonify({
            'role': role, 'available_cases': available, 'assigned_cases': assigned, 'verified_reviews': reviewed,
            'geo': {
                'location_configured': location_is_usable(current.get('location')),
                'public_location': bool((current.get('vet_profile') or {}).get('public_location')),
                'service_radius_km': (current.get('vet_profile') or {}).get('service_radius_km'),
            },
        })
    return jsonify({
        'role': role,
        'users': db().users.count_documents({}),
        'pending_vets': db().users.count_documents({'role': 'veterinarian', 'status': 'pending'}),
        'open_cases': db().cases.count_documents({'status': {'$ne': 'Resolved'}}),
        'active_alerts': db().alerts.count_documents({'status': 'New'}),
        'models': {'tabular': tabular_status(), 'vision': vision_status()},
        'geo': {
            'farmers_with_location': db().users.count_documents({'role': 'farmer', 'location.usable_for_geo': True}),
            'published_vets': db().users.count_documents({'role': 'veterinarian', 'status': 'active', 'vet_profile.public_location': True, 'location.usable_for_geo': True}),
            'verified_disease_events': db().disease_events.count_documents({}),
        },
    })


@api.get('/reports/summary')
@role_required('farmer')
def report_summary():
    uid = str(g.current_user['_id'])
    pipeline = [
        {'$match': {'user_id': uid}},
        {'$group': {'_id': '$prediction', 'count': {'$sum': 1}}},
        {'$sort': {'count': -1}},
    ]
    predictions = [{'label': x['_id'], 'count': x['count']} for x in db().predictions.aggregate(pipeline)]
    severity = [
        {'label': x['_id'], 'count': x['count']}
        for x in db().alerts.aggregate([
            {'$match': {'user_id': uid}},
            {'$group': {'_id': '$severity', 'count': {'$sum': 1}}},
        ])
    ]
    return jsonify({'prediction_distribution': predictions, 'disease_distribution': predictions, 'alert_severity': severity, 'generated_at': utcnow().isoformat()})


@api.get('/reports/pdf')
@role_required('farmer')
def report_pdf():
    uid = str(g.current_user['_id'])
    farmer = _user_by_id(uid) or g.current_user

    animals = list(db().animals.find({'user_id': uid}).sort('created_at', -1))
    animal_names = {str(a['_id']): a.get('name') or a.get('tag_number') or 'Animal' for a in animals}
    predictions = list(db().predictions.find({'user_id': uid}).sort('created_at', -1).limit(50))
    alerts = list(db().alerts.find({'user_id': uid}).sort('created_at', -1).limit(50))
    cases = list(db().cases.find({'farmer_id': uid}).sort('created_at', -1).limit(50))

    pred_pipeline = [
        {'$match': {'user_id': uid}},
        {'$group': {'_id': '$prediction', 'count': {'$sum': 1}}},
        {'$sort': {'count': -1}},
    ]
    pred_dist = [{'label': x['_id'], 'count': x['count']} for x in db().predictions.aggregate(pred_pipeline)]
    severity = [
        {'label': x['_id'], 'count': x['count']}
        for x in db().alerts.aggregate([
            {'$match': {'user_id': uid}},
            {'$group': {'_id': '$severity', 'count': {'$sum': 1}}},
        ])
    ]

    payload = {
        'generated_at': utcnow(),
        'farmer': {'name': farmer.get('name'), 'email': farmer.get('email')},
        'summary': {
            'total_animals': len(animals),
            'total_predictions': db().predictions.count_documents({'user_id': uid}),
            'total_alerts': db().alerts.count_documents({'user_id': uid}),
            'total_cases': db().cases.count_documents({'farmer_id': uid}),
        },
        'prediction_distribution': pred_dist,
        'alert_severity': severity,
        'animals': [serialize(a) for a in animals],
        'recent_predictions': [
            {
                'created_at': p.get('created_at'),
                'animal_name': animal_names.get(str(p.get('animal_id')), 'Unknown animal'),
                'type': p.get('type'),
                'prediction': p.get('prediction'),
                'risk_level': p.get('risk_level'),
                'confidence': p.get('confidence'),
            }
            for p in predictions
        ],
        'recent_alerts': [
            {
                'created_at': a.get('created_at'),
                'severity': a.get('severity'),
                'title': a.get('title'),
                'status': a.get('status'),
            }
            for a in alerts
        ],
        'recent_cases': [
            {
                'created_at': c.get('created_at'),
                'animal_name': animal_names.get(str(c.get('animal_id')), 'Unknown animal'),
                'suspected_label': c.get('suspected_label'),
                'severity': c.get('severity'),
                'status': c.get('status'),
            }
            for c in cases
        ],
    }

    pdf_bytes = build_farmer_report_pdf(payload)
    stamp = utcnow().strftime('%Y%m%d_%H%M%S')
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f'FarmGuardAI_Health_Report_{stamp}.pdf',
        max_age=0,
    )


# ------------------------- Veterinarian workflows -------------------------

@api.get('/vet/cases')
@role_required('veterinarian')
def vet_cases():
    uid = str(g.current_user['_id'])
    vet_user = _user_by_id(uid) or g.current_user
    status = request.args.get('status')
    nearby_only = str(request.args.get('nearby_only') or '').lower() in {'1', 'true', 'yes'}
    query = {'$or': [{'assigned_vet_id': None}, {'assigned_vet_id': uid}]}
    if status:
        query['status'] = status
    else:
        query['status'] = {'$in': ['Open', 'In Review', 'Resolved']}
    cases = list(db().cases.find(query).sort('created_at', -1).limit(500))
    output = []
    for case in cases:
        summary = _vet_case_summary(case, vet_user)
        if case.get('assigned_vet_id') == uid:
            output.append(summary)
            continue
        # Geo-located unassigned cases are visible only inside the vet's published
        # service radius. Legacy/locationless cases remain visible but clearly marked.
        if case.get('location') and location_is_usable(case.get('location')):
            profile = vet_user.get('vet_profile') or {}
            if not location_is_usable(vet_user.get('location')) or not profile.get('public_location'):
                continue
            if not summary['within_service_area']:
                continue
        elif nearby_only:
            continue
        output.append(summary)
    return jsonify(output[:200])


@api.post('/vet/cases/<case_id>/claim')
@role_required('veterinarian')
def claim_case(case_id):
    uid = str(g.current_user['_id'])
    cid = oid(case_id)
    if not cid:
        return jsonify({'error': 'Invalid case id'}), 400
    case = db().cases.find_one({'_id': cid})
    if not case:
        return jsonify({'error': 'Case not found'}), 404
    if case.get('assigned_vet_id') not in (None, uid):
        return jsonify({'error': 'Case is already assigned to another veterinarian'}), 409
    vet_user = _user_by_id(uid) or g.current_user
    if location_is_usable(case.get('location')):
        profile = vet_user.get('vet_profile') or {}
        if not location_is_usable(vet_user.get('location')) or not profile.get('public_location'):
            return jsonify({'error': 'Publish a usable veterinary service location before claiming a geo-located case'}), 403
        summary = _vet_case_summary(case, vet_user)
        if not summary['within_service_area']:
            return jsonify({'error': 'This case is outside your configured service radius', 'distance_km': summary['distance_km'], 'service_radius_km': summary['service_radius_km']}), 403
    db().cases.update_one({'_id': cid}, {'$set': {'assigned_vet_id': uid, 'status': 'In Review', 'updated_at': utcnow()}})
    return jsonify(_vet_case_summary(db().cases.find_one({'_id': cid}), vet_user))


@api.post('/vet/cases/<case_id>/review')
@role_required('veterinarian')
def review_case(case_id):
    uid = str(g.current_user['_id'])
    cid = oid(case_id)
    p = request.get_json(silent=True) or {}
    if not cid:
        return jsonify({'error': 'Invalid case id'}), 400
    missing = require_fields(p, ['verified_label', 'recommendation'])
    if missing:
        return jsonify({'error': 'Missing review fields', 'fields': missing}), 400
    case = db().cases.find_one({'_id': cid})
    if not case:
        return jsonify({'error': 'Case not found'}), 404
    if case.get('assigned_vet_id') not in (None, uid):
        return jsonify({'error': 'Case is assigned to another veterinarian'}), 409

    disease_confirmed = bool(p.get('disease_confirmed'))
    confirmed_disease = canonical_disease_label(p.get('confirmed_disease')) if disease_confirmed else ''
    if disease_confirmed and not is_specific_disease_label(confirmed_disease):
        return jsonify({'error': 'Enter a specific confirmed disease before creating a geographic disease event'}), 400

    review = {
        'prediction_id': case.get('prediction_id'),
        'animal_id': case.get('animal_id'),
        'farmer_id': case.get('farmer_id'),
        'source_type': case.get('source_type'),
        'verified_by': uid,
        'verified_label': str(p['verified_label']).strip(),
        'diagnosis': str(p.get('diagnosis') or '').strip(),
        'recommendation': str(p['recommendation']).strip(),
        'notes': str(p.get('notes') or '').strip(),
        'disease_confirmed': disease_confirmed,
        'confirmed_disease': confirmed_disease,
        'created_at': utcnow(),
    }
    vet_user = _user_by_id(uid) or g.current_user
    try:
        event = _create_disease_event(case, review, vet_user)
    except ValueError as e:
        return jsonify({'error': str(e)}), 400
    review['geo_event_created'] = bool(event)
    if disease_confirmed and not event:
        review['geo_event_note'] = 'Disease was verified, but this case had no usable location snapshot so no geofence event was created.'

    db().verified_labels.update_one(
        {'prediction_id': review['prediction_id']},
        {'$set': review},
        upsert=True,
    )
    db().cases.update_one(
        {'_id': cid},
        {'$set': {
            'assigned_vet_id': uid,
            'status': 'Resolved',
            'review': review,
            'updated_at': utcnow(),
            'resolved_at': utcnow(),
        }},
    )
    if case.get('prediction_id'):
        db().predictions.update_one(
            {'_id': oid(case['prediction_id'])},
            {'$set': {
                'verification': {
                    'status': 'verified',
                    'verified_label': review['verified_label'],
                    'verified_by': uid,
                    'verified_at': utcnow(),
                    'disease_confirmed': disease_confirmed,
                    'confirmed_disease': confirmed_disease,
                }
            }},
        )
    _create_alert(
        case['farmer_id'],
        case['animal_id'],
        case.get('prediction_id'),
        'LOW',
        'Veterinary review completed',
        f"A veterinarian reviewed the case. Verified label: {review['verified_label']}. Recommendation: {review['recommendation']}",
        kind='vet_review',
    )
    return jsonify(_case_summary(db().cases.find_one({'_id': cid})))


@api.get('/vet/verified-labels')
@role_required('veterinarian')
def vet_verified_labels():
    uid = str(g.current_user['_id'])
    return jsonify([serialize(x) for x in db().verified_labels.find({'verified_by': uid}).sort('created_at', -1).limit(200)])


# ------------------------- Administrator workflows -------------------------

@api.get('/admin/users')
@role_required('admin')
def admin_users():
    role = request.args.get('role')
    status = request.args.get('status')
    query = {}
    if role:
        query['role'] = role
    if status:
        query['status'] = status
    return jsonify([public_user(x) for x in db().users.find(query).sort('created_at', -1).limit(500)])


@api.patch('/admin/users/<user_id>')
@role_required('admin')
def admin_update_user(user_id):
    target = _user_by_id(user_id)
    if not target:
        return jsonify({'error': 'User not found'}), 404
    p = request.get_json(silent=True) or {}
    update = {}
    if 'role' in p:
        role = str(p['role']).lower()
        if role not in VALID_USER_ROLES:
            return jsonify({'error': 'Invalid role'}), 400
        update['role'] = role
    if 'status' in p:
        status = str(p['status']).lower()
        if status not in VALID_USER_STATUSES:
            return jsonify({'error': 'Invalid status'}), 400
        update['status'] = status
    if not update:
        return jsonify({'error': 'No supported fields supplied'}), 400
    update['updated_at'] = utcnow()
    db().users.update_one({'_id': target['_id']}, {'$set': update})
    return jsonify(public_user(db().users.find_one({'_id': target['_id']})))


@api.get('/admin/cases')
@role_required('admin')
def admin_cases():
    status = request.args.get('status')
    query = {'status': status} if status else {}
    return jsonify([_case_summary(x) for x in db().cases.find(query).sort('created_at', -1).limit(500)])


@api.get('/admin/alerts')
@role_required('admin')
def admin_alerts():
    return jsonify([serialize(x) for x in db().alerts.find({}).sort('created_at', -1).limit(500)])


@api.get('/admin/verified-labels')
@role_required('admin')
def admin_verified_labels():
    return jsonify([serialize(x) for x in db().verified_labels.find({}).sort('created_at', -1).limit(500)])


@api.get('/admin/models')
@role_required('admin')
def admin_models():
    return jsonify({
        'stage1_health': tabular_status(),
        'vision': vision_status(),
        'stage2_disease': disease_stage2_status(),
    })


@api.get('/admin/geo/overview')
@role_required('admin')
def admin_geo_overview():
    events = [serialize(x) for x in db().disease_events.find({}).sort('verified_at', -1).limit(200)]
    return jsonify({
        'settings': _geo_settings(),
        'farmers_with_usable_location': db().users.count_documents({'role': 'farmer', 'location.usable_for_geo': True}),
        'vets_with_usable_location': db().users.count_documents({'role': 'veterinarian', 'status': 'active', 'location.usable_for_geo': True}),
        'published_vets': db().users.count_documents({'role': 'veterinarian', 'status': 'active', 'location.usable_for_geo': True, 'vet_profile.public_location': True}),
        'verified_disease_events': db().disease_events.count_documents({}),
        'recent_events': events,
        'privacy_note': 'Precise user coordinates are restricted to the owner and authorized administrator geo oversight. Nearby-vet responses expose distance rather than exact vet coordinates.',
    })


@api.get('/admin/geo/settings')
@role_required('admin')
def admin_geo_settings():
    return jsonify(_geo_settings())


@api.patch('/admin/geo/settings')
@role_required('admin')
def admin_update_geo_settings():
    p = request.get_json(silent=True) or {}
    current = _geo_settings()
    rules = {
        'max_gps_accuracy_m': (5.0, 5000.0, float),
        'default_vet_radius_km': (1.0, 1000.0, float),
        'max_vet_radius_km': (1.0, 2000.0, float),
        'risk_radius_km': (0.5, 500.0, float),
        'risk_window_days': (1, 3650, int),
        'risk_medium_count': (1, 10000, int),
        'risk_high_count': (2, 10000, int),
        'alert_radius_km': (0.5, 500.0, float),
        'external_vet_search_radius_km': (0.2, 50.0, float),
        'external_vet_max_results': (1, 50, int),
    }
    update = {}
    for key, (minimum, maximum, caster) in rules.items():
        if key not in p:
            continue
        try:
            value = caster(p[key])
        except (TypeError, ValueError):
            return jsonify({'error': f'{key} must be numeric'}), 400
        if value < minimum or value > maximum:
            return jsonify({'error': f'{key} must be between {minimum} and {maximum}'}), 400
        update[key] = value
    merged = {**current, **update}
    if float(merged['default_vet_radius_km']) > float(merged['max_vet_radius_km']):
        return jsonify({'error': 'default_vet_radius_km cannot exceed max_vet_radius_km'}), 400
    if int(merged['risk_high_count']) <= int(merged['risk_medium_count']):
        return jsonify({'error': 'risk_high_count must be greater than risk_medium_count'}), 400
    update['updated_at'] = utcnow()
    update['updated_by'] = str(g.current_user['_id'])
    db().system_settings.update_one({'_id': GEO_SETTINGS_ID}, {'$set': update}, upsert=True)
    return jsonify(_geo_settings())


@api.get('/model-status')
def model_status():
    return jsonify({'tabular': tabular_status(), 'vision': vision_status(), 'stage2': disease_stage2_status()})
