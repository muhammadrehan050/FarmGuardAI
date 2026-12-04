# FarmGuardAI — External Veterinarian Discovery Integration Report

## Implemented
- Zero-billing OpenStreetMap/Overpass nearby-veterinarian discovery.
- Uses the Farmer's saved real-world coordinates; no fixed city/farm coordinates.
- Searches veterinary map tags and ranks results by server-calculated WGS84 Haversine distance.
- Parses available public name/address/phone/website/opening-hours tags.
- Direct Google Maps deep links require no Maps Platform API key.
- OpenStreetMap source link and attribution are included.
- External listings are visibly separated from FarmGuardAI-approved vet accounts.
- Configurable search radius, result count, endpoints, timeout, cache TTL and User-Agent.
- Multiple Overpass endpoints can be configured for operational fallback.
- Short TTL cache reduces unnecessary repeated public-service queries.
- No Google API key, billing account or payment card dependency.

## Commercial deployment architecture
The `/external-vets` endpoint is provider-neutral from the Farmer UI's perspective. Low-volume/FYP deployments can use public Overpass endpoints. Commercial deployments should configure a managed/self-hosted Overpass backend or replace the provider behind the same API contract.

## Safety / data semantics
A public map listing is only a location suggestion. It is not a FarmGuardAI-approved veterinarian, cannot claim FarmGuardAI cases, and is not evidence of cattle/buffalo specialization. The UI tells users to verify livestock expertise and current availability.

## Validation
- External OSM request/response contract with deterministic fake HTTP response: PASS target.
- No Google billing/key dependency static contract: PASS target.
- Existing Phase 1/2 and Phase 3 regression suites remain part of `scripts/verify_phase123.cmd`.
