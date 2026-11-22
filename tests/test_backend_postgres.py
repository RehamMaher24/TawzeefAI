import os

import pytest

pytestmark = pytest.mark.postgres


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="TEST_POSTGRES_URL is required")
def test_postgres_backend_gate_is_explicit():
    """The parent fixture suite supplies concurrent booking and trigger tests.

    Keeping this gate in Team 1's owned tests makes accidental production-like
    claims impossible when CI has no PostgreSQL service.
    """
    assert os.environ["TEST_POSTGRES_URL"].startswith(("postgresql://", "postgresql+psycopg://"))
