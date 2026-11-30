import json
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import func, select

from src.config import DEMO_PASSWORD, PROJECT
from src.constants import DrillStatus, Role
from src.database import engine
from src.domain.acceptance import CopyKind
from src.domain.fixtures import SAMPLE
from src.domain.inputs import Payload
from src.encoding import checksum, now_ms
from src.models import drill_copies, drills, inputs, users
from src.repositories.seed import insert_if_missing
from src.security.passwords import hash_password


DEMO_DRILL_NO = "RESTORE-DRILL-1129-01"
DEMO_INSTANCE = "LABEL-REPLICA-3"
DEMO_PRIMARY_COPY = (
    "919e99c1-6ced-4c22-bd12-0b4d88547ef6:1-500,"
    "1eeecc87-38fc-4ae0-bfda-a7cec30c8303:1-16"
)


def seed() -> dict:
    parsed = Payload.model_validate(SAMPLE).model_dump(mode="json")
    with engine.begin() as connection:
        for role in Role:
            email = f"{role}@demo.local"
            if connection.execute(select(users.c.email).where(users.c.email == email)).first() is None:
                insert_if_missing(connection, users, {
                    "email": email, "role": role, "password_hash": hash_password(DEMO_PASSWORD),
                }, "email")
        demo_id = str(uuid5(NAMESPACE_URL, f"{PROJECT}/demo"))
        insert_if_missing(connection, inputs, {
            "id": demo_id, "label": "交班样本", "owner": "admin@demo.local",
            "checksum": checksum(parsed), "payload": parsed, "is_demo": True, "created_at_ms": now_ms(),
        }, "id")
        drill_id = str(uuid5(NAMESPACE_URL, f"{PROJECT}/demo-drill"))
        if connection.execute(select(drills.c.id).where(drills.c.id == drill_id)).first() is None:
            connection.execute(drills.insert().values(
                id=drill_id, drill_no=DEMO_DRILL_NO, instance=DEMO_INSTANCE,
                label="还原演练样本", owner="admin@demo.local",
                status=DrillStatus.COLLECTING, created_at_ms=now_ms(),
                concluded_at_ms=None, verdict=None,
            ))
            connection.execute(drill_copies.insert().values(
                drill_id=drill_id, kind=str(CopyKind.PRIMARY), content=DEMO_PRIMARY_COPY,
                checksum=checksum(DEMO_PRIMARY_COPY), received_at_ms=now_ms(),
                received_by="admin@demo.local",
            ))
        return {
            "users": connection.scalar(select(func.count()).select_from(users)),
            "batches": connection.scalar(select(func.count()).select_from(inputs)),
            "sample_id": demo_id,
            "demo_drill_no": DEMO_DRILL_NO,
        }


if __name__ == "__main__":
    print(json.dumps(seed(), ensure_ascii=False))
