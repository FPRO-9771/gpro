from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from web.extensions import db, migrate


def create_app(config_class=Config):
    """Application factory for creating Flask app instances."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Initialize extensions
    db.init_app(app)
    migrate.init_app(app, db)

    # Keep a SQLite database across restarts where the disk doesn't last
    from web import db_backup
    db_backup.init_app(app, db)

    # Cloud Run passes requests on as http; believe its word that they came in
    # as https, so the address we give fpro.team to send people back to is right
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    # Import and register blueprints inside factory to avoid circular imports
    from web.fpro_sign_in import fpro_sign_in
    from web.routes.auth import auth_bp
    from web.routes.main import main_bp
    from web.routes.parts import parts_bp
    from web.routes.projects import projects_bp
    from web.routes.onshape import onshape_bp
    from web.routes.prints import prints_bp
    from web.routes.settings import settings_bp
    from web.routes.api import api_bp
    from web.routes.oauth import oauth_bp
    from web.routes.mcp import mcp_bp
    from web.routes.guides import guides_bp
    from web.routes.helper import helper_bp

    app.register_blueprint(fpro_sign_in)   # signing in and out, at fpro.team
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(parts_bp, url_prefix='/parts')
    app.register_blueprint(projects_bp, url_prefix='/projects')
    app.register_blueprint(onshape_bp, url_prefix='/onshape')   # rough test
    app.register_blueprint(prints_bp, url_prefix='/prints')
    app.register_blueprint(settings_bp, url_prefix='/settings')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(oauth_bp)   # signing an AI app in to /mcp
    app.register_blueprint(helper_bp, url_prefix='/helper')   # the print helper on a lab computer
    app.register_blueprint(guides_bp, url_prefix='/guides')   # open to anyone, signed in or not
    app.register_blueprint(mcp_bp)     # Claude's way in: the ops on the MCP allow list

    # Every template can show who is signed in
    from web.auth import current_user
    from web.services.printer_service import PrinterService
    app.context_processor(lambda: {'current_user': current_user(), 'has_printers': PrinterService.any})

    return app


# Create app instance for gunicorn and flask CLI
app = create_app()

if __name__ == '__main__':
    app.run(debug=True, port=5001)
