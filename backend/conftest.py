"""
pytest configuration for backend tests: suite-wide class B image guard.

Installed at conftest import, i.e. before any test module (and therefore
before any production module it imports) is loaded. See classb_test_guard.py
and privacy cleanup decision D15. Production code is not changed: the guard
only exists while pytest runs.
"""

import sys
from pathlib import Path

import pytest

_BACKEND_DIR = str(Path(__file__).resolve().parent)
if _BACKEND_DIR not in sys.path:
    sys.path.insert(0, _BACKEND_DIR)

import classb_test_guard  # noqa: E402

classb_test_guard.install()


def pytest_unconfigure(config):
    classb_test_guard.uninstall()


@pytest.fixture(autouse=True)
def _classb_image_guard():
    """Fail any test during which a class B read was attempted, even if the
    code under test caught the refusal."""
    classb_test_guard.rebind_loaded_modules()  # modules imported since the last test
    classb_test_guard.take_violations()
    yield
    refused = classb_test_guard.take_violations()
    if refused:
        pytest.fail("class B / quarantined image access attempted (decision D15): "
                    + "; ".join(f"{entry}: {reason}" for entry, reason in refused),
                    pytrace=False)


@pytest.fixture(autouse=True)
def _token_revocation_store():
    """A fresh in-memory JWT revocation store per test, so unit tests never
    reach MongoDB through the token blocklist check. Integration tests that
    need the real store install one with revocation.use_store(...)."""
    from api.auth import revocation
    revocation.use_store(revocation.MemoryRevocationStore())
    yield
    revocation.use_store(None)
