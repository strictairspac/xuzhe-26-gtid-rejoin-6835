UUID_A = "919e99c1-6ced-4c22-bd12-0b4d88547ef6"
UUID_B = "1eeecc87-38fc-4ae0-bfda-a7cec30c8303"
BASE = "/api/restore-drills"


def open_drill(client, drill_no="DRILL-1", instance="REPLICA-A"):
    response = client.post(BASE, json={
        "drill_no": drill_no, "instance": instance, "label": "首轮演练",
    })
    assert response.status_code == 201, response.text
    return response.json()


def test_full_passing_flow_over_api(client):
    open_drill(client)
    # 先到主库抄件：待对账
    first = client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "primary", "content": f"{UUID_A.upper()}:1-100:50-160,{UUID_B}:1-16",
    })
    assert first.status_code == 200, first.text
    assert first.json()["drill"]["status"] == "collecting"

    # 恢复件后到，等价写法：自动验收通过
    second = client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "restored", "content": f"{UUID_B}:1-16,{UUID_A}:1-160",
    })
    assert second.status_code == 200, second.text
    body = second.json()
    assert body["drill"]["status"] == "passed"
    assert body["drill"]["verdict"]["passed"] is True

    detail = client.get(f"{BASE}/DRILL-1").json()
    assert len(detail["copies"]) == 2
    assert detail["conflicts"] == []


def test_pending_then_retry_verify_and_failed_listing(client):
    open_drill(client)
    client.post(f"{BASE}/DRILL-1/copies", json={"kind": "primary", "content": f"{UUID_A}:1-500"})
    # 缺件时补验：仍待对账
    pending = client.post(f"{BASE}/DRILL-1/verify")
    assert pending.status_code == 200
    assert pending.json()["drill"]["status"] == "collecting"
    assert pending.json()["already_concluded"] is False

    client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "restored", "content": f"{UUID_A}:1-410:431-480",
    })
    detail = client.get(f"{BASE}/DRILL-1").json()
    verdict = detail["drill"]["verdict"]
    assert detail["drill"]["status"] == "failed"
    assert verdict["missing_transactions"]["gtids"] == f"{UUID_A}:411-430:481-500"
    assert verdict["missing_transactions"]["transactions"] == 40
    assert verdict["extra_transactions"]["transactions"] == 0

    # 重试不重复出结论
    retry = client.post(f"{BASE}/DRILL-1/verify").json()
    assert retry["already_concluded"] is True


def test_resend_same_copy_is_deduped(client):
    open_drill(client)
    payload = {"kind": "primary", "content": f"{UUID_A}:1-100"}
    client.post(f"{BASE}/DRILL-1/copies", json=payload)
    again = client.post(f"{BASE}/DRILL-1/copies", json=payload)
    assert again.status_code == 200
    assert again.json()["deduped"] is True
    detail = client.get(f"{BASE}/DRILL-1").json()
    assert len(detail["copies"]) == 1


def test_conflict_reports_409_and_preserves_original(client):
    open_drill(client)
    client.post(f"{BASE}/DRILL-1/copies", json={"kind": "primary", "content": f"{UUID_A}:1-100"})
    conflict = client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "primary", "content": f"{UUID_A}:1-101",
    })
    assert conflict.status_code == 409
    detail = conflict.json()["detail"]
    assert detail["reason"] == "copy_conflict"
    assert detail["kind"] == "primary"

    drill = client.get(f"{BASE}/DRILL-1").json()
    assert drill["drill"]["status"] == "conflicted"
    assert drill["copies"][0]["content"] == f"{UUID_A}:1-100"
    assert drill["conflicts"][0]["rejected_content"] == f"{UUID_A}:1-101"

    # 冲突挂账时补验被拒
    blocked = client.post(f"{BASE}/DRILL-1/verify")
    assert blocked.status_code == 409


def test_instance_mismatch_and_drill_isolation(client):
    open_drill(client, "DRILL-1", "REPLICA-A")
    open_drill(client, "DRILL-2", "REPLICA-A")
    client.post(f"{BASE}/DRILL-1/copies", json={"kind": "primary", "content": f"{UUID_A}:1-100"})
    mismatch = client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "restored", "content": f"{UUID_A}:1-100", "instance": "REPLICA-B",
    })
    assert mismatch.status_code == 409
    assert mismatch.json()["detail"]["reason"] == "instance_mismatch"

    # 串单防护：DRILL-2 收不到 DRILL-1 的抄件
    d2 = client.get(f"{BASE}/DRILL-2").json()
    assert d2["copies"] == []

    listing = client.get(BASE, params={"instance": "REPLICA-A"}).json()
    assert len(listing["items"]) == 2


def test_duplicate_drill_number_and_unknown_drill(client):
    open_drill(client)
    duplicate = client.post(BASE, json={
        "drill_no": "DRILL-1", "instance": "REPLICA-B", "label": "重复",
    })
    assert duplicate.status_code == 409
    assert client.get(f"{BASE}/UNKNOWN").status_code == 404


def test_invalid_gtid_returns_422(client):
    open_drill(client)
    response = client.post(f"{BASE}/DRILL-1/copies", json={
        "kind": "primary", "content": "not-a-gtid-set",
    })
    assert response.status_code == 422


def test_viewer_cannot_write(client):
    from fastapi import HTTPException

    from src.main import app
    from src.security.access import can_write

    def forbid():
        raise HTTPException(403, "Operator or admin role required")

    # 用依赖覆写模拟 viewer：can_write 直接抛 403
    app.dependency_overrides[can_write] = forbid
    response = client.post(BASE, json={
        "drill_no": "DRILL-X", "instance": "REPLICA-A", "label": "无权",
    })
    assert response.status_code == 403
    # viewer 仍可读列表
    assert client.get(BASE).status_code == 200
