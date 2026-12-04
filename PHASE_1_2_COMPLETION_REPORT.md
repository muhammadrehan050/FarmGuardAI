# FarmGuardAI — Phase 1 + Phase 2 Completion & Audit Report

**Audit/build date:** 2026-09-19  
**Scope:** Phase 1 AI Core + Phase 2 Farmer/Veterinarian/Admin architecture

## Executive status

### Phase 1 — IMPLEMENTED

- Stage-1 Random Forest health screen: **implemented + trained engineering artifact included**
- Multi-indicator committee rule: **implemented**
- Stage-2 disease model safety gate: **implemented**
- Legacy synthetic direct-disease classifier: **disabled as a final Stage-2 source**
- MobileNetV2 model integration: **implemented**
- Double-preprocessing bug: **fixed**
- Vision model caching: **implemented**
- Image quality checks: **implemented**
- Uncertainty / Review Required policy: **implemented**
- Alerts and automatic veterinary case creation: **implemented**

### Phase 2 — IMPLEMENTED

- Farmer role: **implemented**
- Veterinarian role: **implemented**
- Admin role: **implemented**
- Role-based API authorization: **implemented**
- Vet approval flow: **implemented**
- AI case claiming/review: **implemented**
- Verified-label persistence: **implemented**
- Farmer review result alert: **implemented**
- Admin user/model/case oversight: **implemented**
- Role-aware frontend: **implemented**

## AI model audit

### MobileNetV2

The supplied `.keras` artifact was structurally inspected.

Verified:

- model archive is not corrupt
- input layer is 224×224×3
- MobileNetV2 backbone is present
- output head is the disease classifier
- preprocessing operations are embedded in the saved model
- inference code no longer calls an external `preprocess_input()`
- metadata class order is exactly `FMD, IBK, LSD, Normal`

Reported held-out metrics from model metadata:

| Metric | Result |
|---|---:|
| Accuracy | 95.15% |
| Macro-F1 | 95.06% |
| Balanced accuracy | 96.57% |

The previously observed `Normal 99.7%` lesion-image error was consistent with double preprocessing. After the external preprocessing was removed in the live project, the same image returned LSD ~99.3%, confirming the deployment pipeline bug was material.

### Stage-1 Random Forest

A multi-indicator Stage-1 engineering model was trained and bundled.

| Metric | Result |
|---|---:|
| Accuracy | 93.78% |
| Balanced accuracy | 93.52% |
| Macro-F1 | 93.71% |
| Holdout samples | 3,200 |

Features: Species, Age, Temperature, Heart Rate, Respiration Rate, Appetite, Activity, Milk Yield Change, Water Intake, Weight Change, Body Condition, Rumination.

**Limitation:** this bundled Stage-1 model uses synthetic engineering bootstrap labels. It validates software behavior and committee architecture, not clinical effectiveness.

## Safety changes made

1. A single mild appetite/activity/rumination change cannot by itself make Stage 1 return Potentially Unhealthy.
2. Severe physiological abnormalities can force veterinary review even if the model vote is weak.
3. Stage 2 cannot use an unverified synthetic disease model.
4. Vision uncertainty uses confidence, top-two margin and normalized entropy.
5. Low-quality images can be held for review.
6. Uncertain visual predictions are displayed as `Review Required`, not as a confident diagnosis.
7. Current cattle-trained visual model does not pretend to be buffalo-validated; buffalo visual cases are routed to review.
8. Medium/high AI risk automatically creates an alert and veterinary case.
9. Veterinarian verification is saved separately for later learning/audit use.
10. JWT sessions and role permissions are enforced in the API.

## Validation actually run in this audit environment

### Python source validation

- full backend `compileall`: **PASS**

### Core automated validation

`backend/tests/run_core_validation.py`: **42 checks passed**.

Covered:

- healthy Stage-1 case
- single appetite-change committee rule (including no appetite alone)
- severe multi-indicator Stage-1 case
- risk-level policy
- Stage-1 holdout metric threshold
- Stage-1 feature count
- synthetic-data disclosure
- vision class order
- vision accuracy/macro-F1 metadata
- Keras MobileNetV2 structure
- embedded preprocessing
- no double preprocessing
- cattle-only vision validation disclosure
- high-confidence disease policy
- low-confidence/margin/entropy review policy
- low-resolution review policy
- Stage-2 synthetic-model gate
- Phase-2 API route contracts
- role authorization presence
- verified-label workflow
- AI-to-vet case flow
- Phase-2 frontend surfaces

Raw output is included as `CORE_VALIDATION_OUTPUT.txt`.

### Frontend source validation

TypeScript static parse/type check with local dependency stubs: **PASS**.

Raw marker: `FRONTEND_VALIDATION_OUTPUT.txt`.

### Keras archive integrity

ZIP/CRC integrity check on `cattle_mobilenetv2.keras`: **PASS**.

## Full HTTP integration tests included

`backend/tests/test_api_phase12.py` covers:

- farmer registration/login
- animal creation
- healthy screening
- severe unhealthy screening
- alert creation
- veterinary case creation
- vet pending-registration state
- admin approval
- veterinarian login
- case claim
- veterinary verification
- verified-label persistence
- farmer review-completion alert
- image-AI case creation

These tests require Flask/Mongo test dependencies (`requirements-dev.txt`). The current audit sandbox did not have those packages or Docker network access, so live HTTP execution could not be honestly claimed here. The test suite is included for execution in the supplied Docker/runtime environment.

## Remaining limitations — not software defects in Phase 1/2

The following are required before any “best in the world” or clinical-performance claim:

- veterinary external validation
- real labelled Stage-1 cattle/buffalo dataset
- independent buffalo disease-image dataset evaluation
- external test set from sources not represented in training
- calibration on deployment data
- explicit non-cattle/OOD detector
- Grad-CAM lesion-attention validation
- prospective field testing

## Later phases not included in this completion claim

- GPS/geofencing
- nearby veterinarian by location
- disease-risk geographic zones
- active-learning retraining worker
- personalized per-farm model promotion

Those are Phase 3+ items and should not be presented as completed yet.

## Final audit verdict

**Phase 1 software architecture: complete for FYP/research decision-support, with scientific limitations disclosed.**  
**Phase 2 role/workflow architecture: complete in source, with full integration test suite included.**  
**Clinical validation: not complete and must not be claimed.**
