"""Location/geofencing helpers for FarmGuardAI.

The functions in this module are dependency-light so they can be unit tested without
Flask or MongoDB. Coordinates follow GeoJSON order [longitude, latitude].
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import asin, cos, radians, sin, sqrt
from typing import Any

EARTH_RADIUS_KM = 6371.0088
GENERIC_NON_DISEASE_LABELS = {
    '', 'healthy', 'normal', 'potentially unhealthy', 'potentially_unhealthy',
    'review required', 'review_required', 'needs clinical examination',
    'unhealthy', 'unknown', 'inconclusive', 'not confirmed', 'not_confirmed',
}


def utcnow():
    return datetime.now(timezone.utc)


def _float(value: Any, field: str) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be a number')


def validate_coordinates(latitude: Any, longitude: Any) -> tuple[float, float]:
    lat = _float(latitude, 'latitude')
    lng = _float(longitude, 'longitude')
    if not -90 <= lat <= 90:
        raise ValueError('latitude must be between -90 and 90')
    if not -180 <= lng <= 180:
        raise ValueError('longitude must be between -180 and 180')
    return lat, lng


def validate_accuracy(value: Any | None) -> float | None:
    if value in (None, ''):
        return None
    accuracy = _float(value, 'accuracy_m')
    if accuracy < 0 or accuracy > 100000:
        raise ValueError('accuracy_m must be between 0 and 100000 metres')
    return accuracy


def geojson_point(latitude: Any, longitude: Any) -> dict:
    lat, lng = validate_coordinates(latitude, longitude)
    return {'type': 'Point', 'coordinates': [lng, lat]}


def location_document(
    latitude: Any,
    longitude: Any,
    *,
    source: str,
    accuracy_m: Any | None = None,
    label: str = '',
    consent: bool = True,
    max_browser_accuracy_m: float = 250.0,
    confirmed_real_world: bool = False,
    captured_at=None,
) -> dict:
    lat, lng = validate_coordinates(latitude, longitude)
    accuracy = validate_accuracy(accuracy_m)
    source = str(source or '').strip().lower()
    if source not in {'browser_geolocation', 'manual'}:
        raise ValueError('source must be browser_geolocation or manual')
    if not consent:
        raise ValueError('location consent is required before saving a location')
    if source == 'browser_geolocation' and accuracy is None:
        raise ValueError('browser geolocation requires accuracy_m from the device')
    if source == 'manual' and not confirmed_real_world:
        raise ValueError('manual coordinates must be explicitly confirmed as a real-world location')

    usable = bool(
        (source == 'manual' and confirmed_real_world)
        or (source == 'browser_geolocation' and accuracy is not None and accuracy <= float(max_browser_accuracy_m))
    )
    return {
        'point': {'type': 'Point', 'coordinates': [lng, lat]},
        'accuracy_m': accuracy,
        'source': source,
        'label': str(label or '').strip()[:160],
        'consent': True,
        'confirmed_real_world': bool(confirmed_real_world) if source == 'manual' else True,
        'usable_for_geo': usable,
        'captured_at': captured_at or utcnow(),
        'updated_at': utcnow(),
    }


def location_is_usable(location: dict | None) -> bool:
    if not isinstance(location, dict) or not location.get('usable_for_geo'):
        return False
    point = location.get('point') or {}
    coords = point.get('coordinates') if point.get('type') == 'Point' else None
    if not isinstance(coords, (list, tuple)) or len(coords) != 2:
        return False
    try:
        validate_coordinates(coords[1], coords[0])
    except ValueError:
        return False
    return True


def haversine_km(lat1: Any, lon1: Any, lat2: Any, lon2: Any) -> float:
    lat1, lon1 = validate_coordinates(lat1, lon1)
    lat2, lon2 = validate_coordinates(lat2, lon2)
    p1, p2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(p1) * cos(p2) * sin(dlambda / 2) ** 2
    return EARTH_RADIUS_KM * 2 * asin(sqrt(a))


def distance_between_points(point_a: dict, point_b: dict) -> float:
    a = point_a['coordinates']
    b = point_b['coordinates']
    return haversine_km(a[1], a[0], b[1], b[0])


def canonical_disease_label(label: Any) -> str:
    text = ' '.join(str(label or '').strip().split())
    aliases = {
        'lsd': 'Lumpy Skin Disease',
        'lumpy skin disease': 'Lumpy Skin Disease',
        'lumpy virus': 'Lumpy Skin Disease',
        'fmd': 'Foot and Mouth Disease',
        'foot and mouth': 'Foot and Mouth Disease',
        'foot and mouth disease': 'Foot and Mouth Disease',
        'ibk': 'Infectious Bovine Keratoconjunctivitis',
        'infectious bovine keratoconjunctivitis': 'Infectious Bovine Keratoconjunctivitis',
    }
    return aliases.get(text.lower(), text)


def is_specific_disease_label(label: Any) -> bool:
    canonical = canonical_disease_label(label)
    return bool(canonical) and canonical.lower().replace('-', ' ') not in GENERIC_NON_DISEASE_LABELS


def operational_risk_level(event_count: int, *, medium_count: int, high_count: int) -> str:
    event_count = int(event_count)
    medium_count = max(1, int(medium_count))
    high_count = max(medium_count + 1, int(high_count))
    if event_count >= high_count:
        return 'HIGH'
    if event_count >= medium_count:
        return 'MEDIUM'
    return 'LOW'
