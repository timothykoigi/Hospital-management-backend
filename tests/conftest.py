import pytest

from app import create_app
from app.services.seed import seed_admin, seed_demo
from config import TestingConfig
from tests.helpers import ADMIN, PASSWORD


@pytest.fixture
def app(tmp_path):
    """A fresh app + fresh seeded data in a temporary folder for EVERY test.
    Your real backend/data folder is never touched."""
    application = create_app(TestingConfig, {"DATA_DIR": tmp_path / "data"})
    store = application.extensions["store"]
    with application.app_context():
        seed_admin(store, ADMIN, PASSWORD)
        seed_demo(store, PASSWORD)
    return application


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def store(app):
    return app.extensions["store"]
