"""Optional Stage-2 disease classifier trainer.

This trainer intentionally requires an explicit CSV and --verified-labels flag. It
will not train from the old synthetic livestock symptom dataset. The resulting model
is still decision-support only; 'verified' here means the labels were verified in the
provided research dataset, not that the model is clinically validated.
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import GradientBoostingClassifier
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / 'models'
MODEL_PATH = MODEL_DIR / 'disease_stage2.joblib'
META_PATH = MODEL_DIR / 'disease_stage2.metadata.json'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', required=True)
    ap.add_argument('--target', default='Disease')
    ap.add_argument('--verified-labels', action='store_true', required=True)
    args = ap.parse_args()

    path = Path(args.csv)
    df = pd.read_csv(path).dropna(subset=[args.target]).copy()
    if args.target not in df.columns:
        raise ValueError(f'Target {args.target!r} is not present in the CSV.')

    features = [c for c in df.columns if c != args.target]
    if not features:
        raise ValueError('No Stage-2 features found.')
    categorical = [c for c in features if df[c].dtype == 'object']
    numeric = [c for c in features if c not in categorical]

    X_train, X_test, y_train, y_test = train_test_split(
        df[features], df[args.target].astype(str), test_size=.2, random_state=42,
        stratify=df[args.target].astype(str),
    )
    pre = ColumnTransformer([
        ('cat', OneHotEncoder(handle_unknown='ignore'), categorical),
        ('num', 'passthrough', numeric),
    ])
    pipe = Pipeline([('preprocessor', pre), ('classifier', GradientBoostingClassifier(random_state=42))])
    pipe.fit(X_train, y_train)
    pred = pipe.predict(X_test)
    classes = sorted(df[args.target].astype(str).unique())

    joblib.dump({'pipeline': pipe, 'features': features}, MODEL_PATH, compress=3)
    meta = {
        'model_name': 'Stage-2 Gradient Boosting Disease Classifier',
        'version': datetime.now(timezone.utc).strftime('%Y.%m.%d-%H%M%S'),
        'source': f'Local:{path.name}',
        'dataset_is_synthetic': False,
        'training_labels_verified': True,
        'clinical_validation': False,
        'decision_support_only': True,
        'features': features,
        'classes': classes,
        'test_metrics': {
            'accuracy': float(accuracy_score(y_test, pred)),
            'macro_f1': float(f1_score(y_test, pred, average='macro')),
            'classification_report': classification_report(y_test, pred, output_dict=True, zero_division=0),
            'confusion_matrix': confusion_matrix(y_test, pred, labels=classes).tolist(),
        },
    }
    META_PATH.write_text(json.dumps(meta, indent=2), encoding='utf-8')
    print(json.dumps(meta['test_metrics'], indent=2))


if __name__ == '__main__':
    main()
