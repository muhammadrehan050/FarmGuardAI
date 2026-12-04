# FarmGuardAI — Zero-Billing External Veterinarian Discovery Setup

## Purpose
FarmGuardAI can suggest nearby real-world veterinary services without a Google Cloud billing account, API key, or payment card.

The Farmer still has two different sources:
1. **FarmGuardAI approved veterinarians** — authenticated and Admin-approved FarmGuardAI vet accounts.
2. **Nearby public veterinary services** — public OpenStreetMap listings discovered through Overpass.

External map listings are never treated as FarmGuardAI-approved vets and cannot claim FarmGuardAI cases.

## Local/FYP configuration
Add these values to the private `.env`:

```env
EXTERNAL_VET_PROVIDER=osm_overpass
OSM_VET_SEARCH_RADIUS_KM=30
OSM_VET_MAX_RESULTS=15
OVERPASS_API_URLS=https://overpass-api.de/api/interpreter;https://overpass.kumi.systems/api/interpreter
OVERPASS_TIMEOUT_SECONDS=12
OVERPASS_CACHE_TTL_SECONDS=300
OVERPASS_USER_AGENT=FarmGuardAI/1.0 veterinary-discovery
```

No API key is required.

## What the system searches
The backend sends the farmer's saved real coordinates to Overpass and searches for mapped objects tagged as veterinary services, including standard `amenity=veterinary` records and a compatibility query for `healthcare=veterinary`.

Results are ranked by FarmGuardAI's server-side Haversine distance. If available in OSM tags, the UI can show:
- clinic/service name
- mapped address
- phone
- website
- opening-hours tag
- distance from the farm
- Open in Google Maps (normal URL, no API key)
- Open in OpenStreetMap

## Production note
Public Overpass instances are community infrastructure. They are suitable for low-volume testing/FYP use, but a commercial deployment should use a managed or self-hosted Overpass endpoint and a deployment-specific User-Agent/contact identifier. The URLs are environment-configurable, so this does not require a source-code rewrite.

## Validation
Inside the backend container:

```bash
python tests/run_external_vets_validation.py
```

Expected final line:

```text
ALL EXTERNAL OSM VETERINARY DISCOVERY CHECKS PASSED
```

Then run the full suite:

```text
scripts\verify_phase123.cmd
```

## Real-device acceptance
1. Save a usable Farmer browser/device location.
2. Open **Location & Vets**.
3. Confirm **Nearby public veterinary services** loads.
4. Confirm public results are labeled **not FarmGuardAI verified**.
5. Open one result in Google Maps and OpenStreetMap.
6. Change the Farmer location and refresh; ordering/distances must change dynamically.
7. If no map data exists nearby, FarmGuardAI must show an empty state rather than inventing providers.
