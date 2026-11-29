from dataclasses import dataclass

from .gtid import GTIDSet, difference, parse, summarize
from .inputs import AppliedManifest, LogManifest


@dataclass(frozen=True)
class Reconciliation:
    missing: GTIDSet
    retained: GTIDSet
    purged: GTIDSet
    errant: GTIDSet

    def evidence(self) -> dict:
        return {name: summarize(getattr(self, name)) for name in ("missing", "retained", "purged", "errant")}


def reconcile(source: LogManifest, replica: AppliedManifest) -> Reconciliation:
    source_applied = parse(source.executed)
    replica_applied = parse(replica.executed)
    missing = difference(source_applied, replica_applied)
    retained = difference(missing, parse(source.purged))
    return Reconciliation(
        missing=missing,
        retained=retained,
        purged=difference(missing, retained),
        errant=difference(replica_applied, source_applied),
    )
