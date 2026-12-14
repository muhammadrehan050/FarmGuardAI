"""Optional, bounded Grad-CAM explanation for existing vision inference."""
import base64
import io
import numpy as np


def explain(model, arr, expected, idx, label):
    import tensorflow as tf
    from PIL import Image
    gap = model.get_layer('global_average_pooling2d')
    dense = model.get_layer('disease_class')
    feature_model = tf.keras.Model(model.inputs, gap.input)
    features = feature_model(np.expand_dims(arr, 0), training=False)
    with tf.GradientTape() as tape:
        tape.watch(features)
        pooled = model.get_layer('dropout')(gap(features), training=False)
        logits = tf.linalg.matmul(pooled, dense.kernel) + dense.bias
        probs = tf.nn.softmax(logits)
        score = logits[0, idx]
    np.testing.assert_allclose(probs.numpy()[0], expected, rtol=1e-4, atol=1e-5)
    if int(tf.argmax(probs[0]).numpy()) != idx:
        raise RuntimeError('Explanation class differs from prediction')
    gradients = tape.gradient(score, features)
    if gradients is None:
        raise RuntimeError('Gradients unavailable')
    cam = tf.nn.relu(tf.reduce_sum(features[0] * tf.reduce_mean(gradients[0], axis=(0,1)), axis=-1)).numpy()
    if not np.isfinite(cam).all() or cam.max() <= 0:
        raise RuntimeError('No usable positive heatmap')
    cam /= cam.max()
    heat = np.asarray(Image.fromarray(cam.astype('float32')).resize((224,224), Image.Resampling.BILINEAR))
    alpha = np.clip(heat,0,1)[...,None]*.55
    rgb = np.stack([np.full_like(heat,255),220*(1-heat),np.zeros_like(heat)],axis=-1)
    overlay = Image.fromarray(np.uint8(np.clip(arr*(1-alpha)+rgb*alpha,0,255)))
    def encode(im):
        out = io.BytesIO()
        im.save(out,format='JPEG',quality=85)
        return 'data:image/jpeg;base64,' + base64.b64encode(out.getvalue()).decode('ascii')
    return {'status':'available','class':str(label),'heatmap_shape':list(cam.shape),
            'prediction_parity':'passed','clinical_validation':False,
            'input_image':encode(Image.fromarray(np.uint8(arr))), 'overlay':encode(overlay),
            'note':'Highlighted regions influenced the model class; they are not confirmed disease locations.'}
