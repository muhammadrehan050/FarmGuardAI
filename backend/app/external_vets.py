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
    'https://overpass.kumi.systems/api/interpreter',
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
    *,
    latitude: float,
    longitude: float,
    radius_km: float = 30.0,
    max_results: int = 15,
    overpass_urls: str | list[str] | tuple[str, ...] | None = None,
    timeout_seconds: float = 12.0,
    cache_ttl_seconds: int = 300,
    user_agent: str = 'FarmGuardAI/1.0 veterinary-discovery',
) -> tuple[list[dict], str]:
    """Return real OSM veterinary listings ordered by straight-line distance.

    The returned provider URL indicates which Overpass instance answered. This is
    operational metadata only and is not shown as a clinical endorsement.
    """
    lat, lng = validate_coordinates(latitude, longitude)
    radius_km = max(0.2, min(float(radius_km), 50.0))
    max_results = max(1, min(int(max_results), 50))
    timeout_seconds = max(3.0, min(float(timeout_seconds), 30.0))
    cache_ttl_seconds = max(0, min(int(cache_ttl_seconds), 3600))

    cache_key = (round(lat, 4), round(lng, 4), round(radius_km, 2), max_results)
    cached = _CACHE.get(cache_key)
    now = time.time()
    if cached and cached[0] > now:
        return [dict(x) for x in cached[1]], 'cache'

    radius_m = int(radius_km * 1000)
    query = f'''[out:json][timeout:{int(timeout_seconds)}];
(
  node["amenity"="veterinary"](around:{radius_m},{lat},{lng});
  way["amenity"="veterinary"](around:{radius_m},{lat},{lng});
  relation["amenity"="veterinary"](around:{radius_m},{lat},{lng});
  node["healthcare"="veterinary"](around:{radius_m},{lat},{lng});
  way["healthcare"="veterinary"](around:{radius_m},{lat},{lng});
  relation["healthcare"="veterinary"](around:{radius_m},{lat},{lng});
);
out center tags;'''

    last_error = None
    payload = None
    provider_url = ''
    for url in _normalize_urls(overpass_urls):
        request = Request(
            url,
            data=urlencode({'data': query}).encode('utf-8'),
            method='POST',
            headers={
                'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
                'Accept': 'application/json',
                'User-Agent': user_agent,
            },
        )
        try:
            with urlopen(request, timeout=timeout_seconds + 2) as response:
                payload = json.loads(response.read().decode('utf-8'))
                provider_url = url
                break
        except HTTPError as exc:
            last_error = f'HTTP {exc.code}'
        except URLError as exc:
            last_error = str(exc.reason)
        except (TimeoutError, json.JSONDecodeError) as exc:
            last_error = str(exc)

    if payload is None:
        raise ExternalVetDiscoveryError(
            'External veterinary search is temporarily unavailable'
            + (f' ({last_error})' if last_error else '')
        )

    out: list[dict] = []
    seen: set[tuple] = set()
    for element in payload.get('elements') or []:
        tags = element.get('tags') or {}
        center = element.get('center') or {}
        plat = element.get('lat', center.get('lat'))
        plng = element.get('lon', center.get('lon'))
        try:
            plat, plng = validate_coordinates(plat, plng)
        except ValueError:
            continue

        name = (tags.get('name') or tags.get('operator') or 'Veterinary service').strip()
        dedupe = (name.casefold(), round(plat, 5), round(plng, 5))
        if dedupe in seen:
            continue
        seen.add(dedupe)

        distance = round(haversine_km(lat, lng, plat, plng), 2)
        element_type = str(element.get('type') or '')
        element_id = element.get('id')
        phone = tags.get('contact:phone') or tags.get('phone') or ''
        website = tags.get('contact:website') or tags.get('website') or ''
        opening_hours = tags.get('opening_hours') or ''
        specialty = tags.get('veterinary') or tags.get('healthcare:speciality') or ''

        out.append({
            'external_id': f'osm:{element_type}:{element_id}',
            'name': name,
            'address': _address(tags),
            'distance_km': distance,
            'phone': phone,
            'website_url': website,
            'opening_hours': opening_hours,
            'specialty': specialty,
            'google_maps_url': google_maps_place_url(plat, plng, name),
            'osm_url': _osm_url(element_type, element_id),
            'source': 'openstreetmap',
            'provider_label': 'OpenStreetMap',
        })

    out.sort(key=lambda x: (x['distance_km'], x['name'].casefold()))
    out = out[:max_results]
    if cache_ttl_seconds:
        _CACHE[cache_key] = (now + cache_ttl_seconds, [dict(x) for x in out])
    return out, provider_url
