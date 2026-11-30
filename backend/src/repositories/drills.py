from sqlalchemy import select

from src.database import engine
from src.models import drill_conflicts, drill_copies, drills


def insert_drill(connection, row: dict) -> None:
    connection.execute(drills.insert().values(**row))


def find_drill_by_no(drill_no: str, connection=None) -> dict | None:
    statement = select(drills).where(drills.c.drill_no == drill_no)
    if connection is None:
        with engine.connect() as conn:
            row = conn.execute(statement).mappings().first()
    else:
        row = connection.execute(statement).mappings().first()
    return dict(row) if row else None


def get_drill(drill_id: str, connection=None) -> dict | None:
    statement = select(drills).where(drills.c.id == drill_id)
    if connection is None:
        with engine.connect() as conn:
            row = conn.execute(statement).mappings().first()
    else:
        row = connection.execute(statement).mappings().first()
    return dict(row) if row else None


def list_drills(limit: int, offset: int, instance: str | None = None) -> list[dict]:
    statement = select(drills).order_by(drills.c.created_at_ms.desc(), drills.c.id.desc())
    if instance is not None:
        statement = statement.where(drills.c.instance == instance)
    with engine.connect() as connection:
        rows = connection.execute(statement.limit(limit).offset(offset)).mappings()
        return [dict(row) for row in rows]


def get_copy(drill_id: str, kind: str, connection) -> dict | None:
    row = connection.execute(
        select(drill_copies).where(
            drill_copies.c.drill_id == drill_id, drill_copies.c.kind == kind,
        )
    ).mappings().first()
    return dict(row) if row else None


def list_copies(drill_id: str, connection=None) -> list[dict]:
    statement = select(drill_copies).where(drill_copies.c.drill_id == drill_id).order_by(drill_copies.c.kind)
    if connection is None:
        with engine.connect() as conn:
            rows = conn.execute(statement).mappings()
            return [dict(row) for row in rows]
    return [dict(row) for row in connection.execute(statement).mappings()]


def insert_copy(connection, row: dict) -> None:
    connection.execute(drill_copies.insert().values(**row))


def insert_conflict(connection, row: dict) -> None:
    connection.execute(drill_conflicts.insert().values(**row))


def list_conflicts(drill_id: str, connection=None) -> list[dict]:
    statement = (
        select(drill_conflicts)
        .where(drill_conflicts.c.drill_id == drill_id)
        .order_by(drill_conflicts.c.created_at_ms, drill_conflicts.c.id)
    )
    if connection is None:
        with engine.connect() as conn:
            rows = conn.execute(statement).mappings()
            return [dict(row) for row in rows]
    return [dict(row) for row in connection.execute(statement).mappings()]


def cas_conclude(connection, drill_id: str, allowed_statuses: frozenset, status: str,
                 verdict: dict, concluded_at_ms: int) -> bool:
    """仅当演练单仍处于允许出结论的状态时落结论，保证结论只出一次。"""
    statement = drills.update().where(
        drills.c.id == drill_id, drills.c.status.in_(tuple(allowed_statuses)),
    ).values(status=status, verdict=verdict, concluded_at_ms=concluded_at_ms)
    return connection.execute(statement).rowcount == 1


def mark_conflicted(connection, drill_id: str) -> None:
    connection.execute(
        drills.update().where(drills.c.id == drill_id).values(status="conflicted")
    )
