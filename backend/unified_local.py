"""Local same-origin FarmGuard server; existing application factory stays intact."""
import os
from pathlib import Path
from threading import Thread
from flask import jsonify, request, send_from_directory, abort
from werkzeug.exceptions import HTTPException
from pymongo.errors import ConnectionFailure
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / '.env', override=False)
# Native Windows MongoDB, never the Docker-only service name.
os.environ['MONGO_URI'] = os.environ.get('FG_LOCAL_MONGO_URI', 'mongodb://127.0.0.1:27017/farmguard')
from app import create_app
from app import ml, routes
from app.db import db
import pymongo

app = create_app()
DIST = ROOT / 'frontend' / 'dist'
model_state = {'stage1': 'checking', 'vision': 'checking'}

# Use the already verified inference-only loading mode, without modifying model files.
def load_vision():
    if ml._VISION_MODEL is None:
        with ml._VISION_MODEL_LOCK:
            if ml._VISION_MODEL is None:
                import tensorflow as tf
                ml._VISION_MODEL = tf.keras.models.load_model(ml.VISION_PATH, compile=False)
    return ml._VISION_MODEL
ml._load_vision_model = load_vision

original_tabular = routes.tabular_status
original_vision = routes.vision_status

def tabular_status():
    result = original_tabular()
    result['ready'] = model_state['stage1'] == 'ready'
    result['stage1']['ready'] = result['ready']
    result['runtime_status'] = model_state['stage1']
    return result

def vision_status():
    result = original_vision()
    result['ready'] = model_state['vision'] == 'ready'
    result['runtime_status'] = model_state['vision']
    return result
routes.tabular_status = tabular_status
routes.vision_status = vision_status

def check_models():
    try:
        ml.predict_health_screening(dict(Species='cattle',Age=4,Temperature=38.5,Heart_Rate=65,Respiration_Rate=25,Appetite='normal',Activity='normal',Milk_Yield_Change='normal',Water_Intake='normal',Weight_Change='stable',Body_Condition='normal',Rumination='normal'))
        model_state['stage1'] = 'ready'
    except Exception:
        model_state['stage1'] = 'unavailable'
        app.logger.exception('Stage-1 smoke test failed')
    try:
        import numpy as np
        result = np.asarray(load_vision()(np.zeros((1,224,224,3),dtype=np.float32), training=False))
        if result.shape != (1,4) or not np.isfinite(result).all():
            raise ValueError('Invalid vision inference output')
        model_state['vision'] = 'ready'
    except Exception:
        model_state['vision'] = 'unavailable'
        app.logger.exception('Vision smoke test failed')

@app.get('/api/live')
def live():
    return jsonify(status='ok')

@app.get('/api/ready')
def ready():
    try:
        with pymongo.timeout(3):
            db().client.admin.command('ping')
        database = 'ready'
    except Exception:
        database = 'unavailable'
    frontend = 'ready' if (DIST / 'index.html').is_file() else 'unavailable'
    core = database == frontend == 'ready'
    status = 'ok' if core and all(v == 'ready' for v in model_state.values()) else 'degraded' if core else 'unavailable'
    return jsonify(status=status, database=database, frontend=frontend, models=dict(model_state)), 200 if core else 503

@app.errorhandler(ConnectionFailure)
def db_failure(error):
    app.logger.warning('Database connection unavailable')
    return jsonify(error='Database temporarily unavailable. Please try again after it reconnects.'), 503

@app.errorhandler(HTTPException)
def http_error(error):
    if request.path == '/api' or request.path.startswith('/api/'):
        return jsonify(error=error.description), error.code
    return error

@app.errorhandler(Exception)
def unexpected(error):
    app.logger.exception('Unexpected application error')
    return jsonify(error='Unexpected server error. Check the FarmGuard server log.'), 500

@app.get('/')
@app.get('/<path:path>')
def frontend(path=''):
    if path == 'api' or path.startswith('api/'):
        abort(404)
    if path and (DIST / path).is_file():
        return send_from_directory(DIST, path)
    if path.startswith('assets/') or Path(path).suffix:
        abort(404)
    if not (DIST / 'index.html').is_file():
        return 'Frontend build missing. Run unified launcher.', 503
    response = send_from_directory(DIST, 'index.html')
    response.headers['Cache-Control'] = 'no-cache'
    return response

if __name__ == '__main__':
    from waitress import serve
    Thread(target=check_models, daemon=True, name='model-validation').start()
    print('FarmGuardAI: http://127.0.0.1:5000', flush=True)
    serve(app, host='127.0.0.1', port=5000, threads=6, max_request_body_size=app.config['MAX_CONTENT_LENGTH'] + 1048576)
