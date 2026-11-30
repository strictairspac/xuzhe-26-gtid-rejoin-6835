from sqlalchemy.exc import IntegrityError

from src.constants import Action, DrillStatus
from src.database import engine
from src.domain.acceptance import CopyKind, compare_copies
from src.encoding import checksum, new_id, now_ms
from src.repositories import drills as repo
from src.repositories.audit import record
from src.services.drill_errors import (
    CopyConflict, DrillBlocked, DrillNotFound, DrillNumberTaken, InstanceMismatch,
)


CONCLUDABLE = frozenset({DrillStatus.COLLECTING})
KINDS = (CopyKind.PRIMARY, CopyKind.RESTORED)


def open_drill(drill_no: str, instance: str, label: str, actor: str) -> dict:
    """登记演练单。单号唯一；同一实例可续开多个演练单，互不串单。"""
    with engine.begin() as connection:
        if repo.find_drill_by_no(drill_no, connection) is not None:
            raise DrillNumberTaken()
        row = {
            "id": new_id(), "drill_no": drill_no, "instance": instance, "label": label,
            "owner": actor, "status": DrillStatus.COLLECTING,
            "created_at_ms": now_ms(), "concluded_at_ms": None, "verdict": None,
        }
        try:
            repo.insert_drill(connection, row)
        except IntegrityError as error:
            raise DrillNumberTaken() from error
        record(connection, actor, Action.DRILL_OPENED, row["id"])
    return repo.get_drill(row["id"])


def _load_drill(drill_no: str, connection) -> dict:
    drill = repo.find_drill_by_no(drill_no, connection)
    if drill is None:
        raise DrillNotFound()
    return drill


def submit_copy(drill_no: str, kind: CopyKind, content: str, actor: str,
                instance: str | None = None) -> dict:
    """投递一份抄件。哪份先到都收；重复投递同内容幂等；内容不同报冲突并保留原件。"""
    content_checksum = checksum(content)

    # 事务一：读取演练单与同类原件，做校验并（若是新抄件）落账。
    # 只做读或单条插入，保证中断后已收抄件不用重传。
    with engine.begin() as connection:
        drill = _load_drill(drill_no, connection)
        if instance is not None and instance != drill["instance"]:
            # 抄件声明的实例与演练单不一致，拒绝入单，防止同实例续验时串单
            raise InstanceMismatch()

        existing = repo.get_copy(drill["id"], str(kind), connection)
        if existing is not None and existing["checksum"] == content_checksum:
            # 同内容重传：不重记、不重验，直接回当前状态
            return {"drill": drill, "deduped": True, "conflict": False,
                    "already_concluded": drill["status"] in (DrillStatus.PASSED, DrillStatus.FAILED)}

        if existing is not None and drill["status"] in (DrillStatus.PASSED, DrillStatus.FAILED):
            # 结论已出，异件拒绝，结论与原件保持不动
            raise DrillBlocked(drill["status"], "drill_already_concluded")

        if existing is None:
            if drill["status"] in (DrillStatus.PASSED, DrillStatus.FAILED):
                # 结论已出，不允许再补收此前没有的抄件类型
                raise DrillBlocked(drill["status"], "drill_already_concluded")
            repo.insert_copy(connection, {
                "drill_id": drill["id"], "kind": str(kind), "content": content,
                "checksum": content_checksum, "received_at_ms": now_ms(), "received_by": actor,
            })
            record(connection, actor, Action.COPY_ACCEPTED, drill["id"])
            was_conflicted = drill["status"] == DrillStatus.CONFLICTED

    # 事务二（仅同类异件）：冲突留痕并翻转状态，独立提交，抛错也不回滚已留证据。
    if existing is not None:
        with engine.begin() as connection:
            repo.insert_conflict(connection, _conflict_row(
                drill["id"], kind, content, content_checksum, existing, actor))
            if drill["status"] != DrillStatus.CONFLICTED:
                repo.mark_conflicted(connection, drill["id"])
            record(connection, actor, Action.COPY_CONFLICT, drill["id"])
        raise CopyConflict(str(kind), existing["checksum"], content_checksum)

    # 事务三：仅在无冲突挂账且两份齐时验收；中断不影响已落账抄件，补验可直接重试。
    if was_conflicted:
        return {"drill": repo.get_drill(drill["id"]), "deduped": False, "conflict": False,
                "already_concluded": False}
    return retry_verification(drill_no, actor, from_intake=True)


def _conflict_row(drill_id, kind, content, content_checksum, existing, actor) -> dict:
    return {
        "id": new_id(), "drill_id": drill_id, "kind": str(kind),
        "rejected_content": content, "rejected_checksum": content_checksum,
        "kept_checksum": existing["checksum"] if existing else "",
        "actor": actor, "created_at_ms": now_ms(),
    }


def retry_verification(drill_no: str, actor: str, from_intake: bool = False) -> dict:
    """对已齐的两份抄件出验收结论。结论 CAS 落库，重试不重复出结论、不重复审计。"""
    with engine.begin() as connection:
        drill = _load_drill(drill_no, connection)
        if drill["status"] in (DrillStatus.PASSED, DrillStatus.FAILED):
            return {"drill": drill, "deduped": from_intake, "conflict": False,
                    "already_concluded": True}
        if drill["status"] == DrillStatus.CONFLICTED:
            raise DrillBlocked(DrillStatus.CONFLICTED, "copy_conflict_holds_drill")

        copies = {row["kind"]: row for row in repo.list_copies(drill["id"], connection)}
        if any(str(kind) not in copies for kind in KINDS):
            # 缺一份：保持待对账，不出结论
            return {"drill": drill, "deduped": from_intake, "conflict": False,
                    "already_concluded": False}

        verdict = compare_copies(
            copies[str(CopyKind.PRIMARY)]["content"],
            copies[str(CopyKind.RESTORED)]["content"],
        ).evidence()
        verdict["drill_no"] = drill["drill_no"]
        verdict["instance"] = drill["instance"]
        concluded_at_ms = now_ms()
        verdict["concluded_at_ms"] = concluded_at_ms
        applied = repo.cas_conclude(
            connection, drill["id"], CONCLUDABLE, verdict["status"], verdict, concluded_at_ms,
        )
        if not applied:
            # 并发下已被别的请求出结论：本次不重复下结论
            refreshed = repo.get_drill(drill["id"], connection)
            return {"drill": refreshed, "deduped": from_intake, "conflict": False,
                    "already_concluded": True}
        record(connection, actor, Action.DRILL_VERDICT, drill["id"])

    return {"drill": repo.get_drill(drill["id"]), "deduped": from_intake,
            "conflict": False, "already_concluded": False}


def get_drill_detail(drill_no: str) -> dict:
    with engine.connect() as connection:
        drill = _load_drill(drill_no, connection)
        copies = repo.list_copies(drill["id"], connection)
        conflicts = repo.list_conflicts(drill["id"], connection)
    return {"drill": drill, "copies": copies, "conflicts": conflicts}


def list_drill_orders(limit: int, offset: int, instance: str | None) -> list[dict]:
    return repo.list_drills(limit, offset, instance)
