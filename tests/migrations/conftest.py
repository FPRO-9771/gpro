import pytest


@pytest.fixture(autouse=True)
def _own_folder():
    """Stay in the project's folder: `flask db` finds migrations/ from there."""
