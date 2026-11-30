from dataclasses import dataclass
from enum import StrEnum

from .gtid import GTIDSet, difference, parse, summarize


class CopyKind(StrEnum):
    PRIMARY = "primary"      # 备份时的主库抄件
    RESTORED = "restored"    # 恢复实例的事务抄件


class VerdictStatus(StrEnum):
    PASSED = "passed"
    FAILED = "failed"


@dataclass(frozen=True)
class AcceptanceVerdict:
    status: VerdictStatus
    primary: GTIDSet
    restored: GTIDSet
    missing: GTIDSet   # 主库有、恢复实例没有：少了的事务
    extra: GTIDSet     # 恢复实例有、主库没有：多了的事务

    def evidence(self) -> dict:
        return {
            "status": str(self.status),
            "passed": self.status == VerdictStatus.PASSED,
            "primary": summarize(self.primary),
            "restored": summarize(self.restored),
            "missing_transactions": summarize(self.missing),
            "extra_transactions": summarize(self.extra),
        }


def compare_copies(primary_text: str, restored_text: str) -> AcceptanceVerdict:
    """比对同一演练单号下的主库抄件与恢复实例事务抄件。

    按事务原始实例 UUID 求差集：
    - missing：主库已执行而恢复实例没有的事务（少了）
    - extra：恢复实例存在而主库抄件没有的事务（多了）
    两个差集均为空才算通过。
    """
    primary = parse(primary_text)
    restored = parse(restored_text)
    missing = difference(primary, restored)
    extra = difference(restored, primary)
    status = VerdictStatus.PASSED if not missing and not extra else VerdictStatus.FAILED
    return AcceptanceVerdict(status, primary, restored, missing, extra)
