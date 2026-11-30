import os

# 在导入应用代码前准备最小环境变量（config.py 在导入时读取）
os.environ.setdefault("COMPOSE_PROJECT_NAME", "test-drill")
os.environ.setdefault("JWT_SECRET", "test-secret-test-secret-test-secret-0123456789")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ.setdefault("DEMO_PASSWORD", "demo-password")
os.environ.setdefault("DB_DRIVER", "sqlite+pysqlite")
os.environ.setdefault("DB_USER", "test")
os.environ.setdefault("DB_PASSWORD", "test")
os.environ.setdefault("DB_NAME", "test")

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine.url import make_url
from sqlalchemy.pool import StaticPool

import src.config as config_module

# config.py 固定带 host=db，对 SQLite 无意义；在 database 建引擎前改写为内存库
config_module.DATABASE = make_url("sqlite:///:memory:")

from src import database  # noqa: E402
from src.constants import Role  # noqa: E402
from src.models import metadata  # noqa: E402
from src.security.access import Actor, actor, can_write  # noqa: E402
from src.services import acceptance as acceptance_service  # noqa: E402
from src.repositories import drills as drills_repo  # noqa: E402


def make_memory_engine():
    # StaticPool 让所有线程/连接复用同一个内存库，配合 TestClient 的请求线程
    return create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )


@pytest.fixture()
def sqlite_engine(monkeypatch):
    engine = make_memory_engine()
    metadata.create_all(engine)
    # 服务与仓库默认从 src.database.engine 取连接，测试里统一指向内存 SQLite
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(acceptance_service, "engine", engine)
    monkeypatch.setattr(drills_repo, "engine", engine)
    return engine


@pytest.fixture()
def operator():
    return Actor(email="operator@demo.local", role=Role.OPERATOR)


@pytest.fixture()
def client(monkeypatch, operator):
    # 每个用例独立的内存库，避免用例之间数据互串
    engine = make_memory_engine()
    metadata.create_all(engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(acceptance_service, "engine", engine)
    monkeypatch.setattr(drills_repo, "engine", engine)

    from fastapi.testclient import TestClient

    from src.main import app

    app.dependency_overrides[actor] = lambda: operator
    app.dependency_overrides[can_write] = lambda: operator

    # 不使用 with 语法，避免触发 lifespan（lifespan 会连真实 MySQL/Redis 并跑种子）
    test_client = TestClient(app, raise_server_exceptions=True)
    yield test_client
    app.dependency_overrides.clear()
