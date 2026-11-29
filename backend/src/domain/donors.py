from .gtid import GTIDSet, difference, parse, summarize
from .inputs import LogManifest


def assess_donors(donors: list[LogManifest], intended: LogManifest, missing: GTIDSet) -> list[dict]:
    source_history = parse(intended.executed)
    findings = []
    for donor in sorted(donors, key=lambda manifest: manifest.node):
        history = parse(donor.executed)
        available = difference(history, parse(donor.purged))
        unavailable = difference(missing, available)
        extra = difference(history, source_history)
        findings.append({
            "node": donor.node,
            "covers_missing_without_extra_history": not unavailable and not extra,
            "missing_from_donor_logs": summarize(unavailable),
            "outside_intended_history": summarize(extra),
        })
    return findings
