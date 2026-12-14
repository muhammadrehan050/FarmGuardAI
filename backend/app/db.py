import os
import bcrypt
from pymongo import MongoClient, ASCENDING, DESCENDING, GEOSPHERE
from .config import Config
from .utils import utcnow

_client = None
_db = None


def _ensure_system_admin(database):
    if not Config.ADMIN_EMAIL or not Config.ADMIN_PASSWORD:
        return
    password_hash = bcrypt.hashpw(Config.ADMIN_PASSWORD.encode(), bcrypt.gensalt())
    database.users.update_one(
        {'email': Config.ADMIN_EMAIL},
        {
            '$setOnInsert': {
                'email': Config.ADMIN_EMAIL,
                'created_at': utcnow(),
            },
            '$set': {
                'name': Config.ADMIN_NAME,
                'password_hash': password_hash,
                'role': 'admin',
                'status': 'active',
                'updated_at': utcnow(),
            },
        },
        upsert=True,
    )


def init_db(app):
    global _client, _db
    _client = MongoClient(app.config['MONGO_URI'])
    _db = _client.get_default_database()

    # Backward-compatible account migration before indexes/geo queries are used.
    _db.users.update_many({'role': {'$exists': False}}, {'$set': {'role': 'farmer'}})
    _db.users.update_many({'status': {'$exists': False}}, {'$set': {'status': 'active'}})

    # Backfill legacy latitude/longitude fields conservatively. Migrated records are
    # intentionally not trusted for geo matching until the owner re-confirms location.
    for user in _db.users.find({'location': {'$exists': False}, 'latitude': {'$exists': True}, 'longitude': {'$exists': True}}):
        try:
            lat, lng = float(user['latitude']), float(user['longitude'])
            if -90 <= lat <= 90 and -180 <= lng <= 180:
                _db.users.update_one({'_id': user['_id']}, {'$set': {'location': {
                    'point': {'type': 'Point', 'coordinates': [lng, lat]},
                    'source': 'legacy_migration', 'accuracy_m': None, 'label': '',
                    'consent': False, 'usable_for_geo': False, 'updated_at': utcnow(),
                }}})
        except (TypeError, ValueError):
            pass

    # Remove malformed GeoJSON points that would prevent 2dsphere index creation.
    for collection in (_db.users, _db.cases, _db.disease_events):
        for doc in collection.find({'location.point': {'$exists': True}}, {'location.point': 1}):
            point = ((doc.get('location') or {}).get('point') or {})
            coords = point.get('coordinates') if point.get('type') == 'Point' else None
            valid = isinstance(coords, list) and len(coords) == 2
            if valid:
                try:
                    lng, lat = float(coords[0]), float(coords[1])
                    valid = -180 <= lng <= 180 and -90 <= lat <= 90
                except (TypeError, ValueError):
                    valid = False
            if not valid:
                collection.update_one({'_id': doc['_id']}, {'$unset': {'location': ''}})

    _db.users.create_index([('email', ASCENDING)], unique=True)
    _db.users.create_index([('role', ASCENDING), ('status', ASCENDING)])
    _db.animals.create_index([('user_id', ASCENDING), ('tag_number', ASCENDING)], unique=True)
    _db.health_records.create_index([('animal_id', ASCENDING), ('recorded_at', DESCENDING)])
    _db.predictions.create_index([('animal_id', ASCENDING), ('created_at', DESCENDING)])
    _db.predictions.create_index([('user_id', ASCENDING), ('created_at', DESCENDING)])
    # Historical records have no Phase 4C keys and remain untouched.
    _db.predictions.create_index('phase4c_image_key', unique=True, sparse=True, name='phase4c_image_unique')
    _db.alerts.create_index('phase4c_alert_key', unique=True, sparse=True, name='phase4c_alert_unique')
    _db.alerts.create_index([('user_id', ASCENDING), ('created_at', DESCENDING)])
    _db.alerts.create_index(
        [('user_id', ASCENDING), ('kind', ASCENDING), ('geo_event_id', ASCENDING)],
        unique=True,
        partialFilterExpression={'geo_event_id': {'$exists': True}},
    )
    _db.cases.create_index([('farmer_id', ASCENDING), ('created_at', DESCENDING)])
    _db.cases.create_index([('assigned_vet_id', ASCENDING), ('status', ASCENDING), ('created_at', DESCENDING)])
    _db.cases.create_index([('prediction_id', ASCENDING)], unique=True, sparse=True)
    _db.verified_labels.create_index([('prediction_id', ASCENDING)], unique=True)
    _db.verified_labels.create_index([('verified_by', ASCENDING), ('created_at', DESCENDING)])

    # Production geospatial indexes. MongoDB's 2dsphere index provides scalable
    # candidate lookup; displayed distances are independently calculated server-side.
    _db.users.create_index([('location.point', GEOSPHERE)])
    _db.cases.create_index([('location.point', GEOSPHERE)])
    _db.disease_events.create_index([('location.point', GEOSPHERE)])
    _db.disease_events.create_index([('canonical_disease', ASCENDING), ('verified_at', DESCENDING)])
    _db.disease_events.create_index([('case_id', ASCENDING)], unique=True)

    _ensure_system_admin(_db)


def db():
    return _db
