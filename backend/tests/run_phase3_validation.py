"""Dependency-light Phase 3 validation.

This suite validates the real geospatial math/policy helpers and static backend/frontend
contracts without requiring Flask, MongoDB, a browser, or network access. Live GPS
permission and MongoDB 2dsphere behavior are covered by the included runtime acceptance
checklist/integration tests and must be executed on the deployment device.
"""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
sys.path.insert(0, str(ROOT))

from app.geo import (
    canonical_disease_label,
    haversine_km,
    is_specific_disease_label,
    location_document,
    location_is_usable,
    operational_risk_level,
    validate_coordinates,
)


def check(name, condition, details=''):
    if not condition:
        raise AssertionError(f'{name} FAILED: {details}')
    print(f'PASS  {name}' + (f' — {details}' if details else ''))


def expect_error(name, fn):
    try:
        fn()
    except ValueError as e:
        print(f'PASS  {name} — {e}')
        return
    raise AssertionError(f'{name} FAILED: expected ValueError')


def geo_math_and_location_policy():
    lat, lng = validate_coordinates(33.0, 73.0)
    check('Coordinate validation accepts legal values', (lat, lng) == (33.0, 73.0))
    expect_error('Latitude bounds enforced', lambda: validate_coordinates(91, 73))
    expect_error('Longitude bounds enforced', lambda: validate_coordinates(33, 181))

    same = haversine_km(33, 73, 33, 73)
    one_degree = haversine_km(0, 0, 1, 0)
    check('Haversine same-point distance', abs(same) < 1e-9, f'{same:.9f} km')
    check('Haversine real Earth-scale distance', 111.0 < one_degree < 111.3, f'{one_degree:.3f} km for 1° latitude')

    gps = location_document(33.0, 73.0, source='browser_geolocation', accuracy_m=18, consent=True, max_browser_accuracy_m=250)
    check('Browser GPS produces GeoJSON [lng,lat]', gps['point'] == {'type': 'Point', 'coordinates': [73.0, 33.0]}, str(gps['point']))
    check('Accurate browser location accepted for geo matching', location_is_usable(gps))

    poor = location_document(33.0, 73.0, source='browser_geolocation', accuracy_m=900, consent=True, max_browser_accuracy_m=250)
    check('Poor-accuracy browser location is stored but geo-gated', not poor['usable_for_geo'])
    expect_error('Browser location requires device accuracy', lambda: location_document(33, 73, source='browser_geolocation', consent=True))
    expect_error('Location requires consent', lambda: location_document(33, 73, source='browser_geolocation', accuracy_m=10, consent=False))
    expect_error('Manual coordinates require explicit real-world confirmation', lambda: location_document(33, 73, source='manual', consent=True, confirmed_real_world=False))
    manual = location_document(33, 73, source='manual', consent=True, confirmed_real_world=True)
    check('Confirmed manual real-world fallback is usable', location_is_usable(manual))


def disease_event_policy():
    check('LSD canonicalization', canonical_disease_label('lsd') == 'Lumpy Skin Disease')
    check('FMD canonicalization', canonical_disease_label('FMD') == 'Foot and Mouth Disease')
    check('IBK canonicalization', canonical_disease_label('ibk') == 'Infectious Bovine Keratoconjunctivitis')
    check('Specific disease accepted', is_specific_disease_label('Lumpy Skin Disease'))
    check('Generic Potentially Unhealthy rejected', not is_specific_disease_label('Potentially Unhealthy'))
    check('Generic Review Required rejected', not is_specific_disease_label('Review Required'))
    check('LOW geo risk with no verified events', operational_risk_level(0, medium_count=1, high_count=3) == 'LOW')
    check('MEDIUM geo risk threshold', operational_risk_level(1, medium_count=1, high_count=3) == 'MEDIUM')
    check('HIGH geo risk threshold', operational_risk_level(3, medium_count=1, high_count=3) == 'HIGH')


