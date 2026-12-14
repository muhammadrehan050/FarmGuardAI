from __future__ import annotations

from pathlib import Path
from threading import Lock
import hashlib
import json
import math

import joblib
import numpy as np

from .config import Config

# Phase-1 Stage 1: multi-indicator Healthy vs Potentially Unhealthy screening.
HEALTH_SCREEN_PATH = Config.MODEL_DIR / 'stage1_health_screen.joblib'
HEALTH_SCREEN_META = Config.MODEL_DIR / 'stage1_health_screen.metadata.json'

# Phase-1 Stage 2: intentionally optional and gated. A disease model is used only
# when its metadata declares verified, non-synthetic labelled training data.
DISEASE_STAGE2_PATH = Config.MODEL_DIR / 'disease_stage2.joblib'
DISEASE_STAGE2_META = Config.MODEL_DIR / 'disease_stage2.metadata.json'
LEGACY_DISEASE_META = Config.MODEL_DIR / 'tabular_health.metadata.json'

VISION_PATH = Config.MODEL_DIR / 'cattle_mobilenetv2.keras'
VISION_META = Config.MODEL_DIR / 'cattle_mobilenetv2.metadata.json'

HEALTH_FIELDS = [
    'Species',
    'Age',
    'Temperature',
    'Heart_Rate',
    'Respiration_Rate',
    'Appetite',
    'Activity',
    'Milk_Yield_Change',
    'Water_Intake',
    'Weight_Change',
    'Body_Condition',
    'Rumination',
]

_NUMERIC_FIELDS = {'Age', 'Temperature', 'Heart_Rate', 'Respiration_Rate'}

_HEALTH_MODEL = None
_HEALTH_MODEL_LOCK = Lock()
_VISION_MODEL = None
_VISION_MODEL_LOCK = Lock()
_DISEASE_MODEL = None
_DISEASE_MODEL_LOCK = Lock()


