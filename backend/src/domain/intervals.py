from collections.abc import Iterable

Interval = tuple[int, int]
Intervals = tuple[Interval, ...]


def merge(intervals: Iterable[Interval]) -> Intervals:
    """Sort and merge overlapping or adjacent closed intervals."""
    combined: list[Interval] = []
    for start, end in sorted(intervals):
        if not combined or start > combined[-1][1] + 1:
            combined.append((start, end))
            continue
        previous_start, previous_end = combined[-1]
        combined[-1] = (previous_start, max(previous_end, end))
    return tuple(combined)


def subtract(left: Intervals, right: Intervals) -> Intervals:
    """Subtract canonical closed intervals in one pass over both lists."""
    result: list[Interval] = []
    index = 0
    for start, end in left:
        cursor = start
        while index < len(right):
            remove_start, remove_end = right[index]
            if remove_start > end:
                break
            if remove_end < cursor:
                index += 1
                continue
            if cursor < remove_start:
                result.append((cursor, remove_start - 1))
            cursor = remove_end + 1
            if cursor > end:
                break
            index += 1
        if cursor <= end:
            result.append((cursor, end))
    return tuple(result)
