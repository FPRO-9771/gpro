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
    # as https, so the addresses we give Google for sign-in are right
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1)

    # Import and register blueprints inside factory to avoid circular imports
    from web.routes.auth import auth_bp
    from web.routes.main import main_bp
    from web.routes.parts import parts_bp
    from web.routes.settings import settings_bp
    from web.routes.api import api_bp
    from web.routes.oauth import oauth_bp
    from web.routes.mcp import mcp_bp
    from web.routes.agent import agent_bp
    from web.routes.machine import machine_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(parts_bp, url_prefix='/parts')
    app.register_blueprint(settings_bp, url_prefix='/settings')
    app.register_blueprint(api_bp, url_prefix='/api')
    app.register_blueprint(oauth_bp)   # signing an AI app in to /mcp
    app.register_blueprint(mcp_bp)     # Claude's way in: the ops on the MCP allow list
    app.register_blueprint(agent_bp, url_prefix='/agent')   # what the shop laptop installs
    app.register_blueprint(machine_bp, url_prefix='/cnc')   # the machine, as every computer sees it

    # Every template can show who is signed in, and ask how much of machine
    # control is switched on (asked only by pages that have the menu)
    from web.auth import current_user
    from web.services.machine_service import MachineService
    app.context_processor(lambda: {'current_user': current_user(),
                                   'machine_control': MachineService.control})

    from web import cli
    cli.init_app(app)

    return app


# Create app instance for gunicorn and flask CLI
app = create_app()

if __name__ == '__main__':
    app.run(debug=True, port=5001)
