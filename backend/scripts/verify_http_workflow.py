#!/usr/bin/env python3
"""通过真实 HTTP 接口核对 FB-2026-1206-001 的两条交接时序。

用法（先启动后端，例如端口 8011）：
    VERIFY_BASE_URL=http://127.0.0.1:8011 .venv/bin/python scripts/verify_http_workflow.py

脚本会调用 /api/disclosure/scenario/reset，因此只应连接临时验证库或本地服务。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

BASE_URL = os.environ.get("VERIFY_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
FB = "FB-2026-1206-001"
JIA_DELIVERY = "D-FB20261206-01-JIA"
JIA_REPLY = "R-FB20261206-01-JIA"
YI_REPLY = "R-FB20261206-02-YI"
SLIP_NEW = "AP-20261205-02"


def call(
    path: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    actor_id: str | None = None,
) -> tuple[int, dict[str, Any]]:
    data = None
    headers = {"Content-Type": "application/json"}
    if actor_id:
        headers["X-Actor-Id"] = actor_id
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        f"{BASE_URL}{path}", data=data, headers=headers, method=method
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read().decode("utf-8"))
        except json.JSONDecodeError:
            return exc.code, {"ok": False, "message": exc.reason}


def expect(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)
    print(f"PASS: {message}")


def reset() -> None:
    status, body = call("/api/disclosure/scenario/reset", "POST", {})
    expect(status == 200 and body.get("ok"), f"重置标准场景成功（{status}）")


def permission_checks() -> None:
    status, evidence = call("/api/disclosure/evidence?actor_id=coorganizer-zhou")
    expect(status == 200, "协办人查询授权证据返回 200")
    plots = {item["plot_number"] for item in evidence["items"]}
    ids = {item["id"] for item in evidence["items"]}
    expect(plots == {"PLOT-002"}, f"协办人仅见 PLOT-002，实际 {plots}")
    expect(
        "EV-PLOT004-CONTACT-20260910" not in ids
        and "EV-PLOT004-TRANSCRIPT-20260920" not in ids,
        "其他厂区内部笔录和群众联系方式不在协办人证据范围",
    )

    status, denied = call(
        "/api/disclosure/evidence?actor_id=coorganizer-zhou&plot_number=PLOT-004"
    )
    expect(status == 403 and denied.get("code") == "PLOT_ASSIGNMENT_FORBIDDEN",
           "协办人请求未分配地块 PLOT-004 被 403 拒绝")


def branch_revoke_first() -> None:
    print("\n== 分支一：先有效撤销甲稿，乙稿作为唯一首次答复送出 ==")
    reset()
    permission_checks()

    status, continued = call(
        f"/api/disclosure/feedback-cases/{FB}/continue",
        "POST",
        {"reason": "乙区接手原反馈"},
        actor_id="handler-yi",
    )
    expect(status == 200 and continued["ok"], "乙按原反馈号提交继续办理并返回办理结果")
    expect(continued["case"]["current_handler_id"] == "handler-yi", "案件当前归属改为乙经办人")
    expect(continued["continuation"]["can_continue"] is True, "继续办理响应包含可继续结果")

    status, conflict = call(
        f"/api/disclosure/replies/{YI_REPLY}/submit", "POST", {}, actor_id="handler-yi"
    )
    expect(status == 409 and conflict["code"] == "FIRST_REPLY_QUEUE_CONFLICT",
           "旧首次投递仍在队列时，乙稿不能重复入队")

    status, revoked = call(
        f"/api/disclosure/deliveries/{JIA_DELIVERY}/revoke",
        "POST",
        {"reason": "公众入口拒收仍未送达的旧投递"},
        actor_id="public-gateway",
    )
    expect(status == 200 and revoked["ok"], "公众入口撤销未送达甲稿成功并回传结果")
    expect(revoked["revocation"]["eligibility"]["eligible"] is True, "撤销满足未送达条件")
    expect(any(a["action"] == "submit_alternative_first_reply"
               for a in revoked["continuation"]["next_actions"]),
           "撤销结果给乙返回提交新稿的下一步")

    status, submitted = call(
        f"/api/disclosure/replies/{YI_REPLY}/submit", "POST", {}, actor_id="handler-yi"
    )
    expect(status == 200 and submitted["delivery"]["state"] == "queued", "乙稿进入待投递")
    yi_delivery = submitted["delivery"]["id"]

    status, delivered = call(
        f"/api/disclosure/deliveries/{yi_delivery}/deliver",
        "POST",
        {},
        actor_id="public-gateway",
    )
    expect(status == 200 and delivered["ok"], "公众入口接走乙稿并完成发送前核销")
    message = delivered["public_message"]
    expect(message["kind"] == "first", "乙稿作为本反馈号首次答复")
    expect("186 mg/kg" in message["body"] and "运行正常" in message["body"],
           "乙稿同时包含旧核准事实和新增核准事实")
    expect(message["approver_names"] == ["何永强"], "答复保留核准人何永强")
    serialized = json.dumps(message, ensure_ascii=False)
    expect("13900001234" not in serialized and "PLOT-004" not in serialized,
           "乙稿未带入另一厂区材料或群众联系方式")

    status, inbox = call(f"/api/disclosure/public-inbox?feedback_number={FB}")
    firsts = [m for m in inbox["items"] if m["kind"] == "first"]
    corrections = [m for m in inbox["items"] if m["kind"] == "correction"]
    expect(len(firsts) == 1 and firsts[0]["reply_id"] == YI_REPLY,
           f"公众最终只接到一次首次答复（实际 {len(firsts)}）")
    expect(len(corrections) == 0, "撤销路由下无需补正")

    status, invariants = call("/api/disclosure/invariants")
    expect(status == 200 and invariants["ok"], "工作流不变量核对通过")


def branch_deliver_first() -> None:
    print("\n== 分支二：甲稿先被公众接收，新事实按原号补正 ==")
    reset()

    status, continued = call(
        f"/api/disclosure/feedback-cases/{FB}/continue",
        "POST",
        {"reason": "乙区接手原反馈"},
        actor_id="handler-yi",
    )
    expect(status == 200 and continued["ok"], "乙提交继续办理")

    status, delivered_a = call(
        f"/api/disclosure/deliveries/{JIA_DELIVERY}/deliver",
        "POST",
        {},
        actor_id="public-gateway",
    )
    expect(status == 200 and delivered_a["public_message"]["kind"] == "first",
           "甲稿先被公众接收为唯一首次答复")
    message_a = delivered_a["public_message"]
    expect("186 mg/kg" not in message_a["body"], "旧首次答复只含发出时核准的旧事实")

    status, revoked = call(
        f"/api/disclosure/deliveries/{JIA_DELIVERY}/revoke",
        "POST",
        {},
        actor_id="public-gateway",
    )
    expect(status == 409 and revoked["code"] == "DELIVERY_ALREADY_RECEIVED",
           "已被公众接收的旧答复不能撤销")
    expect(revoked["details"]["next_action"] == "create_correction",
           "撤销失败响应返回补正办理路径")

    status, correction = call(
        f"/api/disclosure/feedback-cases/{FB}/corrections",
        "POST",
        {"approval_slip_ids": [SLIP_NEW]},
        actor_id="handler-yi",
    )
    expect(status == 200 and correction["reply"]["kind"] == "correction",
           "乙按原反馈号登记新增事实补正")
    correction_id = correction["reply"]["id"]

    status, submitted = call(
        f"/api/disclosure/replies/{correction_id}/submit",
        "POST",
        {},
        actor_id="handler-yi",
    )
    expect(status == 200, "补正提交投递")
    correction_delivery = submitted["delivery"]["id"]

    status, delivered_c = call(
        f"/api/disclosure/deliveries/{correction_delivery}/deliver",
        "POST",
        {},
        actor_id="public-gateway",
    )
    expect(status == 200 and delivered_c["public_message"]["kind"] == "correction",
           "补正按原反馈号实际送出")
    message_c = delivered_c["public_message"]
    expect("186 mg/kg" in message_c["body"], "补正包含新增核准事实")
    expect(JIA_REPLY in message_c["body"], "补正明确关联原首次答复")

    status, view = call(f"/api/disclosure/feedback-cases/{FB}")
    expect(status == 200, "按原反馈号查询完整办理结果")
    expect(view["continuation"]["public_first_reply_count"] == 1, "原反馈号首次答复仍只有一份")
    expect(view["continuation"]["public_correction_count"] == 1, "原反馈号可查到一份补正")
    old_reply = next(r for r in view["replies"] if r["id"] == JIA_REPLY)
    expect(old_reply["author_actor_id"] == "handler-jia", "调案后旧答复作者仍为甲")
    expect(old_reply["approval_snapshots"][0]["approver_name"] == "何永强",
           "旧答复继续使用发出时核准人")
    expect(old_reply["approval_snapshots"][0]["items"][0]["excerpt"].startswith("2026年10月10日"),
           "旧答复核准摘录未被调案或新稿改写")
    expect(view["case"]["current_handler_id"] == "handler-yi", "案件当前归属已是乙区")

    status, inbox = call(f"/api/disclosure/public-inbox?feedback_number={FB}")
    firsts = [m for m in inbox["items"] if m["kind"] == "first"]
    corrections = [m for m in inbox["items"] if m["kind"] == "correction"]
    expect(len(firsts) == 1 and firsts[0]["reply_id"] == JIA_REPLY,
           "公众最终只接到甲这一次首次答复")
    expect(len(corrections) == 1 and corrections[0]["reply_id"] == correction_id,
           "乙的新事实以同号补正到达公众")

    status, invariants = call("/api/disclosure/invariants")
    expect(status == 200 and invariants["ok"], "最终不变量全部通过")


def main() -> int:
    try:
        with urllib.request.urlopen(f"{BASE_URL}/api/health", timeout=5) as response:
            if response.status != 200:
                raise RuntimeError(f"health status {response.status}")
    except Exception as exc:
        print(f"无法连接后端 {BASE_URL}/api/health：{exc}", file=sys.stderr)
        return 2

    branch_revoke_first()
    branch_deliver_first()
    print("\nHTTP_SCENARIO_VERIFIED: 两条时序均满足唯一首次答复、权限边界、撤销和同号补正规则。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
