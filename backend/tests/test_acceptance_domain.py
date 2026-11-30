import pytest

from src.domain.acceptance import CopyKind, VerdictStatus, compare_copies
from src.domain.gtid import format_set, parse


UUID_A = "919e99c1-6ced-4c22-bd12-0b4d88547ef6"
UUID_B = "1eeecc87-38fc-4ae0-bfda-a7cec30c8303"


def test_identical_sets_pass_even_with_different_spelling():
    primary = f"{UUID_A.upper()}:1-100:50-160,{UUID_B}:1-16"
    restored = f"{UUID_B}:1-16,{UUID_A}:1-160"
    verdict = compare_copies(primary, restored)
    assert verdict.status == VerdictStatus.PASSED
    evidence = verdict.evidence()
    assert evidence["passed"] is True
    assert evidence["missing_transactions"]["transactions"] == 0
    assert evidence["extra_transactions"]["transactions"] == 0
    # 规范化后的集合完全一致
    assert parse(primary) == parse(restored)
    assert format_set(parse(primary)) == format_set(parse(restored))


def test_missing_transactions_listed():
    primary = f"{UUID_A}:1-500"
    restored = f"{UUID_A}:1-410:431-480"
    evidence = compare_copies(primary, restored).evidence()
    assert evidence["status"] == "failed"
    missing = evidence["missing_transactions"]
    assert missing["gtids"] == f"{UUID_A}:411-430:481-500"
    assert missing["transactions"] == 40
    assert evidence["extra_transactions"]["transactions"] == 0


def test_extra_transactions_listed():
    primary = f"{UUID_A}:1-100"
    restored = f"{UUID_A}:1-100,{UUID_B}:1-5"
    evidence = compare_copies(primary, restored).evidence()
    assert evidence["status"] == "failed"
    assert evidence["missing_transactions"]["transactions"] == 0
    extra = evidence["extra_transactions"]
    assert extra["gtids"] == f"{UUID_B}:1-5"
    assert extra["transactions"] == 5


def test_missing_and_extra_reported_together():
    primary = f"{UUID_A}:1-100,{UUID_B}:1-10"
    restored = f"{UUID_A}:1-90,{UUID_B}:1-12"
    evidence = compare_copies(primary, restored).evidence()
    assert evidence["missing_transactions"]["gtids"] == f"{UUID_A}:91-100"
    assert evidence["extra_transactions"]["gtids"] == f"{UUID_B}:11-12"


def test_empty_sets_pass():
    evidence = compare_copies("", "").evidence()
    assert evidence["passed"] is True
    assert evidence["primary"]["transactions"] == 0


def test_copy_kind_values():
    assert {str(k) for k in CopyKind} == {"primary", "restored"}


def test_invalid_gtid_rejected_by_parser():
    with pytest.raises(ValueError):
        compare_copies("not-a-gtid", f"{UUID_A}:1-1")
