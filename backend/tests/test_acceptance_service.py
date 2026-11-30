import pytest

from src.constants import Action, DrillStatus
from src.domain.acceptance import CopyKind
from src.models import audits, drill_conflicts, drill_copies, drills
from src.services import acceptance as svc
from src.services.drill_errors import (
    CopyConflict, DrillBlocked, DrillNotFound, DrillNumberTaken, InstanceMismatch,
)
from sqlalchemy import func, select


UUID_A = "919e99c1-6ced-4c22-bd12-0b4d88547ef6"
UUID_B = "1eeecc87-38fc-4ae0-bfda-a7cec30c8303"
ACTOR = "operator@demo.local"


def audit_count(connection, action):
    return connection.scalar(
        select(func.count()).select_from(audits).where(audits.c.action == action)
    )


def test_open_and_duplicate_drill_number(sqlite_engine):
    drill = svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    assert drill["status"] == DrillStatus.COLLECTING
    with pytest.raises(DrillNumberTaken):
        svc.open_drill("DRILL-1", "REPLICA-B", "重复单号", ACTOR)
    with sqlite_engine.connect() as conn:
        assert conn.scalar(select(func.count()).select_from(drills)) == 1


def test_single_copy_stays_pending_reconciliation(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    outcome = svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    assert outcome["already_concluded"] is False
    detail = svc.get_drill_detail("DRILL-1")
    assert detail["drill"]["status"] == DrillStatus.COLLECTING
    assert len(detail["copies"]) == 1
    assert detail["drill"]["verdict"] is None


def test_copies_accepted_in_any_order_and_pass_when_equal(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    # 恢复件先到、主库件后到
    svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_B}:1-16,{UUID_A}:1-100", ACTOR)
    outcome = svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100,{UUID_B}:1-16", ACTOR)
    drill = outcome["drill"]
    assert drill["status"] == DrillStatus.PASSED
    assert drill["verdict"]["passed"] is True
    assert drill["verdict"]["missing_transactions"]["transactions"] == 0
    assert drill["verdict"]["extra_transactions"]["transactions"] == 0


def test_failed_verdict_lists_missing_and_extra(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100,{UUID_B}:1-10", ACTOR)
    outcome = svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-90,{UUID_B}:1-12", ACTOR)
    verdict = outcome["drill"]["verdict"]
    assert verdict["status"] == "failed"
    assert verdict["missing_transactions"]["gtids"] == f"{UUID_A}:91-100"
    assert verdict["extra_transactions"]["gtids"] == f"{UUID_B}:11-12"


def test_same_content_resend_is_idempotent_no_retransmit_needed(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    again = svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    assert again["deduped"] is True
    with sqlite_engine.connect() as conn:
        rows = conn.scalar(
            select(func.count()).select_from(drill_copies).where(
                drill_copies.c.kind == str(CopyKind.PRIMARY))
        )
        assert rows == 1
        # 同内容重传不重复记审计
        assert audit_count(conn, Action.COPY_ACCEPTED) == 1


def test_conflicting_copy_keeps_original_and_blocks_verdict(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    with pytest.raises(CopyConflict) as conflict:
        svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-101", ACTOR)
    assert conflict.value.kind == "primary"
    detail = svc.get_drill_detail("DRILL-1")
    assert detail["drill"]["status"] == DrillStatus.CONFLICTED
    # 原件保留：库里仍是第一份
    assert detail["copies"][0]["content"] == f"{UUID_A}:1-100"
    assert len(detail["conflicts"]) == 1
    assert detail["conflicts"][0]["rejected_content"] == f"{UUID_A}:1-101"
    # 冲突挂账期间补验被拒绝，不能出结论
    with pytest.raises(DrillBlocked):
        svc.retry_verification("DRILL-1", ACTOR)


def test_other_kind_copy_still_collected_after_conflict(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    with pytest.raises(CopyConflict):
        svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-101", ACTOR)
    # 另一类抄件正常收下，不被误判为冲突
    outcome = svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-100", ACTOR)
    assert outcome["drill"]["status"] == DrillStatus.CONFLICTED
    detail = svc.get_drill_detail("DRILL-1")
    assert {row["kind"] for row in detail["copies"]} == {"primary", "restored"}


def test_retry_after_interruption_does_not_double_conclude(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-90", ACTOR)
    detail = svc.get_drill_detail("DRILL-1")
    assert detail["drill"]["status"] == DrillStatus.FAILED
    first_concluded_at = detail["drill"]["concluded_at_ms"]

    # 中断后重试：已出结论，不重复下结论、不重复审计
    retry = svc.retry_verification("DRILL-1", ACTOR)
    assert retry["already_concluded"] is True
    with sqlite_engine.connect() as conn:
        assert audit_count(conn, Action.DRILL_VERDICT) == 1
        stored = svc.get_drill_detail("DRILL-1")["drill"]
        assert stored["concluded_at_ms"] == first_concluded_at
    # 同内容抄件重传也不改变结论
    again = svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    assert again["deduped"] is True
    assert again["drill"]["status"] == DrillStatus.FAILED


def test_retry_verification_completes_when_second_copy_arrives_later(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    # 模拟之前中断、未触发验收；显式补验在缺件时仍是待对账
    pending = svc.retry_verification("DRILL-1", ACTOR)
    assert pending["already_concluded"] is False
    assert pending["drill"]["status"] == DrillStatus.COLLECTING
    # 第二份到达后补验成功
    svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-100", ACTOR)
    assert svc.get_drill_detail("DRILL-1")["drill"]["status"] == DrillStatus.PASSED


def test_drills_are_isolated_and_instance_mismatch_rejected(sqlite_engine):
    # 同一实例续开两个演练单，抄件不能串单
    svc.open_drill("DRILL-1", "REPLICA-A", "第一单", ACTOR)
    svc.open_drill("DRILL-2", "REPLICA-A", "第二单", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    svc.submit_copy("DRILL-2", CopyKind.PRIMARY, f"{UUID_A}:1-200", ACTOR)
    d1 = svc.get_drill_detail("DRILL-1")
    d2 = svc.get_drill_detail("DRILL-2")
    assert d1["copies"][0]["content"] == f"{UUID_A}:1-100"
    assert d2["copies"][0]["content"] == f"{UUID_A}:1-200"

    # 抄件声明的实例与演练单不符：拒绝，防止串到别的实例
    with pytest.raises(InstanceMismatch):
        svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-100", ACTOR,
                        instance="REPLICA-B")
    # 被拒抄件没有落账
    assert len(svc.get_drill_detail("DRILL-1")["copies"]) == 1

    # 按实例过滤列表
    assert len(svc.list_drill_orders(20, 0, "REPLICA-A")) == 2
    assert svc.list_drill_orders(20, 0, "REPLICA-B") == []


def test_unknown_drill_number_raises_not_found(sqlite_engine):
    with pytest.raises(DrillNotFound):
        svc.get_drill_detail("NOPE")
    with pytest.raises(DrillNotFound):
        svc.submit_copy("NOPE", CopyKind.PRIMARY, f"{UUID_A}:1", ACTOR)


def test_conflict_after_conclusion_is_rejected_but_verdict_kept(sqlite_engine):
    svc.open_drill("DRILL-1", "REPLICA-A", "首轮", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-100", ACTOR)
    svc.submit_copy("DRILL-1", CopyKind.RESTORED, f"{UUID_A}:1-100", ACTOR)
    with pytest.raises(DrillBlocked):
        svc.submit_copy("DRILL-1", CopyKind.PRIMARY, f"{UUID_A}:1-999", ACTOR)
    with sqlite_engine.connect() as conn:
        # 结论后的异件不留冲突记录，结论与原件不动
        assert conn.scalar(select(func.count()).select_from(drill_conflicts)) == 0
    assert svc.get_drill_detail("DRILL-1")["drill"]["status"] == DrillStatus.PASSED
