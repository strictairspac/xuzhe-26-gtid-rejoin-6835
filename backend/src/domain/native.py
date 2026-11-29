from sqlalchemy import Engine, text

from .gtid import parse
from .inputs import AppliedManifest, LogManifest
from .reconcile import Reconciliation


def verify_with_mysql(
    db: Engine, source: LogManifest, replica: AppliedManifest, expected: Reconciliation,
) -> dict:
    with db.connect() as connection:
        values = connection.execute(
            text("""
                SELECT GTID_SUBTRACT(:source, :replica) AS missing,
                       GTID_SUBTRACT(:replica, :source) AS errant,
                       GTID_SUBTRACT(GTID_SUBTRACT(:source, :replica), :purged) AS retained,
                       GTID_SUBSET(:purged, :source) AS valid_purge
            """),
            {"source": source.executed, "replica": replica.executed, "purged": source.purged},
        ).mappings().one()
    if not values["valid_purge"] or any(
        parse(values[name]) != getattr(expected, name) for name in ("missing", "errant", "retained")
    ):
        raise ValueError("Python result disagrees with MySQL GTID functions")
    return {"engine": "mysql", "functions": ["GTID_SUBTRACT", "GTID_SUBSET"], "matched": True}