def _meta(path: Path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        return {}


def _normalize_species(value):
    raw = str(value or '').strip().lower()
    if 'buffalo' in raw:
        return 'BUFFALO'
    if any(term in raw for term in ('cow', 'cattle', 'bovine', 'bull', 'heifer', 'calf')):
        return 'CATTLE'
    raise ValueError('FarmGuardAI currently supports only cattle and buffalo.')


def _choice(value, allowed, field, aliases=None):
    raw = str(value or '').strip().lower().replace('-', '_').replace(' ', '_')
    aliases = aliases or {}
    raw = aliases.get(raw, raw)
    if raw not in allowed:
        raise ValueError(f'{field} must be one of: {", ".join(sorted(allowed))}.')
    return raw


def _number(value, field, low, high):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(f'{field} must be a numeric value.')
    if not low <= value <= high:
        raise ValueError(f'{field} must be between {low} and {high}.')
    return value


def _confidence_band(confidence):
    confidence = float(confidence or 0)
    if confidence >= 0.85:
        return 'HIGH'
    if confidence >= 0.65:
        return 'MODERATE'
    return 'LOW'


def _load_health_model():
    global _HEALTH_MODEL
    if _HEALTH_MODEL is None:
        with _HEALTH_MODEL_LOCK:
            if _HEALTH_MODEL is None:
                if not HEALTH_SCREEN_PATH.exists():
                    raise RuntimeError('Stage-1 health screening model is not available')
                bundle = joblib.load(HEALTH_SCREEN_PATH)
                if not isinstance(bundle, dict) or 'pipeline' not in bundle:
                    raise RuntimeError('Invalid FarmGuardAI Stage-1 model bundle')
                _HEALTH_MODEL = bundle
    return _HEALTH_MODEL


def _load_disease_model():
    global _DISEASE_MODEL
    if _DISEASE_MODEL is None:
        with _DISEASE_MODEL_LOCK:
            if _DISEASE_MODEL is None:
                if not DISEASE_STAGE2_PATH.exists():
                    return None
                bundle = joblib.load(DISEASE_STAGE2_PATH)
                if not isinstance(bundle, dict) or 'pipeline' not in bundle:
                    raise RuntimeError('Invalid FarmGuardAI Stage-2 disease model bundle')
                _DISEASE_MODEL = bundle
    return _DISEASE_MODEL


def _load_vision_model():
    global _VISION_MODEL
    if _VISION_MODEL is None:
        with _VISION_MODEL_LOCK:
            if _VISION_MODEL is None:
                if not VISION_PATH.exists():
                    raise RuntimeError('Cattle/buffalo disease MobileNetV2 is not trained yet')
                import tensorflow as tf
                _VISION_MODEL = tf.keras.models.load_model(VISION_PATH)
    return _VISION_MODEL


def _stage2_eligible(meta):
    return bool(
        meta
        and meta.get('training_labels_verified') is True
        and meta.get('dataset_is_synthetic') is False
        and meta.get('decision_support_only', True) is True
    )


def tabular_status():
    stage1_meta = _meta(HEALTH_SCREEN_META)
    stage2_meta = _meta(DISEASE_STAGE2_META)
    legacy_meta = _meta(LEGACY_DISEASE_META)
    stage2_ready = DISEASE_STAGE2_PATH.exists() and _stage2_eligible(stage2_meta)
    return {
        'ready': HEALTH_SCREEN_PATH.exists(),
        'metadata': stage1_meta,
        'stage1': {'ready': HEALTH_SCREEN_PATH.exists(), 'metadata': stage1_meta},
        'stage2': {
            'ready': stage2_ready,
            'model_present': DISEASE_STAGE2_PATH.exists(),
            'metadata': stage2_meta,
            'reason': None if stage2_ready else 'Stage-2 requires verified, non-synthetic labelled disease data.',
        },
        'legacy_disease_model': {
            'metadata': legacy_meta,
            'enabled': False,
            'reason': 'Legacy direct disease model is intentionally disabled because its metadata identifies synthetic training data.',
        } if legacy_meta else None,
    }


def vision_status():
    meta = _meta(VISION_META)
    return {
        'ready': VISION_PATH.exists(),
        'metadata': meta,
        'safety_policy': {
            'min_confidence': Config.VISION_MIN_CONFIDENCE,
            'min_top2_margin': Config.VISION_MIN_MARGIN,
            'max_normalized_entropy': Config.VISION_MAX_ENTROPY,
            'min_image_side': Config.VISION_MIN_SIDE,
            'out_of_scope_policy': 'Non-cattle/buffalo and distribution-shifted images require veterinary review; the classifier is not an object detector.',
        },
    }


def _normalize_health_inputs(features):
    return {
        'Species': _normalize_species(features.get('Species')),
        'Age': _number(features.get('Age'), 'Age', 0, 30),
        'Temperature': _number(features.get('Temperature'), 'Temperature', 30, 45),
        'Heart_Rate': _number(features.get('Heart_Rate'), 'Heart rate', 20, 180),
        'Respiration_Rate': _number(features.get('Respiration_Rate'), 'Respiration rate', 5, 120),
        'Appetite': _choice(features.get('Appetite'), {'normal', 'reduced', 'none'}, 'Appetite'),
        'Activity': _choice(features.get('Activity'), {'normal', 'reduced', 'lethargic'}, 'Activity'),
        'Milk_Yield_Change': _choice(
            features.get('Milk_Yield_Change'),
            {'not_applicable', 'normal', 'slight_drop', 'major_drop'},
            'Milk yield change',
            {'na': 'not_applicable', 'n/a': 'not_applicable', 'no_change': 'normal'},
        ),
        'Water_Intake': _choice(features.get('Water_Intake'), {'normal', 'reduced', 'increased'}, 'Water intake'),
        'Weight_Change': _choice(features.get('Weight_Change'), {'stable', 'loss', 'gain'}, 'Weight change'),
        'Body_Condition': _choice(features.get('Body_Condition'), {'normal', 'thin', 'very_thin', 'overweight'}, 'Body condition'),
        'Rumination': _choice(features.get('Rumination'), {'normal', 'reduced', 'absent'}, 'Rumination'),
    }


def _health_indicators(row):
    warnings = []
    severe = []

    temp = row['Temperature']
    if temp < 37.2 or temp > 41.0:
        severe.append('body_temperature_severely_abnormal')
    elif temp < 37.8 or temp > 39.5:
        warnings.append('body_temperature_outside_typical_range')

    hr = row['Heart_Rate']
    if hr < 35 or hr > 120:
        severe.append('heart_rate_severely_abnormal')
    elif hr < 45 or hr > 90:
        warnings.append('heart_rate_outside_typical_range')

    rr = row['Respiration_Rate']
    if rr < 8 or rr > 60:
        severe.append('respiration_rate_severely_abnormal')
    elif rr < 10 or rr > 35:
        warnings.append('respiration_rate_outside_typical_range')

    categorical_flags = {
        'appetite_reduced': row['Appetite'] == 'reduced',
        'appetite_absent': row['Appetite'] == 'none',
        'activity_reduced': row['Activity'] == 'reduced',
        'activity_lethargic': row['Activity'] == 'lethargic',
        'milk_yield_slight_drop': row['Milk_Yield_Change'] == 'slight_drop',
        'milk_yield_major_drop': row['Milk_Yield_Change'] == 'major_drop',
        'water_intake_changed': row['Water_Intake'] != 'normal',
        'weight_loss': row['Weight_Change'] == 'loss',
        'body_condition_thin': row['Body_Condition'] == 'thin',
        'body_condition_very_thin': row['Body_Condition'] == 'very_thin',
        'rumination_reduced': row['Rumination'] == 'reduced',
        'rumination_absent': row['Rumination'] == 'absent',
    }
    warnings.extend(k for k, v in categorical_flags.items() if v)
    if row['Activity'] == 'lethargic' or row['Rumination'] == 'absent':
        severe.append('major_behavioral_change')
    if row['Milk_Yield_Change'] == 'major_drop':
        severe.append('major_milk_yield_drop')
    if row['Body_Condition'] == 'very_thin':
        severe.append('very_low_body_condition')

    return sorted(set(warnings)), sorted(set(severe))


def predict_health_screening(features):
    bundle = _load_health_model()
    model = bundle['pipeline']
    row = _normalize_health_inputs(features)

    import pandas as pd
    X = pd.DataFrame([row], columns=HEALTH_FIELDS)
    probabilities = {}
    confidence = 0.0

    if hasattr(model, 'predict_proba'):
        p = model.predict_proba(X)[0]
        classifier = model.named_steps.get('classifier') if hasattr(model, 'named_steps') else None
        labels = [str(x) for x in getattr(classifier, 'classes_', range(len(p)))]
        probabilities = {labels[i]: float(p[i]) for i in range(len(p))}
        prediction = max(probabilities, key=probabilities.get)
        confidence = probabilities[prediction]
    else:
        prediction = str(model.predict(X)[0])
        confidence = 1.0
        probabilities = {prediction: 1.0}

    warnings, severe = _health_indicators(row)

    # Committee safety rule: one mild feeding/behavior change by itself is not
    # sufficient evidence to label an animal potentially unhealthy.
    mild_only = len(warnings) == 1 and not severe
    feeding_only = bool(warnings) and set(warnings).issubset({'appetite_reduced', 'appetite_absent'}) and not severe
    if (mild_only and warnings[0] in {'activity_reduced', 'rumination_reduced'}) or feeding_only:
        prediction = 'Healthy'
        confidence = max(float(probabilities.get('Healthy', 0.0)), 0.60)

    # Severe vital/behavioral findings override a weak model vote and require review.
    if severe and prediction == 'Healthy':
        prediction = 'Potentially Unhealthy'
        confidence = max(float(probabilities.get('Potentially Unhealthy', 0.0)), 0.70)

    unhealthy_probability = float(probabilities.get('Potentially Unhealthy', 1.0 if prediction == 'Potentially Unhealthy' else 0.0))
    review_required = prediction == 'Potentially Unhealthy' or bool(severe)

    meta = _meta(HEALTH_SCREEN_META)
    return {
        'screening_type': 'stage1_health',
        'prediction': prediction,
        'confidence': float(confidence),
        'confidence_band': _confidence_band(confidence),
        'probabilities': probabilities,
        'risk_score': round(unhealthy_probability * 100, 1),
        'review_required': review_required,
        'indicator_flags': warnings,
        'severe_flags': severe,
        'model_name': meta.get('model_name', 'FarmGuardAI Stage-1 Random Forest'),
        'model_version': meta.get('version', 'unknown'),
        'model_source': meta.get('source', 'unknown'),
        'dataset_is_synthetic': bool(meta.get('dataset_is_synthetic', False)),
        'clinical_validation': bool(meta.get('clinical_validation', False)),
        'inputs_used': row,
        'explanation': (
            'Multiple health indicators were evaluated. Veterinary review is recommended.'
            if review_required
            else 'No combined abnormal pattern was detected by the Stage-1 screening model.'
        ),
    }


def disease_stage2_status():
    meta = _meta(DISEASE_STAGE2_META)
    if not DISEASE_STAGE2_PATH.exists():
        return {'enabled': False, 'reason': 'No verified Stage-2 disease model is installed.'}
    if not _stage2_eligible(meta):
        return {'enabled': False, 'reason': 'Installed Stage-2 model is not marked as trained on verified non-synthetic labels.'}
    return {'enabled': True, 'metadata': meta}


def predict_disease_stage2(features):
    status = disease_stage2_status()
    if not status.get('enabled'):
        return status
    bundle = _load_disease_model()
    if bundle is None:
        return {'enabled': False, 'reason': 'Stage-2 disease model file is unavailable.'}
    model = bundle['pipeline']
    fields = bundle.get('features', [])
    import pandas as pd
    row = {k: features.get(k) for k in fields}
    X = pd.DataFrame([row], columns=fields)
    pred = str(model.predict(X)[0])
    probs = {}
    conf = 1.0
    if hasattr(model, 'predict_proba'):
        p = model.predict_proba(X)[0]
        classifier = model.named_steps.get('classifier') if hasattr(model, 'named_steps') else None
        labels = [str(x) for x in getattr(classifier, 'classes_', range(len(p)))]
        probs = {labels[i]: float(p[i]) for i in range(len(p))}
        conf = max(probs.values())
    return {
        'enabled': True,
        'prediction': pred,
        'confidence': float(conf),
        'probabilities': probs,
        'model_name': status['metadata'].get('model_name', 'Stage-2 disease model'),
        'model_version': status['metadata'].get('version', 'unknown'),
    }


def _normalized_entropy(probabilities):
    p = np.asarray(probabilities, dtype='float64')
    p = np.clip(p, 1e-12, 1.0)
    entropy = float(-(p * np.log(p)).sum())
    max_entropy = math.log(len(p)) if len(p) > 1 else 1.0
    return float(entropy / max_entropy) if max_entropy else 0.0


def _image_quality(image):
    from PIL import ImageFilter, ImageStat

    width, height = image.size
    gray = image.convert('L')
    stat = ImageStat.Stat(gray)
    brightness = float(stat.mean[0])
    contrast = float(stat.stddev[0])
    edges = gray.filter(ImageFilter.FIND_EDGES)
    sharpness = float(ImageStat.Stat(edges).var[0])

    issues = []
    if min(width, height) < Config.VISION_MIN_SIDE:
        issues.append('low_resolution')
    if brightness < 25:
        issues.append('too_dark')
    elif brightness > 235:
        issues.append('overexposed')
    if contrast < 10:
        issues.append('low_contrast')
    if sharpness < 20:
        issues.append('possibly_blurry')

    severe_quality = any(x in issues for x in {'low_resolution', 'too_dark', 'overexposed'})
    return {
        'width': width,
        'height': height,
        'brightness': round(brightness, 2),
        'contrast': round(contrast, 2),
        'sharpness_proxy': round(sharpness, 2),
        'issues': issues,
        'acceptable': not severe_quality,
    }


def analyze_image(path):
    if not VISION_PATH.exists():
        raise RuntimeError('Cattle/buffalo disease MobileNetV2 is not trained yet')

    from PIL import Image, UnidentifiedImageError

    path = Path(path)
    try:
        with Image.open(path) as opened:
            opened.verify()
        image = Image.open(path).convert('RGB')
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError('Uploaded file is not a valid supported image.') from exc

    quality = _image_quality(image)
    original_size = image.size
    # Training used tf image_dataset_from_directory(image_size=(224,224)), so
    # inference intentionally mirrors that direct resize. The saved model already
    # contains MobileNetV2 preprocessing; do NOT preprocess a second time here.
    image = image.resize((224, 224))
    arr = np.asarray(image, dtype='float32')

    model = _load_vision_model()
    meta = _meta(VISION_META)
    labels = list(meta.get('classes', []))
    probs = np.asarray(model.predict(np.expand_dims(arr, 0), verbose=0)[0], dtype='float64')
    if len(probs) == 0:
        raise RuntimeError('Vision model returned no class probabilities.')
    if len(labels) != len(probs):
        raise RuntimeError('Vision model class count does not match metadata class count.')

    order = np.argsort(probs)[::-1]
    top_i = int(order[0])
    second_i = int(order[1]) if len(order) > 1 else top_i
    raw_label = labels[top_i]
    confidence = float(probs[top_i])
    margin = float(probs[top_i] - probs[second_i]) if len(order) > 1 else 1.0
    entropy = _normalized_entropy(probs)

    uncertainty_reasons = []
    if confidence < Config.VISION_MIN_CONFIDENCE:
        uncertainty_reasons.append('confidence_below_threshold')
    if margin < Config.VISION_MIN_MARGIN:
        uncertainty_reasons.append('top_two_classes_too_close')
    if entropy > Config.VISION_MAX_ENTROPY:
        uncertainty_reasons.append('prediction_distribution_too_uncertain')
    if not quality['acceptable']:
        uncertainty_reasons.append('image_quality_not_sufficient')

    review_required = bool(uncertainty_reasons)
    prediction = 'Review Required' if review_required else raw_label
    image_sha256 = hashlib.sha256(path.read_bytes()).hexdigest()

    explanation = {'status': 'unavailable', 'note': 'Explanation unavailable; screening result is unchanged.'}
    try:
        from .gradcam_phase4 import explain
        explanation = explain(model, arr, probs, top_i, raw_label)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Optional Grad-CAM explanation failed')

    return {
        'gradcam': explanation,
        'screening_type': 'vision',
        'prediction': prediction,
        'raw_prediction': raw_label,
        'confidence': confidence,
        'confidence_band': _confidence_band(confidence),
        'probabilities': {labels[j]: float(probs[j]) for j in range(len(probs))},
        'top2_margin': margin,
        'normalized_entropy': entropy,
        'review_required': review_required,
        'review_reasons': uncertainty_reasons,
        'image_quality': quality,
        'image_sha256': image_sha256,
        'original_image_size': list(original_size),
        'model_name': meta.get('model_name', 'MobileNetV2'),
        'model_version': meta.get('version', 'unknown'),
        'model_source': meta.get('source', 'unknown'),
        'clinical_validation': bool(meta.get('clinical_validation', False)),
        'decision_support_only': bool(meta.get('decision_support_only', True)),
        'scope_note': 'Classifier supports FMD, IBK, LSD and Normal visual screening. It does not prove diagnosis or verify that an arbitrary upload is cattle/buffalo.',
    }


def risk_for(result):
    pred = str(result.get('prediction') or '').strip().lower()
    raw_pred = str(result.get('raw_prediction') or pred).strip().lower()
    confidence = float(result.get('confidence') or 0)

    if pred == 'healthy':
        if result.get('severe_flags'):
            return 'HIGH'
        return 'LOW'

    if pred == 'potentially unhealthy':
        if result.get('severe_flags') or confidence >= 0.90:
            return 'HIGH'
        return 'MEDIUM'

    if pred == 'review required' or result.get('review_required'):
        return 'MEDIUM'

    if raw_pred in {'normal', 'healthy', 'no disease', 'none'}:
        return 'LOW'

    high_severity = {'anthrax', 'blackleg', 'foot and mouth', 'fmd', 'lumpy virus', 'lumpy skin disease', 'lsd'}
    medium_severity = {'ibk', 'pneumonia'}
    if raw_pred in high_severity:
        return 'HIGH' if confidence >= 0.70 else 'MEDIUM'
    if raw_pred in medium_severity:
        return 'MEDIUM'
    return 'HIGH' if confidence >= 0.85 else 'MEDIUM'
