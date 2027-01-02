"""The guard that keeps the tests away from a real database."""

import pytest

from tests.support import require_test_database


def test_a_test_database_is_allowed() -> None:
    url = "postgresql+asyncpg://user:pw@db.example.test/datiemo_test"
    assert require_test_database(url) == url


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://user:pw@db.example.test/datiemo",
        "postgresql+asyncpg://user:pw@db.example.test/datiemo_test_old",
        "postgresql+asyncpg://user:pw@db.example.test",
        # The query part wins over the path, so this one would open "datiemo".
        "postgresql+asyncpg://user:pw@db.example.test/datiemo_test?database=datiemo",
    ],
)
def test_any_other_database_is_refused(url: str) -> None:
    with pytest.raises(RuntimeError, match="_test"):
        require_test_database(url)
