"""Shared pytest fixtures (helpers live in support.py)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from record_console.catalog import parse_catalog_file
from record_console.config import Config
from record_console.db import Repository
from support import CATALOG, FakeClock, Rig, configured_repo, make_config


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def catalog_rows():
    return parse_catalog_file(CATALOG)


@pytest.fixture
def repo(catalog_rows) -> Iterator[Repository]:
    r = Repository.open(":memory:")
    r.seed(catalog_rows)
    yield r
    r.close()


@pytest.fixture
def rig(catalog_rows, clock) -> Iterator[Rig]:
    r = Rig(make_config(), configured_repo(catalog_rows), clock).boot()
    yield r
    r.console.close()


@pytest.fixture
def make_rig(catalog_rows, clock):
    rigs: list[Rig] = []

    def factory(config: Config | None = None, repo: Repository | None = None, **kwargs) -> Rig:
        r = Rig(config or make_config(), repo or configured_repo(catalog_rows), clock, **kwargs).boot()
        rigs.append(r)
        return r

    yield factory
    for r in rigs:
        r.console.close()
