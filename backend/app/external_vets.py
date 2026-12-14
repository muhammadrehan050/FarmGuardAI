"""Real-world external veterinary discovery using OpenStreetMap/Overpass.

No paid API key is required. The caller supplies a real saved FarmGuardAI location.
Public OSM listings are treated as external suggestions, never as FarmGuardAI-approved
or clinically verified providers.

For production/commercial deployments, configure OVERPASS_API_URLS to a managed or
self-hosted Overpass instance rather than relying indefinitely on public community
instances.
"""
from __future__ import annotations

import json
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen

from .geo import haversine_km, validate_coordinates

DEFAULT_OVERPASS_URLS = (
    'https://overpass-api.de/api/interpreter',
    'https://overpass.private.coffee/api/interpreter',
    'https://maps.vk.com/osm/tools/overpass/api/interpreter',
)

_CACHE: dict[tuple, tuple[float, list[dict]]] = {}


class ExternalVetDiscoveryError(RuntimeError):
    pass


def google_maps_search_url(latitude: float, longitude: float) -> str:
    """Open a live Google Maps search without any Maps Platform API key."""
    lat, lng = validate_coordinates(latitude, longitude)
    query = quote_plus(f'veterinary clinic near {lat:.6f},{lng:.6f}')
    return f'https://www.google.com/maps/search/?api=1&query={query}'


def google_maps_place_url(latitude: float, longitude: float, name: str = '') -> str:
    """Open one public map point in Google Maps without an API key."""
    lat, lng = validate_coordinates(latitude, longitude)
    query = f'{lat:.7f},{lng:.7f}'
    if name:
        query = f'{name} {query}'
    return f'https://www.google.com/maps/search/?api=1&query={quote_plus(query)}'


def _address(tags: dict) -> str:
    street = ' '.join(x for x in [tags.get('addr:housenumber', ''), tags.get('addr:street', '')] if x).strip()
    locality = tags.get('addr:city') or tags.get('addr:town') or tags.get('addr:village') or tags.get('addr:suburb') or ''
    region = tags.get('addr:state') or ''
    postcode = tags.get('addr:postcode') or ''
    country = tags.get('addr:country') or ''
    parts = [street, locality, region, postcode, country]
    return ', '.join(str(x).strip() for x in parts if str(x).strip())


def _osm_url(element_type: str, element_id: int | str) -> str:
    if element_type not in {'node', 'way', 'relation'}:
        return 'https://www.openstreetmap.org/'
    return f'https://www.openstreetmap.org/{element_type}/{element_id}'


def _normalize_urls(urls: str | list[str] | tuple[str, ...] | None) -> list[str]:
    if urls is None:
        return list(DEFAULT_OVERPASS_URLS)
    if isinstance(urls, str):
        values = [u.strip() for u in urls.replace(',', ';').split(';') if u.strip()]
    else:
        values = [str(u).strip() for u in urls if str(u).strip()]
    return values or list(DEFAULT_OVERPASS_URLS)



def search_nearby_veterinarians(
    *, latitude: float, longitude: float, radius_km: float = 30.0,
    max_results: int = 15, overpass_urls=None, timeout_seconds=12.0,
    cache_ttl_seconds=300, user_agent='',
) -> tuple[list[dict], str]:
    """Search the local ODbL directory; never send farm coordinates to a provider."""
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / 'geo_data' / 'veterinary_directory_v4_final.json'
    lat, lng = validate_coordinates(latitude, longitude)
    radius_km = max(0.2, min(float(radius_km), 50.0))
    max_results = max(1, min(int(max_results), 50))
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
        rows = payload['facilities']
        if not isinstance(rows, list) or not rows:
            raise ValueError('Empty or invalid directory')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ExternalVetDiscoveryError('Local veterinary directory unavailable; restore the extracted JSON file.') from exc
    out = []; seen = set()
    for row in rows:
        if not isinstance(row, dict): continue
        try:
            a,b = validate_coordinates(row['lat'], row['lng'])
            if not (-90 <= a <= 90 and -180 <= b <= 180): continue
        except (ValueError, TypeError, KeyError): continue
        distance = haversine_km(lat,lng,a,b)
        if distance > radius_km: continue
        kind = str(row.get('osm_type','')); ident = str(row.get('osm_id',''))
        if kind not in ('node','way','relation') or not ident.isdigit(): continue
        key = (kind,ident)
        if key in seen: continue
        seen.add(key)
        name = str(row.get('name') or 'Unnamed veterinary facility')
        website = str(row.get('website') or '')
        if not website.startswith(('https://','http://')): website = ''
        tags = row.get('tags') or {}
        if not isinstance(tags,dict): tags = {}
        out.append(dict(external_id=f'osm:{kind}:{ident}', name=name,
            latitude=a, longitude=b, distance_km=round(distance,2),
            address=str(row.get('address') or ''), phone=str(row.get('phone') or ''),
            website_url=website, opening_hours=str(row.get('opening_hours') or ''),
            specialty=str(tags.get('veterinary') or tags.get('healthcare:speciality') or ''),
            google_maps_url=google_maps_place_url(a,b,name),
            directions_url='https://www.google.com/maps/dir/?api=1&destination='+quote_plus(f'{a},{b}'),
            osm_url=_osm_url(kind,ident), source='openstreetmap', provider_label='OpenStreetMap / local directory'))
    out.sort(key=lambda x:(x['distance_km'],x['name'].casefold()))
    return out[:max_results], 'local_directory'
