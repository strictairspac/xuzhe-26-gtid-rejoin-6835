import re
from collections import defaultdict

from .intervals import Interval, Intervals, merge, subtract


UUID_PATTERN = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", re.IGNORECASE | re.ASCII)
RANGE_PATTERN = re.compile(r"([1-9][0-9]{0,18})(?:-([1-9][0-9]{0,18}))?")
MAX_GNO = 2**63 - 2
GTIDSet = dict[str, Intervals]


def parse(text: str) -> GTIDSet:
    if not text.strip():
        return {}
    groups: defaultdict[str, list[Interval]] = defaultdict(list)
    for group in text.split(","):
        server, *ranges = [part.strip() for part in group.split(":")]
        if not UUID_PATTERN.fullmatch(server) or not ranges:
            raise ValueError("GTID requires a server UUID and at least one decimal interval")
        for value in ranges:
            match = RANGE_PATTERN.fullmatch(value)
            if not match:
                raise ValueError("GTID interval must be a positive decimal number or first-last")
            start = int(match[1])
            end = int(match[2]) if match[2] else start
            if not start <= end <= MAX_GNO:
                raise ValueError("GTID interval is reversed or outside the MySQL sequence limit")
            groups[server.lower()].append((start, end))
    return {server: merge(ranges) for server, ranges in groups.items()}


def difference(left: GTIDSet, right: GTIDSet) -> GTIDSet:
    result = {}
    for server, intervals in left.items():
        remaining = subtract(intervals, right.get(server, ()))
        if remaining:
            result[server] = remaining
    return result


def format_set(transactions: GTIDSet) -> str:
    groups = []
    for server, intervals in sorted(transactions.items()):
        ranges = [str(start) if start == end else f"{start}-{end}" for start, end in intervals]
        groups.append(":".join([server, *ranges]))
    return ",".join(groups)


def summarize(transactions: GTIDSet) -> dict:
    return {
        "gtids": format_set(transactions),
        "transactions": sum(end - start + 1 for ranges in transactions.values() for start, end in ranges),
        "origins": len(transactions),
    }
