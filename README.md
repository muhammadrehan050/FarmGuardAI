# FarmGuardAI - Intelligent Livestock Health and Veterinary Decision Support

FarmGuardAI is a cattle/buffalo health-monitoring and AI decision-support platform built with React + TypeScript, Flask, MongoDB, JWT authentication, scikit-learn and TensorFlow/Keras MobileNetV2.

> **Decision-support only:** AI outputs are screening signals, not veterinary diagnoses. Treatment and final diagnosis require a qualified veterinarian.

## Phase 1 — AI Core

### Stage 1: multi-indicator health screening

Implemented as a Random Forest binary classifier:

- `Healthy`
- `Potentially Unhealthy`

Inputs:

- Species
- Age
- Body temperature
- Heart rate
- Respiration rate
- Appetite
- Activity
- Milk-yield change
- Water intake
- Weight change
- Body condition
- Rumination

The committee rule is enforced in code: **a single mild appetite/activity/rumination change does not by itself mark an animal Potentially Unhealthy**.

Included model artifact:

- `backend/models/stage1_health_screen.joblib`
- `backend/models/stage1_health_screen.metadata.json`

Current engineering-bootstrap holdout metrics:

- Accuracy: **93.78%**
- Balanced accuracy: **93.52%**
- Macro-F1: **93.71%**

This Stage-1 model was trained on a synthetic engineering/FYP bootstrap dataset and is clearly marked as **not clinically validated**. Replace/retrain it with verified real cattle/buffalo labels before making clinical claims.

### Stage 2: disease prediction gate

Direct disease prediction is **not silently performed from the old synthetic disease model**.

Stage 2 becomes enabled only when:

- `backend/models/disease_stage2.joblib` exists, and
- metadata declares `training_labels_verified: true`, and
- metadata declares `dataset_is_synthetic: false`.

Trainer:

```bash
cd backend
python -m training.train_disease_stage2 --csv /path/to/verified.csv --verified-labels
```

### Vision model

Included trained MobileNetV2 model:

- `backend/models/cattle_mobilenetv2.keras`
- `backend/models/cattle_mobilenetv2.metadata.json`

Classes:

- FMD
- IBK
- LSD
- Normal

Held-out test metrics from the supplied training run:

- Accuracy: **95.15%**
- Macro-F1: **95.06%**
- Balanced accuracy: **96.57%**

Important deployment fixes included:

- saved Keras model is cached per worker instead of reloaded for every request
- double MobileNetV2 preprocessing bug removed
- metadata/class count validation
- image corruption checking
- low-resolution / dark / overexposed / low-contrast / blur proxy checks
- confidence threshold
- top-two probability margin check
- normalized entropy check
- `Review Required` outcome for uncertain cases
- image SHA-256 saved with prediction
- high/medium AI risks create alerts and veterinary-review cases

The current disease-image dataset is **cattle-trained**. Buffalo remains in FarmGuardAI project scope, but buffalo disease images are deliberately marked `Review Required` until independently validated on buffalo disease-image data.

## Phase 2 — Farmer / Veterinarian / Admin

### Farmer

- register/login/logout
- manage cattle and buffalo records
- constrained breed options
- Stage-1 health screening
- MobileNetV2 image screening
- risk alerts
- reports
- veterinary-review case tracking

### Veterinarian

- veterinarian registration (pending by default)
- admin approval required
- view available/assigned AI cases
- claim a case
- review animal + AI flag context
- submit verified label
- diagnosis note
- recommendation to farmer
- resolve case
- verified-label history

### Admin

- optional bootstrap admin from `.env`
- user list
- approve pending veterinarians
- enable/disable users
- all-case oversight
- all-alert oversight API
- verified-label oversight API
- model-readiness/metadata view

## Authentication

JWT expiry defaults to 24 hours.

Use strong secrets in `.env`:

```env
SECRET_KEY=<long-random-secret>
JWT_SECRET_KEY=<different-long-random-secret>
JWT_ACCESS_TOKEN_HOURS=24
```

Expired/invalid/missing token responses are explicit and the frontend clears stale sessions automatically.

## Admin setup

Option A: put these in your private `.env` before starting:

```env
ADMIN_NAME=FarmGuardAI Admin
ADMIN_EMAIL=admin@farmguard.local
ADMIN_PASSWORD=<strong-password>
```

Option B: create/update one from the backend container:

```bash
docker compose exec backend python -m training.create_admin --email admin@farmguard.local --password "YourStrongPassword123!"
```

## Recommended Windows Setup

Prerequisites: Windows 11 with WSL2 mirrored networking, Ubuntu 24.04, Python 3, Node.js/npm and a running local MongoDB service.

Install python3-venv inside Ubuntu. Configure WSL mirrored networking before setup. MongoDB must be accessible at 127.0.0.1:27017.

1. Clone this repository.
2. Run SETUP-FARMGUARD.bat for initial dependency installation, secure environment generation and frontend build.
3. Configure optional administrator credentials in the private .env file.
4. Run START-FARMGUARD.bat for daily startup.
5. Open http://127.0.0.1:5000.

