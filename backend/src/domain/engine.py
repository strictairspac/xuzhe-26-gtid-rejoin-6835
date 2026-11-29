from sqlalchemy import Engine

from .donors import assess_donors
from .handoff import decide
from .inputs import Payload
from .native import verify_with_mysql
from .reconcile import reconcile


def compute(payload: Payload, db: Engine) -> dict:
    delta = reconcile(payload.source, payload.replica)
    donors = assess_donors(payload.donors, payload.source, delta.missing)
    checked = verify_with_mysql(db, payload.source, payload.replica, delta)
    return {
        "handoff": payload.handoff,
        "source": payload.source.model_dump(),
        "replica": payload.replica.model_dump(),
        "deltas": delta.evidence(),
        "donors": donors,
        "decision": decide(delta, payload.source.node, donors),
        "cross_check": checked,
    }
