"""Dependency-light validation for zero-billing OSM/Overpass vet discovery."""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
sys.path.insert(0, str(ROOT))

import app.external_vets as ev


def check(name, condition, details=''):
    if not condition:
        raise AssertionError(f'{name} FAILED: {details}')
    print(f'PASS  {name}' + (f' — {details}' if details else ''))


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload
    def __enter__(self): return self
    def __exit__(self, *args): return False
    def read(self): return json.dumps(self.payload).encode('utf-8')


def main():
    captured = {}

    def fake_urlopen(request, timeout=0):
        captured['url'] = request.full_url
        captured['headers'] = {k.lower(): v for k, v in request.header_items()}
        captured['body'] = request.data.decode('utf-8')
        captured['timeout'] = timeout
        return FakeResponse({
            'elements': [
                {
                    'type': 'node', 'id': 101,
                    'lat': 33.6000, 'lon': 73.3750,
                    'tags': {
                        'amenity': 'veterinary',
                        'name': 'Real World Veterinary Clinic',
                        'addr:housenumber': '12', 'addr:street': 'Farm Road',
                        'addr:city': 'Example City',
                        'phone': '+92-000-0000000',
                        'website': 'https://vet.example',
                        'opening_hours': 'Mo-Sa 09:00-18:00',
                    }
                },
                {
                    'type': 'way', 'id': 102,
                    'center': {'lat': 33.6100, 'lon': 73.3800},
                    'tags': {'healthcare': 'veterinary', 'operator': 'Livestock Vet Service'}
                },
            ]
        })

    original = ev.urlopen
    ev.urlopen = fake_urlopen
    try:
        results, provider = ev.search_nearby_veterinarians(
            latitude=33.599112,
            longitude=73.374399,
            radius_km=999,
            max_results=99,
            overpass_urls='https://example-overpass.test/api/interpreter',
            timeout_seconds=12,
            cache_ttl_seconds=0,
            user_agent='FarmGuardAI-Test/1.0',
        )
    finally:
        ev.urlopen = original

    check('Uses configured Overpass endpoint', captured['url'] == 'https://example-overpass.test/api/interpreter')
    check('Search uses real saved coordinates', '33.599112' in captured['body'] and '73.374399' in captured['body'])
    check('Search queries veterinary map tags', 'veterinary' in captured['body'])
    check('Search radius is capped at 50 km', 'around%3A50000' in captured['body'])
    check('Meaningful User-Agent is sent', captured['headers'].get('user-agent') == 'FarmGuardAI-Test/1.0')
    check('Real listing name parsed', results[0]['name'] == 'Real World Veterinary Clinic')
    check('OSM address parsed', '12 Farm Road' in results[0]['address'] and 'Example City' in results[0]['address'])
    check('Public phone/website tags parsed when available', results[0]['phone'] and results[0]['website_url'])
    check('Distance is server-calculated', isinstance(results[0]['distance_km'], float) and results[0]['distance_km'] >= 0)
    check('Google Maps deep link needs no API key', 'google.com/maps/search/?api=1' in results[0]['google_maps_url'])
    check('OpenStreetMap source link included', 'openstreetmap.org/node/101' in results[0]['osm_url'])
    check('External results are source-labelled', results[0]['source'] == 'openstreetmap')
    check('Provider endpoint reported', provider == 'https://example-overpass.test/api/interpreter')

    routes = (ROOT / 'app' / 'routes.py').read_text()
    cfg = (ROOT / 'app' / 'config.py').read_text()
    front = (PROJECT / 'frontend' / 'src' / 'App.tsx').read_text()
    env = (PROJECT / '.env.example').read_text()
    check('Farmer external vet endpoint exists', "@api.get('/external-vets')" in routes)
    check('No Google billing/API key dependency remains', 'GOOGLE_MAPS_API_KEY' not in cfg and 'GOOGLE_MAPS_API_KEY' not in front)
    check('Overpass service is deployment-configurable', 'OVERPASS_API_URLS' in cfg and 'OVERPASS_API_URLS=' in env)
    check('Search radius/result limit are admin configurable', 'external_vet_search_radius_km' in routes and 'external_vet_max_results' in routes)
    check('Frontend separates external suggestions from FarmGuardAI-approved vets', 'not FarmGuardAI verified' in front and 'FarmGuardAI approved veterinarians' in front)
    check('Frontend offers Google Maps and OpenStreetMap links', 'Open in Google Maps' in front and 'Open in OpenStreetMap' in front)
    check('Frontend includes OSM attribution', '© OpenStreetMap contributors' in front)

    print('\nALL EXTERNAL OSM VETERINARY DISCOVERY CHECKS PASSED')


if __name__ == '__main__':
    main()
