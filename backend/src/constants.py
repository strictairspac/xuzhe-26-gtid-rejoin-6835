from enum import StrEnum


class Role(StrEnum):
    ADMIN = "admin"
    OPERATOR = "operator"
    VIEWER = "viewer"


class Status(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class DrillStatus(StrEnum):
    COLLECTING = "collecting"        # 已收抄件，另一份未到，待对账
    CONFLICTED = "conflicted"        # 同类抄件内容冲突，保留原件，阻塞验收
    PASSED = "passed"                # 两份齐且事务集合一致
    FAILED = "failed"                # 两份齐但存在缺少或多出事务


class Action(StrEnum):
    NEW_INPUT = "input.created"
    QUEUE = "run.queued"
    COMPLETE = "run.finished"
    DRILL_OPENED = "drill.opened"
    COPY_ACCEPTED = "drill.copy.accepted"
    COPY_CONFLICT = "drill.copy.conflict"
    DRILL_VERDICT = "drill.verdict"


WRITERS = frozenset({Role.ADMIN, Role.OPERATOR})
LEASE_MS = 60_000
MAX_ATTEMPTS = 3
