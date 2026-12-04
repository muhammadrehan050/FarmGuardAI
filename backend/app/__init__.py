def create_app():
    # Lazy imports keep ML/training modules independently testable without requiring
    # the entire web stack to be imported first.
    from flask import Flask
    from flask_cors import CORS
    from flask_jwt_extended import JWTManager
    from .config import Config
    from .db import init_db
    from .routes import api

    app = Flask(__name__)
    app.config.from_object(Config)
    CORS(app, origins=Config.CORS_ORIGINS, supports_credentials=True)
    jwt = JWTManager(app)

    @jwt.expired_token_loader
    def _expired(jwt_header, jwt_payload):
        return {'msg': 'Token has expired'}, 401

    @jwt.invalid_token_loader
    def _invalid(reason):
        return {'msg': f'Invalid token: {reason}'}, 401

    @jwt.unauthorized_loader
    def _missing(reason):
        return {'msg': f'Authorization required: {reason}'}, 401

    init_db(app)
    app.register_blueprint(api, url_prefix='/api')
    return app
