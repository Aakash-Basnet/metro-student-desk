"""Metro Study Desk: a Metropolia student's timetable, Moodle assignments and deadlines in one place, with a local AI that plans
the work, writes the reminders, says what to study today and turns a course into a study roadmap."""
import os

from flask import Flask

from . import db, secret


def create_app(test_config=None, demo=False):
    """The app. Your data is in instance/metro.db; the demo (a made-up semester) in instance/demo.db.

    The switch in the sidebar shows one or the other (nothing is deleted). The two never share a database: the demo
    cannot write into the real data, and the background sync always works on the real data. demo=True runs the demo only."""
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)
    app.config.from_mapping(
        DEMO=demo,
        DATABASE=os.path.join(app.instance_path, 'demo.db' if demo else 'metro.db'),
        BACKGROUND_SYNC=not demo and os.environ.get('METRO_SYNC', 'on') != 'off',
        MAX_CONTENT_LENGTH=12 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    # the demo's database and the on/off switch sit next to the real database (so a test keeps its own)
    folder = os.path.dirname(app.config['DATABASE'])
    app.config.setdefault('DEMO_DATABASE', app.config['DATABASE'] if demo else os.path.join(folder, 'demo.db'))
    app.config.setdefault('MODE_FILE', os.path.join(folder, 'mode'))
    app.config.setdefault('OWNER_FILE', os.path.join(folder, 'owner.json'))
    app.config.setdefault('OWNER_LOGIN', not app.config.get('TESTING') and not demo)
    from datetime import timedelta
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
    app.config['SECRET_KEY'] = secret.flask_secret(app.instance_path)
    db.init_app(app)

    from . import filters, views
    filters.register(app)
    app.register_blueprint(views.bp)

    from .cli import register
    register(app)

    if not app.testing:          # the local AI: Ollama is started if it is not running (and closed with the app)
        import threading

        def _wake_ai():
            with app.app_context():
                from .ai import llm
                llm.status()
        threading.Thread(target=_wake_ai, daemon=True).start()

    if app.config['BACKGROUND_SYNC'] and not app.testing:
        @app.before_request
        def _start_sync():  # on the first request, so the CLI commands never start it
            from .sync import start_background
            start_background(app)

    return app
