# FarmGuardAI — Phase 3 Real-Device Acceptance Checklist

Use this after `scripts\verify_phase123.cmd` (Windows) or `./scripts/verify_phase123.sh` (Mac/Linux) passes.

## A. Farmer real location
1. Login as Farmer.
2. Open **Location & Vets**.
3. Click **Use my current device location**.
4. Allow location permission in the browser/OS.
5. Confirm the page shows:
   - coordinates
   - `browser geolocation` source
   - accuracy in metres
   - Geo status = `Usable`
6. If accuracy is rejected, move to a better location / enable OS location services and retry. Do not lower the safety threshold merely to force a pass.

**PASS:** saved coordinates reflect the real device position and the reported accuracy is retained.

## B. Veterinarian service location
1. Login as an approved Veterinarian in another browser/incognito profile.
2. Open **Service Area**.
3. Enter clinic/service name, optional phone, and a realistic service radius.
4. Enable **Publish my service area**.
5. Click **Use current device location** and allow permission.

**PASS:** location is usable and public service area is enabled.

## C. Nearby-vet distance
1. Return to Farmer → **Location & Vets**.
2. Confirm the approved Vet appears if inside its configured radius.
3. Compare the displayed straight-line distance with the two real coordinates using any independent distance calculator/map measurement. Road distance may differ and is not the expected value.
4. Reduce the Vet service radius below the measured distance and save.

**PASS:** Vet disappears from the farmer's nearby list when outside the radius, then reappears when the radius covers the farmer.

## D. Immutable case location + service-area enforcement
1. Ensure Farmer location is saved and usable.
2. Run a severe Stage-1 assessment that creates a HIGH case.
3. Open Vet Cases as the in-radius Vet.

**PASS:** case shows a real calculated distance and can be claimed.

4. If a second approved Vet is available outside the radius, login as that Vet.

**PASS:** geo-located case is not available/claimable outside that Vet's service radius.

## E. Verified disease geofence
1. Vet claims the case.
2. Fill veterinary verification.
3. Only if deliberately testing geofencing, enable the checkbox stating a **specific disease is confirmed**.
4. Enter a specific disease such as `Lumpy Skin Disease` for the test record.
5. Resolve the case.

**PASS:** review resolves and a geo disease event is created.

Safety negative test: attempt to confirm `Potentially Unhealthy` as the disease.

**PASS:** backend rejects it; no disease geo event is created.

## F. Nearby farmer location alert
Use a second Farmer account with a different **real** saved location.

1. Put the second farmer inside the configured alert/risk radius.
2. Refresh **Location & Vets** and **Alerts** after the verified event.

**PASS:** local verified disease activity appears and a location-risk alert is present.

3. Move/update the second farmer to a location beyond the radius and refresh.

**PASS:** local risk recalculates dynamically from the new real location; it is not fixed/hard-coded.

## G. Admin Geo Oversight
1. Login as Admin.
2. Open **Geo Oversight**.

**PASS:** farmer/vet coverage counts and veterinarian-confirmed geo event are visible.

3. Change a geo policy setting and save (for testing, record the original value and restore it afterward).

**PASS:** subsequent proximity/risk behavior uses the stored configuration rather than code constants.

## H. Privacy checks
- Farmer nearby-vet UI must not show exact Vet latitude/longitude.
- Vet Case UI may show distance but not precise Farmer coordinates.
- Generic user/admin Users payload/UI must not reveal precise location.
- Vet can disable service-area publication.
- Farmer can remove saved location.

## Final acceptance
Phase 3 is accepted on the device only when A–H pass without manual database edits or fixed-location code changes.

## Zero-billing public veterinarian discovery acceptance

No Google Cloud billing account, payment card or API key is required.

1. Farmer saves a usable real browser/device location.
2. Open **Location & Vets**.
3. Confirm **Nearby public veterinary services** loads automatically from external map data.
4. Confirm every public provider is visibly labeled **not FarmGuardAI verified**.
5. Open **Open in Google Maps** and **Open in OpenStreetMap** on at least one result and verify the location/name matches the public listing.
6. Move/change the farmer location and refresh suggestions; confirm ordering/distances update dynamically.
7. Confirm no Google API key exists in the browser bundle or server configuration.
8. If the external provider is unavailable or there are no mapped vets nearby, confirm FarmGuardAI shows an error/empty state and does not invent providers.
9. For commercial deployment, point `OVERPASS_API_URLS` to a managed/self-hosted service and rerun this acceptance flow.
