import argparse
import json
import random
from datetime import datetime, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / 'models'
MODEL_DIR.mkdir(exist_ok=True)
MODEL_PATH = MODEL_DIR / 'stage1_health_screen.joblib'
META_PATH = MODEL_DIR / 'stage1_health_screen.metadata.json'

FEATURES = [
    'Species', 'Age', 'Temperature', 'Heart_Rate', 'Respiration_Rate',
    'Appetite', 'Activity', 'Milk_Yield_Change', 'Water_Intake',
    'Weight_Change', 'Body_Condition', 'Rumination',
]
CATS = [
    'Species', 'Appetite', 'Activity', 'Milk_Yield_Change', 'Water_Intake',
    'Weight_Change', 'Body_Condition', 'Rumination',
]
NUMS = ['Age', 'Temperature', 'Heart_Rate', 'Respiration_Rate']
TARGET = 'Health_Status'


def _bootstrap_dataset(n=16000, seed=42):
    """Engineering-only synthetic data for the FYP Stage-1 architecture.

    Labels are intentionally generated from multiple simultaneous health indicators.
    A single mild appetite/activity/rumination change is not enough to make an animal
    Potentially Unhealthy. This is NOT a clinically validated veterinary dataset.
    """
    rng = random.Random(seed)
    rows = []
    for _ in range(n):
        species = rng.choice(['CATTLE', 'BUFFALO'])
        age = round(rng.uniform(0.3, 14.0), 2)

        # Start with broadly normal physiology, then independently perturb indicators.
        temp = rng.gauss(38.6 if species == 'CATTLE' else 38.3, 0.35)
        hr = rng.gauss(66, 9)
        rr = rng.gauss(22, 5)
        appetite = rng.choices(['normal', 'reduced', 'none'], [0.72, 0.23, 0.05])[0]
        activity = rng.choices(['normal', 'reduced', 'lethargic'], [0.73, 0.22, 0.05])[0]
        milk = rng.choices(['not_applicable', 'normal', 'slight_drop', 'major_drop'], [0.28, 0.49, 0.18, 0.05])[0]
        water = rng.choices(['normal', 'reduced', 'increased'], [0.74, 0.14, 0.12])[0]
        weight = rng.choices(['stable', 'loss', 'gain'], [0.78, 0.17, 0.05])[0]
        body = rng.choices(['normal', 'thin', 'very_thin', 'overweight'], [0.75, 0.15, 0.04, 0.06])[0]
        rumination = rng.choices(['normal', 'reduced', 'absent'], [0.75, 0.20, 0.05])[0]

        # Occasionally inject stronger physiological disturbances.
        if rng.random() < 0.15:
            temp += rng.choice([-1.4, 1.6, 2.0])
        if rng.random() < 0.12:
            hr += rng.choice([-25, 32, 48])
        if rng.random() < 0.12:
            rr += rng.choice([-10, 20, 38])

        score = 0.0
        severe = False
        if temp < 37.2 or temp > 41.0:
            score += 3.0; severe = True
        elif temp < 37.8 or temp > 39.5:
            score += 1.4
        if hr < 35 or hr > 120:
            score += 3.0; severe = True
        elif hr < 45 or hr > 90:
            score += 1.2
        if rr < 8 or rr > 60:
            score += 3.0; severe = True
        elif rr < 10 or rr > 35:
            score += 1.2

        score += {'normal': 0, 'reduced': 0.8, 'none': 2.0}[appetite]
        score += {'normal': 0, 'reduced': 0.8, 'lethargic': 2.0}[activity]
        score += {'not_applicable': 0, 'normal': 0, 'slight_drop': 0.8, 'major_drop': 2.0}[milk]
        score += 0 if water == 'normal' else 0.8
        score += 1.0 if weight == 'loss' else 0
        score += {'normal': 0, 'thin': 0.8, 'very_thin': 2.0, 'overweight': 0.4}[body]
        score += {'normal': 0, 'reduced': 0.8, 'absent': 2.0}[rumination]

        mild_changes = sum([
            appetite == 'reduced', activity == 'reduced', milk == 'slight_drop',
            water != 'normal', weight == 'loss', body == 'thin', rumination == 'reduced',
        ])
        major_change = any([
            activity == 'lethargic', milk == 'major_drop',
            body == 'very_thin', rumination == 'absent',
        ])
        unhealthy = severe or major_change or score >= 2.6 or mild_changes >= 3

        # A little label noise prevents a trivially perfect classifier.
        if rng.random() < 0.025:
            unhealthy = not unhealthy

        rows.append({
            'Species': species,
            'Age': age,
            'Temperature': round(temp, 2),
            'Heart_Rate': round(hr, 1),
            'Respiration_Rate': round(rr, 1),
            'Appetite': appetite,
            'Activity': activity,
            'Milk_Yield_Change': milk,
            'Water_Intake': water,
            'Weight_Change': weight,
            'Body_Condition': body,
            'Rumination': rumination,
            TARGET: 'Potentially Unhealthy' if unhealthy else 'Healthy',
        })
    return pd.DataFrame(rows)


