"""Reproducible FarmGuardAI MobileNetV2 training pipeline.

Features:
- cattle disease classes only: FMD, IBK, LSD, Normal
- corrupt-image filtering
- exact SHA-256 duplicate removal before splitting
- stratified train/validation/test split (70/15/15)
- class weights
- ImageNet MobileNetV2 transfer learning + fine tuning
- embedded MobileNetV2 preprocessing in the saved model
- held-out test accuracy, balanced accuracy, macro-F1, per-class report and confusion matrix

This is research/FYP decision support and is not clinical validation.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from PIL import Image
from sklearn.metrics import accuracy_score, balanced_accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import train_test_split
from sklearn.utils.class_weight import compute_class_weight

ROOT = Path(__file__).resolve().parents[1]
MODEL_DIR = ROOT / 'models'
MODEL_DIR.mkdir(exist_ok=True)
MODEL_PATH = MODEL_DIR / 'cattle_mobilenetv2.keras'
META_PATH = MODEL_DIR / 'cattle_mobilenetv2.metadata.json'
SUPPORTED_CLASSES = ['FMD', 'IBK', 'LSD', 'Normal']
IMAGE_EXTS = {'.jpg', '.jpeg', '.png', '.webp'}


def resolve_root(args):
    if args.data_dir:
        return Path(args.data_dir)
    import kagglehub
    return Path(kagglehub.dataset_download(args.kaggle_dataset))


def find_class_root(root: Path):
    candidates = []
    for p in [root] + [x for x in root.rglob('*') if x.is_dir()]:
        try:
            dirs = [x for x in p.iterdir() if x.is_dir()]
        except OSError:
            continue
        names = {d.name.lower(): d for d in dirs}
        hits = sum(1 for c in SUPPORTED_CLASSES if c.lower() in names)
        if hits >= 3:
            candidates.append((hits, p))
    if not candidates:
        raise FileNotFoundError(f'Could not locate class folders {SUPPORTED_CLASSES} below {root}')
    return max(candidates, key=lambda x: x[0])[1]


def scan_and_deduplicate(class_root: Path):
    records = []
    seen = {}
    duplicates = 0
    corrupt = 0
    counts = {c: 0 for c in SUPPORTED_CLASSES}

    lookup = {p.name.lower(): p for p in class_root.iterdir() if p.is_dir()}
    for label in SUPPORTED_CLASSES:
        folder = lookup.get(label.lower())
        if folder is None:
            raise FileNotFoundError(f'Missing required class folder: {label}')
        for path in sorted(p for p in folder.rglob('*') if p.is_file() and p.suffix.lower() in IMAGE_EXTS):
            try:
                with Image.open(path) as im:
                    im.verify()
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
            except Exception:
                corrupt += 1
                continue
            if digest in seen:
                duplicates += 1
                continue
            seen[digest] = str(path)
            records.append((str(path), label, digest))
            counts[label] += 1
    return records, counts, duplicates, corrupt


def stratified_split(records, seed=42):
    paths = np.asarray([r[0] for r in records])
    labels = np.asarray([r[1] for r in records])
    hashes = np.asarray([r[2] for r in records])

    train_p, temp_p, train_y, temp_y, train_h, temp_h = train_test_split(
        paths, labels, hashes, test_size=.30, random_state=seed, stratify=labels
    )
    val_p, test_p, val_y, test_y, val_h, test_h = train_test_split(
        temp_p, temp_y, temp_h, test_size=.50, random_state=seed, stratify=temp_y
    )
    return {
        'train': (train_p, train_y, train_h),
        'validation': (val_p, val_y, val_h),
        'test': (test_p, test_y, test_h),
    }


def build_dataset(tf, paths, labels, class_to_index, batch_size, training=False, seed=42):
    y = np.asarray([class_to_index[x] for x in labels], dtype='int32')
    ds = tf.data.Dataset.from_tensor_slices((paths.tolist(), y))
    if training:
        ds = ds.shuffle(min(len(paths), 10000), seed=seed, reshuffle_each_iteration=True)

    def load_image(path, label):
        data = tf.io.read_file(path)
        image = tf.io.decode_image(data, channels=3, expand_animations=False)
        image.set_shape([None, None, 3])
        image = tf.image.resize(image, [224, 224], method='bilinear')
        image = tf.cast(image, tf.float32)
        return image, tf.one_hot(label, len(SUPPORTED_CLASSES))

    return ds.map(load_image, num_parallel_calls=tf.data.AUTOTUNE).batch(batch_size).prefetch(tf.data.AUTOTUNE)


def build_model(tf):
    augmentation = tf.keras.Sequential([
        tf.keras.layers.RandomFlip('horizontal'),
        tf.keras.layers.RandomRotation(.06),
        tf.keras.layers.RandomZoom(.08),
        tf.keras.layers.RandomContrast(.08),
    ], name='augmentation')
    base = tf.keras.applications.MobileNetV2(weights='imagenet', include_top=False, input_shape=(224, 224, 3))
    base.trainable = False

    image = tf.keras.Input((224, 224, 3), name='image')
    x = augmentation(image)
    # This preprocessing becomes part of the saved Functional model. Inference must
    # therefore pass RGB float32 0-255 pixels without calling preprocess_input again.
    x = tf.keras.applications.mobilenet_v2.preprocess_input(x)
    x = base(x, training=False)
    x = tf.keras.layers.GlobalAveragePooling2D()(x)
    x = tf.keras.layers.Dropout(.30)(x)
    output = tf.keras.layers.Dense(len(SUPPORTED_CLASSES), activation='softmax', name='disease_class')(x)
    model = tf.keras.Model(image, output, name='FarmGuardAI_MobileNetV2')
    return model, base


def callbacks(tf):
    return [
        tf.keras.callbacks.EarlyStopping(monitor='val_loss', patience=3, restore_best_weights=True),
        tf.keras.callbacks.ReduceLROnPlateau(monitor='val_loss', patience=2, factor=.3, min_lr=1e-7),
    ]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-dir')
    ap.add_argument('--kaggle-dataset', default='ahanafferdous/cattle-disease-dataset-v2')
    ap.add_argument('--epochs', type=int, default=10)
    ap.add_argument('--fine-tune-epochs', type=int, default=8)
    ap.add_argument('--batch-size', type=int, default=32)
    ap.add_argument('--seed', type=int, default=42)
    args = ap.parse_args()

    import tensorflow as tf

    root = resolve_root(args)
    class_root = find_class_root(root)
    records, counts, duplicates, corrupt = scan_and_deduplicate(class_root)
    if len(records) < 100:
        raise RuntimeError(f'Only {len(records)} valid unique images found; refusing to train.')
    splits = stratified_split(records, args.seed)
    class_to_index = {name: i for i, name in enumerate(SUPPORTED_CLASSES)}

    train_p, train_y, _ = splits['train']
    val_p, val_y, _ = splits['validation']
    test_p, test_y, _ = splits['test']
    train_ds = build_dataset(tf, train_p, train_y, class_to_index, args.batch_size, True, args.seed)
    val_ds = build_dataset(tf, val_p, val_y, class_to_index, args.batch_size, False, args.seed)
    test_ds = build_dataset(tf, test_p, test_y, class_to_index, args.batch_size, False, args.seed)

    encoded_train = np.asarray([class_to_index[x] for x in train_y])
    weights = compute_class_weight('balanced', classes=np.arange(len(SUPPORTED_CLASSES)), y=encoded_train)
    class_weights = {i: float(w) for i, w in enumerate(weights)}

    model, base = build_model(tf)
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss='categorical_crossentropy', metrics=['accuracy'])
    h1 = model.fit(train_ds, validation_data=val_ds, epochs=args.epochs, class_weight=class_weights, callbacks=callbacks(tf))

    base.trainable = True
    for layer in base.layers[:-35]:
        layer.trainable = False
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-5), loss='categorical_crossentropy', metrics=['accuracy'])
    h2 = model.fit(train_ds, validation_data=val_ds, epochs=args.fine_tune_epochs, class_weight=class_weights, callbacks=callbacks(tf))

    probabilities = model.predict(test_ds, verbose=1)
    y_true = np.asarray([class_to_index[x] for x in test_y])
    y_pred = probabilities.argmax(axis=1)
    labels_idx = list(range(len(SUPPORTED_CLASSES)))

    metrics = {
        'accuracy': float(accuracy_score(y_true, y_pred)),
        'balanced_accuracy': float(balanced_accuracy_score(y_true, y_pred)),
        'macro_f1': float(f1_score(y_true, y_pred, average='macro')),
        'classification_report': classification_report(
            y_true, y_pred, labels=labels_idx, target_names=SUPPORTED_CLASSES, output_dict=True, zero_division=0
        ),
        'confusion_matrix': confusion_matrix(y_true, y_pred, labels=labels_idx).tolist(),
        'test_samples': int(len(y_true)),
    }

    model.save(MODEL_PATH)
    version = datetime.now(timezone.utc).strftime('%Y.%m.%d-%H%M%S')
    metadata = {
        'model_name': 'FarmGuardAI MobileNetV2 Cattle Disease Classifier',
        'version': version,
        'source': f'Kaggle:{args.kaggle_dataset}' if not args.data_dir else f'Local:{root}',
        'dataset_root': str(root),
        'classes': SUPPORTED_CLASSES,
        'supported_species': ['CATTLE'],
        'buffalo_external_validation': False,
        'class_counts_after_dedup': counts,
        'total_unique_images': len(records),
        'duplicates_removed': duplicates,
        'corrupt_images_removed': corrupt,
        'splits': {k: len(v[0]) for k, v in splits.items()},
        'image_size': [224, 224],
        'architecture': 'MobileNetV2 ImageNet transfer learning + fine tuning',
        'preprocessing': 'Embedded MobileNetV2 preprocess_input in the saved model; inference supplies RGB float32 0-255 pixels.',
        'training': {
            'head_epochs_requested': args.epochs,
            'fine_tune_epochs_requested': args.fine_tune_epochs,
            'head_epochs_ran': len(h1.history.get('loss', [])),
            'fine_tune_epochs_ran': len(h2.history.get('loss', [])),
            'class_weights': {SUPPORTED_CLASSES[i]: class_weights[i] for i in range(len(SUPPORTED_CLASSES))},
            'seed': args.seed,
        },
        'test_metrics': metrics,
        'clinical_validation': False,
        'decision_support_only': True,
        'deployment_note': 'Cattle-trained disease image model. Buffalo visual predictions require independent validation and are routed to review by the application.',
    }
    META_PATH.write_text(json.dumps(metadata, indent=2), encoding='utf-8')

    manifest = {
        split: [
            {'path': str(Path(p).relative_to(root)) if Path(p).is_relative_to(root) else str(p), 'label': str(y), 'sha256': str(h)}
            for p, y, h in zip(*values)
        ]
        for split, values in splits.items()
    }
    (MODEL_DIR / 'vision_split_manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')

    print(json.dumps(metrics, indent=2))
    print('Saved:', MODEL_PATH)
    print('Saved:', META_PATH)


if __name__ == '__main__':
    main()
