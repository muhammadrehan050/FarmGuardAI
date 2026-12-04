"""Dependency-light Phase 1/2 validation.

Runs without Flask/Mongo/TensorFlow by exercising the real Stage-1 model, the vision
post-processing path with deterministic fake probabilities, Keras artifact structure,
and static Phase-2 API/frontend contracts.
"""
from pathlib import Path
import sys
from zipfile import ZipFile
import json
import tempfile

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT.parent
sys.path.insert(0, str(ROOT))

from app import ml


def check(name, condition, details=''):
    if not condition:
        raise AssertionError(f'{name} FAILED: {details}')
    print(f'PASS  {name}' + (f' — {details}' if details else ''))


def health_cases():
    healthy = dict(
        Species='Cattle', Age=4, Temperature=38.6, Heart_Rate=65, Respiration_Rate=22,
        Appetite='normal', Activity='normal', Milk_Yield_Change='normal',
        Water_Intake='normal', Weight_Change='stable', Body_Condition='normal', Rumination='normal',
    )
    appetite_only = {**healthy, 'Appetite': 'reduced'}
    no_appetite_only = {**healthy, 'Appetite': 'none'}
    severe = dict(
        Species='Buffalo', Age=5, Temperature=41.2, Heart_Rate=125, Respiration_Rate=65,
        Appetite='none', Activity='lethargic', Milk_Yield_Change='major_drop',
        Water_Intake='reduced', Weight_Change='loss', Body_Condition='thin', Rumination='absent',
    )
    h = ml.predict_health_screening(healthy)
    a = ml.predict_health_screening(appetite_only)
    n = ml.predict_health_screening(no_appetite_only)
    s = ml.predict_health_screening(severe)
    check('Stage1 healthy case', h['prediction'] == 'Healthy', str(h['probabilities']))
    check('Single mild appetite change is not enough', a['prediction'] == 'Healthy', str(a['indicator_flags']))
    check('No appetite alone is not enough', n['prediction'] == 'Healthy', str(n['indicator_flags']))
    check('Multi-indicator severe case', s['prediction'] == 'Potentially Unhealthy', str(s['severe_flags']))
    check('Severe case risk is HIGH', ml.risk_for(s) == 'HIGH', ml.risk_for(s))
    meta = json.loads(ml.HEALTH_SCREEN_META.read_text())
    check('Stage1 holdout macro-F1 >= 0.90', meta['test_metrics']['macro_f1'] >= .90, f"{meta['test_metrics']['macro_f1']:.4f} (synthetic bootstrap)")
    check('Stage1 has multiple indicators', len(meta['features']) >= 10, str(meta['features']))
    check('Stage1 synthetic disclosure', meta['dataset_is_synthetic'] is True)


def keras_artifact():
    meta = json.loads(ml.VISION_META.read_text())
    check('Vision classes exact', meta['classes'] == ['FMD', 'IBK', 'LSD', 'Normal'], str(meta['classes']))
    check('Vision test accuracy >= 0.95', meta['test_metrics']['accuracy'] >= .95, f"{meta['test_metrics']['accuracy']:.4f}")
    check('Vision test macro-F1 >= 0.95', meta['test_metrics']['macro_f1'] >= .95, f"{meta['test_metrics']['macro_f1']:.4f}")
    with ZipFile(ml.VISION_PATH) as z:
        cfg = json.loads(z.read('config.json'))
    top = [(x.get('name'), x.get('class_name')) for x in cfg['config']['layers']]
    names = {x[0] for x in top}
    classes = {x[1] for x in top}
    check('Saved vision model contains MobileNetV2', 'mobilenetv2_1.00_224' in names, str(top[:8]))
    check('Saved vision model embeds preprocessing ops', 'TrueDivide' in classes and 'Subtract' in classes, str(top[:8]))
    dense = next(x for x in cfg['config']['layers'] if x.get('name') == 'disease_class')
    check('Vision output head has four classes', dense['config'].get('units') == 4, str(dense['config'].get('units')))
    source = (ROOT / 'app' / 'ml.py').read_text()
    check('No double external MobileNet preprocessing', 'mobilenet_v2.preprocess_input(arr)' not in source)
    check('Vision cattle-only validation is disclosed', meta.get('supported_species') == ['CATTLE'])


class FakeModel:
    def __init__(self, probs):
        self.probs = np.asarray([probs], dtype='float32')
    def predict(self, arr, verbose=0):
        return self.probs


def vision_policy():
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / 'ok.jpg'
        # textured enough to pass basic image-quality checks
        rng = np.random.default_rng(7)
        Image.fromarray(rng.integers(40, 210, size=(320, 320, 3), dtype=np.uint8)).save(p)

        ml._VISION_MODEL = FakeModel([0.01, 0.01, 0.96, 0.02])
        r = ml.analyze_image(p)
        check('High-confidence LSD vision result', r['prediction'] == 'LSD', str(r['probabilities']))
        check('High-confidence disease risk HIGH', ml.risk_for(r) == 'HIGH', ml.risk_for(r))

        ml._VISION_MODEL = FakeModel([0.31, 0.28, 0.22, 0.19])
        r2 = ml.analyze_image(p)
        check('Uncertain vision held for review', r2['prediction'] == 'Review Required', str(r2['review_reasons']))
        check('Uncertain vision creates MEDIUM review risk', ml.risk_for(r2) == 'MEDIUM', ml.risk_for(r2))

        low = Path(td) / 'low.jpg'
        Image.fromarray(np.full((80, 80, 3), 120, dtype=np.uint8)).save(low)
        ml._VISION_MODEL = FakeModel([0.01, 0.01, 0.97, 0.01])
        r3 = ml.analyze_image(low)
        check('Low-resolution image forced to review', r3['prediction'] == 'Review Required', str(r3['review_reasons']))

    ml._VISION_MODEL = None


def stage2_gate():
    st = ml.disease_stage2_status()
    check('Stage2 does not use old synthetic disease model', st['enabled'] is False, str(st))
    tab = ml.tabular_status()
    legacy = tab.get('legacy_disease_model')
    check('Legacy synthetic disease model explicitly disabled', not legacy or legacy.get('enabled') is False)


def phase2_static_contract():
    routes = (ROOT / 'app' / 'routes.py').read_text()
    required = [
        '/vet/cases', '/vet/cases/<case_id>/claim', '/vet/cases/<case_id>/review',
        '/vet/verified-labels', '/admin/users', '/admin/cases', '/admin/alerts',
        '/admin/verified-labels', '/admin/models', '/auth/me',
    ]
    for endpoint in required:
        check(f'API contract {endpoint}', endpoint in routes)
    check('Role authorization decorator used', '@role_required' in routes)
    check('Veterinary verified-label persistence', 'verified_labels' in routes)
    check('AI-to-vet case creation', '_ensure_case' in routes)

    app = (PROJECT / 'frontend' / 'src' / 'App.tsx').read_text()
    for label in ['Farmer', 'Veterinarian', 'Vet Cases', 'Verified Labels', 'Users', 'AI Models']:
        check(f'Frontend Phase2 UI: {label}', label in app)


def main():
    print('FarmGuardAI — Phase 1/2 core validation')
    health_cases()
    keras_artifact()
    vision_policy()
    stage2_gate()
    phase2_static_contract()
    print('\nALL CORE VALIDATION CHECKS PASSED')


if __name__ == '__main__':
    main()