def load_data(csv_path=None, rows=16000, seed=42):
    if csv_path:
        df = pd.read_csv(csv_path)
        missing = [c for c in FEATURES + [TARGET] if c not in df.columns]
        if missing:
            raise ValueError(f'CSV is missing required columns: {missing}')
        return df[FEATURES + [TARGET]].dropna(subset=[TARGET]).copy(), False, f'Local:{Path(csv_path).name}'
    return _bootstrap_dataset(rows, seed), True, 'FarmGuardAI engineering bootstrap multi-indicator dataset'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', help='Verified CSV with the required Stage-1 columns and Health_Status target')
    ap.add_argument('--rows', type=int, default=16000)
    ap.add_argument('--seed', type=int, default=42)
    args = ap.parse_args()

    df, synthetic, source = load_data(args.csv, args.rows, args.seed)
    X = df[FEATURES]
    y = df[TARGET].astype(str)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=args.seed, stratify=y
    )

    pre = ColumnTransformer([
        ('cat', OneHotEncoder(handle_unknown='ignore'), CATS),
        ('num', 'passthrough', NUMS),
    ])
    clf = RandomForestClassifier(
        n_estimators=450,
        max_depth=18,
        min_samples_leaf=2,
        class_weight='balanced',
        random_state=args.seed,
        n_jobs=-1,
    )
    pipe = Pipeline([('preprocessor', pre), ('classifier', clf)])
    pipe.fit(X_train, y_train)
    pred = pipe.predict(X_test)

    labels = ['Healthy', 'Potentially Unhealthy']
    metrics = {
        'accuracy': float(accuracy_score(y_test, pred)),
        'balanced_accuracy': float(balanced_accuracy_score(y_test, pred)),
        'macro_f1': float(f1_score(y_test, pred, average='macro')),
        'classification_report': classification_report(y_test, pred, labels=labels, output_dict=True, zero_division=0),
        'confusion_matrix': confusion_matrix(y_test, pred, labels=labels).tolist(),
        'test_samples': int(len(y_test)),
    }

    joblib.dump({'pipeline': pipe, 'features': FEATURES, 'target': TARGET}, MODEL_PATH, compress=3)
    meta = {
        'project': 'FarmGuardAI',
        'model_name': 'Stage-1 Random Forest Health Screening',
        'model_type': 'Healthy vs Potentially Unhealthy',
        'version': datetime.now(timezone.utc).strftime('%Y.%m.%d-%H%M%S'),
        'trained_at_utc': datetime.now(timezone.utc).isoformat(),
        'source': source,
        'dataset_is_synthetic': synthetic,
        'clinical_validation': False,
        'decision_support_only': True,
        'supported_species': ['CATTLE', 'BUFFALO'],
        'features': FEATURES,
        'classes': labels,
        'rows': int(len(df)),
        'train_rows': int(len(X_train)),
        'test_rows': int(len(X_test)),
        'test_metrics': metrics,
        'committee_design': 'Stage 1 uses multiple physiological/behavioral indicators; a single mild appetite/activity change is insufficient by design.',
        'scikit_learn_version': sklearn.__version__,
        'warning': (
            'Engineering/FYP bootstrap model generated from synthetic multi-indicator data. '
            'Replace/retrain with verified labelled cattle/buffalo health data before clinical use.'
            if synthetic else
            'Research/FYP decision-support model. Independent veterinary validation remains required.'
        ),
    }
    META_PATH.write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in metrics.items() if k not in {'classification_report', 'confusion_matrix'}}, indent=2))
    print('Saved:', MODEL_PATH)
    print('Saved:', META_PATH)


if __name__ == '__main__':
    main()
