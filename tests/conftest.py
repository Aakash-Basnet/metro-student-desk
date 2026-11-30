import pytest

from metro import create_app


@pytest.fixture
def app(tmp_path):
    app = create_app({'TESTING': True, 'DATABASE': str(tmp_path / 'test.db'), 'BACKGROUND_SYNC': False})
    with app.app_context():
        from metro.db import set_setting
        set_setting('ai_on', False)  # tests never call a model unless they fake it
        yield app


@pytest.fixture
def client(app):
    return app.test_client()
