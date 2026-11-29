from enum import StrEnum

from .reconcile import Reconciliation


class Outcome(StrEnum):
    UP_TO_DATE = "up_to_date"
    SOURCE_CATCHUP = "source_catchup"
    DONOR_CATCHUP = "donor_catchup"
    RESEED_REQUIRED = "reseed_required"
    DIVERGED = "diverged"


def decide(delta: Reconciliation, source: str, donors: list[dict]) -> dict:
    if delta.errant:
        return {
            "status": Outcome.DIVERGED,
            "candidate": None,
            "handoff": "保留副本现状，交账簿岗追查额外事务来源。核对后再决定数据取舍。",
        }
    if not delta.missing:
        return {
            "status": Outcome.UP_TO_DATE,
            "candidate": source,
            "handoff": "送值班核对拓扑与配置，确认采集时点的账簿事务已齐。",
        }
    if not delta.purged:
        return {
            "status": Outcome.SOURCE_CATCHUP,
            "candidate": source,
            "handoff": "将补齐区间交给运维值班员。执行前重新采集集合并复查源日志保留。",
        }
    donor = next((row["node"] for row in donors if row["covers_missing_without_extra_history"]), None)
    if donor:
        return {
            "status": Outcome.DONOR_CATCHUP,
            "candidate": donor,
            "handoff": "用供体日志作为候选补齐路径。执行前复查供体保留和目标源连接资格。",
        }
    return {
        "status": Outcome.RESEED_REQUIRED,
        "candidate": None,
        "handoff": "将缺失区间交备份岗，准备带 GTID 水位的干净快照，并保留旧副本待核。",
    }
