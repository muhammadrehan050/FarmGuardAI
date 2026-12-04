from functools import wraps
from flask import jsonify, g
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from .db import db
from .utils import oid, serialize

VALID_ROLES = {'farmer', 'veterinarian', 'admin'}
ACTIVE_STATUSES = {'active'}


def get_current_user():
    uid = get_jwt_identity()
    user_oid = oid(uid)
    return db().users.find_one({'_id': user_oid}) if user_oid else None


def role_required(*roles):
    allowed = set(roles)
    if not allowed.issubset(VALID_ROLES):
        raise ValueError(f'Invalid role in decorator: {allowed - VALID_ROLES}')

    def decorator(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            verify_jwt_in_request()
            user = get_current_user()
            if not user:
                return jsonify({'error': 'User account not found'}), 401
            if str(user.get('status', 'active')).lower() not in ACTIVE_STATUSES:
                return jsonify({'error': 'Account is not active'}), 403
            if user.get('role', 'farmer') not in allowed:
                return jsonify({'error': 'You do not have permission to access this resource'}), 403
            g.current_user = user
            return fn(*args, **kwargs)
        return wrapper
    return decorator


def public_user(user):
    if not user:
        return None
    data = serialize(user)
    data.pop('password_hash', None)
    # Precise coordinates are intentionally not exposed through generic user payloads.
    # Owners access their own location through /api/location; nearby-vet responses
    # expose distance/service metadata without revealing a vet's exact coordinates.
    data.pop('location', None)
    return data