def static_contracts():
    routes = (ROOT / 'app' / 'routes.py').read_text()
    geo = (ROOT / 'app' / 'geo.py').read_text()
    db = (ROOT / 'app' / 'db.py').read_text()
    authz = (ROOT / 'app' / 'authz.py').read_text()
    cfg = (ROOT / 'app' / 'config.py').read_text()
    front = (PROJECT / 'frontend' / 'src' / 'App.tsx').read_text()
    compose = (PROJECT / 'docker-compose.yml').read_text()

    endpoints = [
        '/location', '/nearby-vets', '/external-vets', '/geo/local-risk',
        '/admin/geo/overview', '/admin/geo/settings',
    ]
    for endpoint in endpoints:
        check(f'Phase3 API contract {endpoint}', endpoint in routes)

    check('Health endpoint advertises Phase 3', "'phase3': 'implemented'" in routes)
    check('Prediction stores immutable location snapshot', "doc['location'] = snapshot" in routes)
    check('Case inherits prediction location snapshot', "'location': deepcopy(prediction_doc.get('location'))" in routes)
    check('Nearby-vet lookup uses Mongo geospatial near query', "'$near'" in routes and "'$geometry'" in routes)
    check('Displayed distance uses server-side Haversine helper', 'distance_between_points' in routes and 'haversine_km' in geo)
    check('Vet claim enforces service radius for geo-located cases', 'outside your configured service radius' in routes)
    check('Disease geofence requires veterinarian confirmation', "disease_confirmed" in routes and '_create_disease_event' in routes)
    check('Generic health labels cannot become disease geo events', 'is_specific_disease_label' in routes)
    check('Location-risk alerts are deduplicated per event/farmer', "'geo_event_id': event_id" in routes and "kind': 'location_risk'" in routes)
    check('Geo thresholds are administrator configurable', "admin_update_geo_settings" in routes)
    check('Geo defaults are environment configurable', 'GEO_RISK_RADIUS_KM' in cfg and 'GEO_MAX_GPS_ACCURACY_M' in cfg)
    check('Mongo users have 2dsphere location index', "('location.point', GEOSPHERE)" in db)
    check('Disease events have 2dsphere location index', '_db.disease_events.create_index' in db and 'GEOSPHERE' in db)
    check('Generic user payload strips precise coordinates', "data.pop('location', None)" in authz)

    check('Frontend uses real browser Geolocation API', 'navigator.geolocation.getCurrentPosition' in front)
    check('Frontend requests high accuracy with zero cache', 'enableHighAccuracy: true' in front and 'maximumAge: 0' in front)
    check('Farmer Location & Vets UI exists', 'Location & Vets' in front and 'FarmerLocation' in front)
    check('Vet Service Area UI exists', 'Service Area' in front and 'VetServiceArea' in front)
    check('Admin Geo Oversight UI exists', 'Geo Oversight' in front and 'AdminGeoOversight' in front)
    check('Manual location requires explicit confirmation in UI', 'confirmed_real_world' in front)
    check('Vet exact coordinates are not rendered in nearby-vet cards', 'v.location.point' not in front)
    check('Frontend source is mounted read-only for container validation', './frontend:/frontend:ro' in compose)
    check('External veterinary discovery is server-side', 'search_nearby_veterinarians' in routes and 'OVERPASS_API_URLS' in cfg)
    check('External vet search radius is deployment/admin configurable', 'OSM_VET_SEARCH_RADIUS_KM' in cfg and 'external_vet_search_radius_km' in routes)
    check('Frontend labels public map listings as external/unverified', 'not FarmGuardAI verified' in front and 'OpenStreetMap' in front)

    production_text = routes + geo + front
    for forbidden in ['Jhelum', 'Rawalpindi', 'Islamabad', 'Lahore', 'Karachi']:
        check(f'No production location hard-code: {forbidden}', forbidden not in production_text)


def main():
    print('FarmGuardAI — Phase 3 core validation')
    geo_math_and_location_policy()
    disease_event_policy()
    static_contracts()
    print('\nALL PHASE 3 CORE VALIDATION CHECKS PASSED')


if __name__ == '__main__':
    main()