Readiness endpoint: http://127.0.0.1:5000/api/ready

Liveness endpoint: http://127.0.0.1:5000/api/live

Both trained screening models are included. The Windows launcher uses Linux TensorFlow CPU through WSL. No dedicated GPU or paid API is required.

The setup launcher assumes system prerequisites are installed. Full clean-machine setup verification remains pending.

## Optional Docker startup

```bash
copy .env.example .env
```

Edit `.env`, then:

```bash
docker compose up --build -d
```

Open:

- Frontend: `http://localhost:5173`
- API: `http://localhost:5000`
- Health: `http://localhost:5000/api/health`
- Model status: `http://localhost:5000/api/model-status`

## Validation

Dependency-light validation included:

```bash
cd backend
python tests/run_core_validation.py
```

Full HTTP integration tests are included in:

- `backend/tests/test_api_phase12.py`

Run inside an environment with dev requirements:

```bash
pip install -r requirements-dev.txt
pytest -q tests/test_api_phase12.py
```

## Phase 3 — real-world location and geofencing

Phase 3 is implemented in this package. It adds browser/OS location capture with accuracy, user-confirmed manual fallback, WGS84 GeoJSON + MongoDB `2dsphere` indexes, nearby approved veterinarians with per-vet service radius, immutable case-location snapshots, veterinarian-confirmed disease geo events, location alerts, local verified-disease proximity levels and Admin Geo Oversight.

No production coordinates are fixed in source code. Geo policy values are environment/runtime configurable. Exact Vet coordinates are not returned to farmers. Disease geofencing is created only from a veterinarian-confirmed **specific disease**, not from raw AI output.

Important: browser geolocation requires HTTPS on production domains; localhost works for development. Haversine distance is straight-line geographic distance for geofencing, not road-routing distance.

### Offline public veterinary directory

The local directory contains 95 OpenStreetMap veterinary listings extracted from Geofabrik Pakistan data. Distance is calculated from a consented farm location. External listings are not approved FarmGuardAI veterinarian accounts and cannot claim cases.

Public veterinary contact information and availability must be independently confirmed. Map tiles and external map links may require internet access.

Data attribution: geo_data/README.md

The optional government directory is excluded from this public release pending redistribution permission review.

### Phase 3 verification

Windows:

```cmd
scripts\verify_phase123.cmd
```

macOS/Linux:

```bash
./scripts/verify_phase123.sh
```

Then complete `PHASE3_REAL_DEVICE_ACCEPTANCE.md` once on the actual device so browser location permission and device-reported coordinates are verified in the real environment.

## What remains after Phase 3

- active-learning retraining jobs
- personalized per-farm model promotion
- external veterinary/clinical validation and real Stage-1 labelled-data replacement

## Scientific limitations

Software Phase 1 + Phase 2 architecture is implemented, but no responsible project should claim “100% accurate” or “clinically validated” from these artifacts alone. Remaining scientific work includes external veterinary validation, real buffalo image validation, real Stage-1 labelled data, calibration/OOD evaluation and deployment-population testing.

## Re-train the final vision pipeline

The reproducible trainer matching the deployed preprocessing design is:

```bash
cd backend
python -m training.train_vision_final \
  --data-dir /path/to/cattle-disease-dataset \
  --epochs 10 \
  --fine-tune-epochs 8 \
  --batch-size 32
```

It performs corrupt-image filtering, exact SHA-256 deduplication, stratified 70/15/15 train/validation/test splitting, class weighting, MobileNetV2 transfer learning/fine tuning and held-out metrics.

## Windows helper scripts

After Docker is running:

```cmd
scripts\verify_phase123.cmd
```

To create/update an admin account without editing MongoDB manually:

```cmd
scripts\create_admin.cmd
```

## Phase 4 - AI Reliability Improvements

- Enhanced ImageGuard quality checks and image rejection.
- Grad-CAM visual explanations for supported cattle image predictions.
- SHA-256 duplicate prediction detection and side-effect prevention.
- Unified local server with database, frontend and AI model readiness checks.
- Secure environment generation and Windows WSL startup launchers.

## Latest Verification Results

| Check | Result |
|---|---|
| Original backend regression suite | 28/28 passed |
| GitHub clone regression suite | 28/28 passed |
| Security regression tests | 12/12 passed |
| Geofencing tests | 9/9 passed |
| Frontend TypeScript and production build | Passed |
| npm dependency audit | 0 reported vulnerabilities |
| Included trained model hashes | Matched original artifacts |

Tests verified on December 14, 2026. The cloned backend suite completed in 37.59 seconds.

Run the regression suite from backend in the configured WSL environment:

    python -m pytest tests/test_api_phase12.py tests/test_api_phase3.py tests/test_geofence.py tests/test_security_edge_cases.py -v --tb=short

The synthetic JPEG fixture tests software behavior, not disease classification accuracy.

## Model and Data Limitations

Reported model metrics are historical training results, not independently reproduced clinical validation. Grad-CAM is an explanatory aid, not proof of disease. Device geofencing tracks reported device position, not individual animals without tracking hardware. Model redistribution permissions require independent review.
