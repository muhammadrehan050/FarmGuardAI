import os
from datetime import timedelta
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parents[1]


class Config:
    SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-change-me-use-env-in-production-32plus')
    JWT_SECRET_KEY = os.getenv('JWT_SECRET_KEY', 'dev-jwt-secret-change-me-use-env-in-production-32plus')
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(hours=int(os.getenv('JWT_ACCESS_TOKEN_HOURS', '24')))
    MONGO_URI = os.getenv('MONGO_URI', 'mongodb://localhost:27017/farmguard')
    CORS_ORIGINS = [
        x.strip()
        for x in os.getenv('CORS_ORIGINS', 'http://localhost:5173').split(',')
        if x.strip()
    ]
    MAX_CONTENT_LENGTH = int(os.getenv('MAX_IMAGE_MB', '8')) * 1024 * 1024
    MODEL_DIR = BASE_DIR / 'models'
    UPLOAD_DIR = BASE_DIR / 'uploads'

    # System bootstrap accounts. Leave passwords blank to disable automatic creation.
    ADMIN_NAME = os.getenv('ADMIN_NAME', 'FarmGuardAI Admin')
    ADMIN_EMAIL = os.getenv('ADMIN_EMAIL', '').strip().lower()
    ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', '')

    # AI decision-support thresholds. These are conservative defaults and are not
    # a substitute for veterinary validation/calibration on deployment data.
    VISION_MIN_CONFIDENCE = float(os.getenv('VISION_MIN_CONFIDENCE', '0.70'))
    VISION_MIN_MARGIN = float(os.getenv('VISION_MIN_MARGIN', '0.20'))
    VISION_MAX_ENTROPY = float(os.getenv('VISION_MAX_ENTROPY', '0.78'))
    VISION_MIN_SIDE = int(os.getenv('VISION_MIN_SIDE', '160'))

    # Phase 3 geospatial defaults. These are operational defaults only; deployments
    # can override them in .env or through the Admin Geo settings API/UI.
    GEO_MAX_GPS_ACCURACY_M = float(os.getenv('GEO_MAX_GPS_ACCURACY_M', '250'))
    GEO_DEFAULT_VET_RADIUS_KM = float(os.getenv('GEO_DEFAULT_VET_RADIUS_KM', '50'))
    GEO_MAX_VET_RADIUS_KM = float(os.getenv('GEO_MAX_VET_RADIUS_KM', '250'))
    GEO_RISK_RADIUS_KM = float(os.getenv('GEO_RISK_RADIUS_KM', '10'))
    GEO_RISK_WINDOW_DAYS = int(os.getenv('GEO_RISK_WINDOW_DAYS', '30'))
    GEO_RISK_MEDIUM_COUNT = int(os.getenv('GEO_RISK_MEDIUM_COUNT', '1'))
    GEO_RISK_HIGH_COUNT = int(os.getenv('GEO_RISK_HIGH_COUNT', '3'))
    GEO_ALERT_RADIUS_KM = float(os.getenv('GEO_ALERT_RADIUS_KM', '10'))

    # Zero-billing external veterinary discovery using OpenStreetMap/Overpass.
    # Public Overpass instances are suitable for low-volume FYP/testing. Commercial
    # deployments should point OVERPASS_API_URLS to a managed or self-hosted service.
    EXTERNAL_VET_PROVIDER = os.getenv('EXTERNAL_VET_PROVIDER', 'osm_overpass').strip().lower()
    OSM_VET_SEARCH_RADIUS_KM = min(50.0, max(0.2, float(os.getenv('OSM_VET_SEARCH_RADIUS_KM', '30'))))
    OSM_VET_MAX_RESULTS = min(50, max(1, int(os.getenv('OSM_VET_MAX_RESULTS', '15'))))
    OVERPASS_API_URLS = os.getenv(
        'OVERPASS_API_URLS',
        'https://overpass-api.de/api/interpreter;https://overpass.private.coffee/api/interpreter;https://maps.vk.com/osm/tools/overpass/api/interpreter',
    ).strip()
    OVERPASS_TIMEOUT_SECONDS = min(30.0, max(3.0, float(os.getenv('OVERPASS_TIMEOUT_SECONDS', '12'))))
    OVERPASS_CACHE_TTL_SECONDS = min(3600, max(0, int(os.getenv('OVERPASS_CACHE_TTL_SECONDS', '300'))))
    OVERPASS_USER_AGENT = os.getenv('OVERPASS_USER_AGENT', 'FarmGuardAI/1.0 veterinary-discovery').strip()

