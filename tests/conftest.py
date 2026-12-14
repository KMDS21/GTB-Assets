from __future__ import annotations

import pytest

from gtb import create_app
from gtb import auth as auth_module


@pytest.fixture(autouse=True)
def reset_login_throttle():
    auth_module.reset_attempts()
    yield
    auth_module.reset_attempts()


@pytest.fixture()
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DB_PATH": str(tmp_path / "gtb_test.db"),
            "DATA_DIR": str(tmp_path),
            "SECRET_KEY": "test-secret-key",
            "ADMIN_PASSWORD": "test-password-123",
            "ADMIN_EMAIL": "admin@gtb.com",
            "CSRF_ENABLED": True,
            "LOG_TO_FILE": False,
            "LOG_LEVEL": "WARNING",
            "AUTO_BACKUP": False,
        }
    )
    yield application


@pytest.fixture()
def client(app):
    return app.test_client()
