"""事实核准联与公开答复的领域服务。

核心不变量：

1. 检查负责人才能形成核准联；核准联只可包含反馈地块内、已核准可公开的证据片段。
2. 协办人只能读取分配给本人的地块证据字段；其他厂区的内部笔录、群众联系方式
   不能进入核准联或公开答复。
3. 每个反馈号至多有一份已被公众接收的 ``first`` 首次答复。
4. 仍在队列中的旧投递可以被公众入口拒收/撤销；已送达的旧答复不可撤销，
   新事实只能按同一反馈号形成补正。
5. 答复保存发出时的核准摘录和核准人快照；之后调案只改变案件当前归属，
   不回写、不替换旧答复依据。
6. 公开送达同一事务内核销所用事实核准联。
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Any

from app.disclosure.seed_data import (
    FEEDBACK_NUMBER,
    build_seed,
    evidence_snapshot,
    seed_events,
    slip_snapshot,
)
from app.disclosure.store import DisclosureStore, now_iso


class WorkflowError(Exception):
    """Business-rule error carrying an HTTP status and machine-readable details."""

    def __init__(
        self,
        message: str,
        status_code: int = 400,
        code: str = "WORKFLOW_RULE_VIOLATION",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details or {}


PHONE_RE = re.compile(r"1[3-9]\d{9}")
FORBIDDEN_PUBLIC_MARKERS = (
    "13900001234",
    "EV-PLOT004-TRANSCRIPT",
    "EV-PLOT004-CONTACT",
    "内部检查笔录：",
    "群众联系方式：",
    "家庭住址为",
)

# 便于演练脚本和未来认证层使用中文角色名、短名或稳定ID调用同一领域服务。
ACTOR_ALIASES = {
    "jia": "handler-jia",
    "甲": "handler-jia",
    "甲经办人": "handler-jia",
    "handler-jia": "handler-jia",
    "yi": "handler-yi",
    "乙": "handler-yi",
    "乙经办人": "handler-yi",
    "handler-yi": "handler-yi",
    "zhou": "coorganizer-zhou",
    "周敏": "coorganizer-zhou",
    "coorganizer": "coorganizer-zhou",
    "coorganizer-zhou": "coorganizer-zhou",
    "协办人": "coorganizer-zhou",
    "leader": "inspection-leader-he",
    "he": "inspection-leader-he",
    "何永强": "inspection-leader-he",
    "inspection_leader": "inspection-leader-he",
    "inspection-leader-he": "inspection-leader-he",
    "检查负责人": "inspection-leader-he",
    "gateway": "public-gateway",
    "public_gateway": "public-gateway",
    "public-gateway": "public-gateway",
    "公众入口": "public-gateway",
    "公众投递入口": "public-gateway",
    "citizen": "public-citizen",
    "public": "public-citizen",
    "public-citizen": "public-citizen",
    "公众": "public-citizen",
}


class DisclosureWorkflow:
    """All workflow decisions live here; the HTTP router only adapts requests."""

    def __init__(self, db: DisclosureStore | None = None) -> None:
        self.db = db or DisclosureStore()
        self.ensure_seed()

    # ------------------------------------------------------------------ seed

    def ensure_seed(self) -> None:
        if self.db.get("feedback_case", FEEDBACK_NUMBER) is None:
            self.reset_seed()

    def reset_seed(self) -> dict[str, Any]:
        with self.db.tx() as conn:
            self.db.clear(conn)
            seed = build_seed()
            for kind, rows in seed.items():
                for row in rows:
                    self.db.upsert(conn, kind, row["id"], row)
            for event in seed_events():
                self.db.insert_event(conn, event)
        return self.status()

    def status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "workflow": "fact-approval-public-reply",
            "actors": len(self.db.list("actor")),
            "evidence_fragments": len(self.db.list("evidence_fragment")),
            "approval_slips": len(self.db.list("approval_slip")),
            "feedback_cases": len(self.db.list("feedback_case")),
            "replies": len(self.db.list("public_reply")),
            "deliveries": len(self.db.list("delivery")),
            "public_messages": len(self.db.list("public_message")),
            "revocations": len(self.db.list("revocation")),
        }

    # ------------------------------------------------------------- helpers

    @staticmethod
    def _new_id(prefix: str) -> str:
        return f"{prefix}-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6].upper()}"

    @staticmethod
    def _event(
        *,
        action: str,
        message: str,
        feedback_number: str | None = None,
        entity_type: str | None = None,
        entity_id: str | None = None,
        actor_id: str | None = None,
        data: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        return {
            "id": f"EVT-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:8].upper()}",
            "feedback_number": feedback_number,
            "entity_type": entity_type,
            "entity_id": entity_id,
            "actor_id": actor_id,
            "action": action,
            "message": message,
            "data": data or {},
            "created_at": now_iso(),
        }

    def _actor(self, actor_id: str | None) -> dict[str, Any]:
        if not actor_id or not str(actor_id).strip():
            raise WorkflowError(
                "缺少办理主体 actor_id（也可通过 X-Actor-Id 请求头传入）",
                401,
                "ACTOR_REQUIRED",
            )
        key = str(actor_id).strip()
        actor = self.db.get("actor", key)
        if actor is None:
            mapped_id = ACTOR_ALIASES.get(key) or ACTOR_ALIASES.get(key.casefold())
            if mapped_id:
                actor = self.db.get("actor", mapped_id)
        if actor is None:
            for candidate in self.db.list("actor"):
                if candidate.get("role") == key or candidate.get("role_label") == key:
                    actor = candidate
                    break
        if actor is None:
            raise WorkflowError(f"未知办理主体：{actor_id}", 403, "ACTOR_UNKNOWN")
        return actor

    @staticmethod
    def _public_actor(actor: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": actor["id"],
            "name": actor["name"],
            "role": actor["role"],
            "role_label": actor.get("role_label", actor["role"]),
            "region": actor.get("region", ""),
            "assigned_plot_numbers": actor.get("assigned_plot_numbers", []),
        }

    def _case(self, feedback_number: str) -> dict[str, Any]:
        case = self.db.get("feedback_case", feedback_number)
        if case is None:
            for row in self.db.list("feedback_case"):
                if row.get("feedback_number") == feedback_number or row.get("id") == feedback_number:
                    case = row
                    break
        if case is None:
            raise WorkflowError(
                f"反馈号 {feedback_number} 不存在", 404, "FEEDBACK_CASE_NOT_FOUND"
            )
        return case

    def _reply(self, reply_id: str) -> dict[str, Any]:
        reply = self.db.get("public_reply", reply_id)
        if reply is None:
            raise WorkflowError(f"公开答复稿件 {reply_id} 不存在", 404, "REPLY_NOT_FOUND")
        return reply

    def _delivery(self, delivery_id: str) -> dict[str, Any]:
        delivery = self.db.get("delivery", delivery_id)
        if delivery is None:
            raise WorkflowError(f"公众投递 {delivery_id} 不存在", 404, "DELIVERY_NOT_FOUND")
        return delivery

    @staticmethod
    def _compliance_check(reply: dict[str, Any]) -> dict[str, Any]:
        issues: list[str] = []
        texts: list[str] = [str(reply.get("body", ""))]
        for snapshot in reply.get("approval_snapshots", []):
            for item in snapshot.get("items", []):
                if not item.get("public_eligible", False):
                    issues.append(
                        f"核准材料含非公开证据：{item.get('evidence_id')}（{item.get('restriction_reason', '未核准公开')}）"
                    )
                texts.append(str(item.get("excerpt", "")))
        combined = "\n".join(texts)
        if PHONE_RE.search(combined):
            issues.append("公开文本包含电话号码")
        for marker in FORBIDDEN_PUBLIC_MARKERS:
            if marker in combined:
                issues.append(f"公开文本包含禁止带入的材料标记：{marker}")
        return {
            "compliant": not issues,
            "issues": issues,
            "checked_at": now_iso(),
            "checks": [
                "核准联快照完整",
                "引用片段均标记为可公开",
                "未包含其他厂区内部笔录",
                "未包含群众联系方式",
            ],
        }

    def _validate_reply(self, reply: dict[str, Any], *, allow_consumed_by_self: bool = False) -> dict[str, Any]:
        compliance = self._compliance_check(reply)
        if not compliance["compliant"]:
            raise WorkflowError(
                "答复未通过公开许可与敏感信息校验",
                422,
                "REPLY_NOT_PUBLIC_COMPLIANT",
                {"issues": compliance["issues"]},
            )
        reply["compliance"] = compliance

        for slip_id in reply.get("approval_slip_ids", []):
            slip = self.db.get("approval_slip", slip_id)
            if slip is None:
                raise WorkflowError(
                    f"答复引用的事实核准联 {slip_id} 不存在",
                    422,
                    "APPROVAL_SLIP_NOT_FOUND",
                )
            if slip.get("status") != "已核准":
                consumed_by_this = (
                    allow_consumed_by_self and slip.get("consumed_by_reply_id") == reply["id"]
                )
                if slip.get("status") == "已核销" and consumed_by_this:
                    continue
                raise WorkflowError(
                    f"事实核准联 {slip_id} 状态为 {slip.get('status')}，不能用于新的发送",
                    409,
                    "APPROVAL_SLIP_NOT_USABLE",
                    {"slip_id": slip_id, "status": slip.get("status")},
                )
        return compliance

    def _build_continuation(
        self,
        case: dict[str, Any],
        slips: list[dict[str, Any]],
        replies: list[dict[str, Any]],
        deliveries: list[dict[str, Any]],
        messages: list[dict[str, Any]],
    ) -> dict[str, Any]:
        fb = case["feedback_number"]
        case_replies = [r for r in replies if r.get("feedback_number") == fb]
        case_deliveries = [d for d in deliveries if d.get("feedback_number") == fb]
        case_messages = [m for m in messages if m.get("feedback_number") == fb]

        first_replies = [r for r in case_replies if r.get("kind") == "first"]
        delivered_first = next((r for r in first_replies if r.get("state") == "delivered"), None)
        queued_first = next((r for r in first_replies if r.get("state") == "queued"), None)
        revoked_first = next((r for r in first_replies if r.get("state") == "revoked"), None)
        alternative = next((r for r in first_replies if r.get("is_alternative_first")), None)
        correction_draft = next(
            (r for r in case_replies if r.get("kind") == "correction" and r.get("state") in {"ready", "draft"}),
            None,
        )
        correction_queued = next(
            (r for r in case_replies if r.get("kind") == "correction" and r.get("state") == "queued"),
            None,
        )

        queued_delivery = None
        if queued_first and queued_first.get("delivery_id"):
            queued_delivery = next(
                (d for d in case_deliveries if d["id"] == queued_first["delivery_id"]), None
            )
        if queued_delivery is None:
            queued_delivery = next((d for d in case_deliveries if d.get("state") == "queued"), None)

        delivered_evidence = {
            eid
            for reply in case_replies
            if reply.get("state") == "delivered"
            for eid in reply.get("citation_evidence_ids", [])
        }
        pending_evidence = set(queued_first.get("citation_evidence_ids", [])) if queued_first else set()
        approved_facts = [item for slip in slips for item in slip.get("items", [])]
        new_facts = [
            item
            for item in approved_facts
            if item["evidence_id"] not in delivered_evidence
            and item["evidence_id"] not in pending_evidence
        ]
        unconsumed_new_slips = [
            slip
            for slip in slips
            if slip.get("status") == "已核准"
            and any(item["evidence_id"] not in delivered_evidence for item in slip.get("items", []))
        ]

        next_actions: list[dict[str, Any]] = []
        if queued_delivery and queued_delivery.get("state") == "queued":
            next_actions.extend(
                [
                    {
                        "action": "revoke_undelivered_delivery",
                        "method": "POST",
                        "path": f"/api/disclosure/deliveries/{queued_delivery['id']}/revoke",
                        "actor_id": "public-gateway",
                        "condition": "旧投递仍在队列且公众尚未接收",
                        "summary": "公众入口拒收旧投递，回传撤销结果；随后可用乙新稿作为唯一首次答复",
                    },
                    {
                        "action": "deliver_original_delivery",
                        "method": "POST",
                        "path": f"/api/disclosure/deliveries/{queued_delivery['id']}/deliver",
                        "actor_id": "public-gateway",
                        "condition": "公众投递入口接走原稿",
                        "summary": "甲稿成为本反馈号唯一首次答复；新事实只能补正",
                    },
                ]
            )
        if revoked_first and alternative and alternative.get("state") == "ready":
            next_actions.append(
                {
                    "action": "submit_alternative_first_reply",
                    "method": "POST",
                    "path": f"/api/disclosure/replies/{alternative['id']}/submit",
                    "actor_id": case.get("current_handler_id"),
                    "condition": "旧投递已撤销且乙新稿通过核准材料校验",
                    "summary": "将包含新旧核准事实的乙稿送入公众投递队列",
                }
            )
        if alternative and alternative.get("state") == "queued" and alternative.get("delivery_id"):
            next_actions.append(
                {
                    "action": "deliver_alternative_reply",
                    "method": "POST",
                    "path": f"/api/disclosure/deliveries/{alternative['delivery_id']}/deliver",
                    "actor_id": "public-gateway",
                    "summary": "公众入口接收乙稿唯一首次答复",
                }
            )
        if delivered_first and unconsumed_new_slips:
            next_actions.append(
                {
                    "action": "create_correction",
                    "method": "POST",
                    "path": f"/api/disclosure/feedback-cases/{fb}/corrections",
                    "actor_id": case.get("current_handler_id"),
                    "approval_slip_ids": [slip["id"] for slip in unconsumed_new_slips],
                    "condition": "原首次答复已经公众接收，不能撤销",
                    "summary": "按原反馈号将未涵盖新事实登记为补正，不改变旧答复依据",
                }
            )
        if correction_draft:
            next_actions.append(
                {
                    "action": "submit_correction",
                    "method": "POST",
                    "path": f"/api/disclosure/replies/{correction_draft['id']}/submit",
                    "actor_id": case.get("current_handler_id"),
                    "summary": "提交补正投递",
                }
            )
        if correction_queued and correction_queued.get("delivery_id"):
            next_actions.append(
                {
                    "action": "deliver_correction",
                    "method": "POST",
                    "path": f"/api/disclosure/deliveries/{correction_queued['delivery_id']}/deliver",
                    "actor_id": "public-gateway",
                    "summary": "公众接收按原反馈号发出的补正",
                }
            )

        return {
            "feedback_number": fb,
            "can_continue": True,
            "return_to_actor_id": case.get("current_handler_id"),
            "current_owner": {
                "actor_id": case.get("current_handler_id"),
                "region": case.get("current_region"),
                "assigned_plot_numbers": case.get("assigned_plot_numbers", []),
            },
            "delivered_first_reply_id": case.get("delivered_first_reply_id"),
            "queued_first_reply_id": queued_first["id"] if queued_first else None,
            "queued_delivery_id": queued_delivery["id"] if queued_delivery else None,
            "revoked_first_reply_id": revoked_first["id"] if revoked_first else None,
            "alternative_first_reply_id": alternative["id"] if alternative else None,
            "new_approved_facts": new_facts,
            "unconsumed_new_slip_ids": [slip["id"] for slip in unconsumed_new_slips],
            "public_first_reply_count": sum(
                1 for message in case_messages if message.get("kind") == "first"
            ),
            "public_correction_count": sum(
                1 for message in case_messages if message.get("kind") == "correction"
            ),
            "next_actions": next_actions,
            "branch_guidance": {
                "revoke_route": "若有效撤销先于公众接收完成：旧投递撤销，乙稿作为唯一首次答复送出，可同时包含旧核准事实和新增核准事实。",
                "deliver_route": "若甲稿先被公众接收：甲稿是唯一首次答复且不可撤销；乙按原号提交补正，仅发送新增核准事实。",
            },
        }

    def case_view(self, feedback_number: str) -> dict[str, Any]:
        case = self._case(feedback_number)
        fb = case["feedback_number"]
        slips = [s for s in self.db.list("approval_slip") if s.get("feedback_number") == fb]
        replies = [r for r in self.db.list("public_reply") if r.get("feedback_number") == fb]
        deliveries = [d for d in self.db.list("delivery") if d.get("feedback_number") == fb]
        revocations = [r for r in self.db.list("revocation") if r.get("feedback_number") == fb]
        messages = [m for m in self.db.list("public_message") if m.get("feedback_number") == fb]
        events = self.db.list_events(fb)
        continuation = self._build_continuation(
            case, slips, replies, deliveries, messages
        )
        return {
            "ok": True,
            "feedback_number": fb,
            "case": case,
            "approval_slips": slips,
            "replies": replies,
            "deliveries": deliveries,
            "revocations": revocations,
            "public_messages": messages,
            "timeline": events,
            "continuation": continuation,
        }

    # ------------------------------------------------------------- reads

    def list_actors(self) -> dict[str, Any]:
        return {"ok": True, "items": [self._public_actor(a) for a in self.db.list("actor")]}

    def list_evidence(
        self, actor_id: str | None, plot_number: str | None = None
    ) -> dict[str, Any]:
        actor = self._actor(actor_id)
        rows = self.db.list("evidence_fragment")
        role = actor["role"]

        if role == "coorganizer":
            allowed_plots = set(actor.get("assigned_plot_numbers", []))
            if plot_number and plot_number not in allowed_plots:
                raise WorkflowError(
                    f"协办人 {actor['name']} 未被分配地块 {plot_number}，不得核查该厂区证据字段",
                    403,
                    "PLOT_ASSIGNMENT_FORBIDDEN",
                    {
                        "actor_id": actor["id"],
                        "assigned_plot_numbers": sorted(allowed_plots),
                        "requested_plot_number": plot_number,
                    },
                )
            rows = [row for row in rows if row.get("plot_number") in allowed_plots]
            scope = "assigned_plots"
        elif role == "inspection_leader":
            scope = "all_plots"
        elif role == "handler":
            # 经办人通过核准联引用材料；原始证据目录只开放已核准可公开字段。
            rows = [row for row in rows if row.get("public_eligible")]
            scope = "public_eligible_only"
        elif role in {"public_gateway", "public"}:
            raise WorkflowError(
                "公众投递入口和公众无权直接核查内部证据字段",
                403,
                "EVIDENCE_ACCESS_FORBIDDEN",
            )
        else:
            raise WorkflowError(f"未知办理角色：{role}", 403, "ROLE_FORBIDDEN")

        if plot_number:
            rows = [row for row in rows if row.get("plot_number") == plot_number]
        return {
            "ok": True,
            "actor": self._public_actor(actor),
            "access_scope": scope,
            "items": rows,
            "total": len(rows),
        }

    def list_slips(
        self, feedback_number: str | None = None, status: str | None = None
    ) -> dict[str, Any]:
        rows = self.db.list("approval_slip")
        if feedback_number:
            rows = [r for r in rows if r.get("feedback_number") == feedback_number]
        if status:
            rows = [r for r in rows if r.get("status") == status]
        return {"ok": True, "items": rows, "total": len(rows)}

    def list_replies(self, feedback_number: str | None = None) -> dict[str, Any]:
        rows = self.db.list("public_reply")
        if feedback_number:
            rows = [r for r in rows if r.get("feedback_number") == feedback_number]
        return {"ok": True, "items": rows, "total": len(rows)}

    def list_deliveries(self, feedback_number: str | None = None) -> dict[str, Any]:
        rows = self.db.list("delivery")
        if feedback_number:
            rows = [r for r in rows if r.get("feedback_number") == feedback_number]
        return {"ok": True, "items": rows, "total": len(rows)}

    def public_inbox(self, feedback_number: str | None = None) -> dict[str, Any]:
        rows = self.db.list("public_message")
        if feedback_number:
            rows = [r for r in rows if r.get("feedback_number") == feedback_number]
        return {"ok": True, "items": rows, "total": len(rows)}

    # ------------------------------------------------------- approval slips

    def create_approval_slip(self, actor_id: str | None, payload: dict[str, Any]) -> dict[str, Any]:
        actor = self._actor(actor_id)
        if actor["role"] != "inspection_leader":
            raise WorkflowError(
                "只有检查负责人可以选择地块和证据片段并形成事实核准联",
                403,
                "APPROVER_ROLE_FORBIDDEN",
                {"required_role": "inspection_leader", "actual_role": actor["role"]},
            )

        feedback_number = payload.get("feedback_number") or FEEDBACK_NUMBER
        evidence_ids = payload.get("evidence_ids") or []
        if not isinstance(evidence_ids, list) or not evidence_ids:
            raise WorkflowError("核准联至少选择一个证据片段", 422, "EVIDENCE_SELECTION_REQUIRED")

        with self.db.tx() as conn:
            case = self.db.get_in_tx(conn, "feedback_case", feedback_number)
            if case is None:
                raise WorkflowError(
                    f"反馈号 {feedback_number} 不存在", 404, "FEEDBACK_CASE_NOT_FOUND"
                )

            items: list[dict[str, Any]] = []
            selected_plots: list[str] = []
            for evidence_id in evidence_ids:
                evidence = self.db.get_in_tx(conn, "evidence_fragment", str(evidence_id))
                if evidence is None:
                    raise WorkflowError(
                        f"证据片段 {evidence_id} 不存在", 404, "EVIDENCE_NOT_FOUND"
                    )
                if not evidence.get("public_eligible", False):
                    raise WorkflowError(
                        f"证据 {evidence_id}（{evidence.get('field_name')}）不是可公开事实，"
                        "不得进入事实核准联",
                        422,
                        "EVIDENCE_NOT_PUBLIC_APPROVABLE",
                        {
                            "evidence_id": evidence_id,
                            "plot_number": evidence.get("plot_number"),
                            "restriction_reason": evidence.get("restriction_reason"),
                        },
                    )
                plot_number = evidence.get("plot_number")
                if plot_number not in case.get("related_plot_numbers", []):
                    raise WorkflowError(
                        f"证据 {evidence_id} 属于地块 {plot_number}，不在反馈 {feedback_number} "
                        f"授权地块 {case.get('related_plot_numbers')} 内；其他厂区材料不得带入",
                        403,
                        "PLOT_OUTSIDE_CASE_BOUNDARY",
                        {
                            "evidence_id": evidence_id,
                            "requested_plot_number": plot_number,
                            "case_plot_numbers": case.get("related_plot_numbers", []),
                        },
                    )
                snapshot = evidence_snapshot(evidence["id"])
                items.append(snapshot)
                if plot_number not in selected_plots:
                    selected_plots.append(plot_number)

            slip_id = payload.get("slip_id") or self._new_id("AP")
            if self.db.get_in_tx(conn, "approval_slip", slip_id) is not None:
                raise WorkflowError(f"核准联 {slip_id} 已存在", 409, "APPROVAL_SLIP_EXISTS")

            approved_at = now_iso()
            slip = {
                "id": slip_id,
                "slip_number": payload.get("slip_number") or f"FA-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:4].upper()}",
                "feedback_number": feedback_number,
                "inspection_record_ref": payload.get("inspection_record_ref", ""),
                "selected_plot_numbers": selected_plots,
                "leader_actor_id": actor["id"],
                "approver_id": actor["id"],
                "approver_name": actor["name"],
                "approver_role": actor.get("role_label", "检查负责人"),
                "approved_at": approved_at,
                "status": "已核准",
                "items": items,
                "consumed_by_reply_id": None,
                "consumed_at": None,
                "remark": payload.get("remark", ""),
            }
            self.db.upsert(conn, "approval_slip", slip["id"], slip)
            self.db.insert_event(
                conn,
                self._event(
                    action="fact_approval_issued",
                    message=(
                        f"检查负责人{actor['name']}核准{len(items)}个可公开证据片段，"
                        f"形成核准联{slip['slip_number']}"
                    ),
                    feedback_number=feedback_number,
                    entity_type="approval_slip",
                    entity_id=slip["id"],
                    actor_id=actor["id"],
                    data={"evidence_ids": evidence_ids},
                ),
            )

        return {
            "ok": True,
            "message": f"事实核准联 {slip['slip_number']} 已核准，承办人可按快照引用",
            "entry": slip,
            "approval_slip": slip,
        }

    # ------------------------------------------------------------- handoff

    def continue_case(
        self, feedback_number: str, actor_id: str | None, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload = payload or {}
        actor = self._actor(actor_id)
        if actor["role"] not in {"handler", "coorganizer", "inspection_leader"}:
            raise WorkflowError(
                "只有承办经办人、协办人或检查负责人可以提交继续办理请求",
                403,
                "CONTINUE_ROLE_FORBIDDEN",
            )

        with self.db.tx() as conn:
            case = self.db.get_in_tx(conn, "feedback_case", feedback_number)
            if case is None:
                raise WorkflowError(
                    f"反馈号 {feedback_number} 不存在", 404, "FEEDBACK_CASE_NOT_FOUND"
                )

            handoff = None
            if actor["role"] == "handler" and actor["id"] != case.get("current_handler_id"):
                handoff = {
                    "id": self._new_id("HO"),
                    "feedback_number": feedback_number,
                    "from_region": case.get("current_region", ""),
                    "from_handler_id": case.get("current_handler_id"),
                    "to_region": actor.get("region", "") or payload.get("to_region", ""),
                    "to_handler_id": actor["id"],
                    "reason": payload.get("reason") or "乙区接手原反馈，提交继续办理",
                    "requested_at": now_iso(),
                }
                case.setdefault("handoffs", []).append(handoff)
                case["current_region"] = handoff["to_region"]
                case["current_handler_id"] = actor["id"]
                if actor.get("assigned_plot_numbers"):
                    case["assigned_plot_numbers"] = actor["assigned_plot_numbers"]
                case["status"] = "办理中"

            case["updated_at"] = now_iso()
            self.db.upsert(conn, "feedback_case", case["id"], case)
            self.db.insert_event(
                conn,
                self._event(
                    action="case_continued",
                    message=(
                        f"{actor['name']}按原反馈号 {feedback_number} 提交继续办理；"
                        "案件归属变更不影响已编制/已发出答复的核准依据"
                    ),
                    feedback_number=feedback_number,
                    entity_type="feedback_case",
                    entity_id=feedback_number,
                    actor_id=actor["id"],
                    data={"handoff": handoff},
                ),
            )

        view = self.case_view(feedback_number)
        return {
            "ok": True,
            "message": (
                f"已按原反馈号 {feedback_number} 受理继续办理请求，"
                "并返回当前可执行的投递/撤销/补正路径"
            ),
            "entry": view["case"],
            "case": view["case"],
            "handoff": handoff,
            "continuation": view["continuation"],
            "view": view,
        }

    # ------------------------------------------------------------- replies

    def submit_reply(
        self, reply_id: str, actor_id: str | None, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload = payload or {}
        actor = self._actor(actor_id)

        with self.db.tx() as conn:
            reply = self.db.get_in_tx(conn, "public_reply", reply_id)
            if reply is None:
                raise WorkflowError(f"公开答复稿件 {reply_id} 不存在", 404, "REPLY_NOT_FOUND")
            case = self.db.get_in_tx(conn, "feedback_case", reply["feedback_number"])
            if case is None:
                raise WorkflowError(
                    f"反馈号 {reply['feedback_number']} 不存在", 404, "FEEDBACK_CASE_NOT_FOUND"
                )

            if actor["role"] == "handler":
                if actor["id"] not in {reply.get("author_actor_id"), case.get("current_handler_id")}:
                    raise WorkflowError(
                        "只有稿件作者或当前案件承办人可以提交该答复",
                        403,
                        "REPLY_ACTOR_FORBIDDEN",
                    )
            elif actor["role"] not in {"inspection_leader", "public_gateway"}:
                raise WorkflowError("当前角色不能提交公开答复", 403, "REPLY_SUBMIT_ROLE_FORBIDDEN")

            if reply.get("state") == "queued":
                delivery = self.db.get_in_tx(conn, "delivery", reply.get("delivery_id", ""))
                return {
                    "ok": True,
                    "message": f"答复 {reply_id} 已在公众投递队列，请勿重复入队",
                    "reply": reply,
                    "delivery": delivery,
                    "already_queued": True,
                    "continuation": self._build_continuation(
                        case,
                        self.db.list_in_tx(conn, "approval_slip"),
                        self.db.list_in_tx(conn, "public_reply"),
                        self.db.list_in_tx(conn, "delivery"),
                        self.db.list_in_tx(conn, "public_message"),
                    ),
                }

            if reply.get("state") in {"delivered", "revoked"}:
                raise WorkflowError(
                    f"答复当前状态为 {reply.get('state')}，不能重新进入待投递",
                    409,
                    "REPLY_STATE_NOT_SUBMITTABLE",
                    {"state": reply.get("state")},
                )

            self._validate_reply(reply)

            if reply.get("kind") == "first":
                all_replies = self.db.list_in_tx(conn, "public_reply")
                delivered_first = next(
                    (
                        r
                        for r in all_replies
                        if r.get("feedback_number") == reply["feedback_number"]
                        and r.get("kind") == "first"
                        and r.get("state") == "delivered"
                        and r["id"] != reply["id"]
                    ),
                    None,
                )
                if delivered_first is not None:
                    raise WorkflowError(
                        "每个反馈号只能有一份已送达的首次答复；新事实应登记为补正",
                        409,
                        "FIRST_REPLY_ALREADY_DELIVERED",
                        {
                            "feedback_number": reply["feedback_number"],
                            "delivered_first_reply_id": delivered_first["id"],
                            "next_action": "create_correction",
                        },
                    )
                queued_first = next(
                    (
                        r
                        for r in all_replies
                        if r.get("feedback_number") == reply["feedback_number"]
                        and r.get("kind") == "first"
                        and r.get("state") == "queued"
                        and r["id"] != reply["id"]
                    ),
                    None,
                )
                if queued_first is not None:
                    queued_delivery = self.db.get_in_tx(
                        conn, "delivery", queued_first.get("delivery_id", "")
                    )
                    raise WorkflowError(
                        "同一反馈号已有一份首次答复在公众投递队列；请先送达原稿或撤销未送达旧投递",
                        409,
                        "FIRST_REPLY_QUEUE_CONFLICT",
                        {
                            "feedback_number": reply["feedback_number"],
                            "queued_first_reply_id": queued_first["id"],
                            "queued_delivery_id": queued_first.get("delivery_id"),
                            "revoke_path": f"/api/disclosure/deliveries/{queued_first.get('delivery_id')}/revoke",
                            "deliver_path": f"/api/disclosure/deliveries/{queued_first.get('delivery_id')}/deliver",
                        },
                    )
            elif reply.get("kind") == "correction":
                parent = self.db.get_in_tx(conn, "public_reply", reply.get("parent_reply_id", ""))
                if parent is None or parent.get("state") != "delivered":
                    raise WorkflowError(
                        "补正必须关联一份已经公众接收的首次答复",
                        409,
                        "CORRECTION_REQUIRES_DELIVERED_FIRST",
                    )

            delivery_id = reply.get("delivery_id") or self._new_id("D")
            delivery = self.db.get_in_tx(conn, "delivery", delivery_id)
            if delivery is None:
                delivery = {
                    "id": delivery_id,
                    "delivery_number": payload.get("delivery_number")
                    or f"DEL-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}",
                    "feedback_number": reply["feedback_number"],
                    "reply_id": reply["id"],
                    "channel": payload.get("channel", "公众信息公开投递入口"),
                    "sender_actor_id": actor["id"],
                    "gateway_actor_id": "public-gateway",
                    "state": "queued",
                    "created_at": now_iso(),
                    "queued_at": now_iso(),
                    "delivered_at": None,
                    "revoked_at": None,
                    "message_id": None,
                    "revocation_id": None,
                    "attempts": [],
                }
            delivery["state"] = "queued"
            delivery["reply_id"] = reply["id"]
            delivery.setdefault("attempts", []).append(
                {"at": now_iso(), "action": "enqueue", "result": "已进入公众投递队列"}
            )

            reply["state"] = "queued"
            reply["delivery_id"] = delivery_id
            reply["submitted_at"] = now_iso()

            self.db.upsert(conn, "public_reply", reply["id"], reply)
            self.db.upsert(conn, "delivery", delivery["id"], delivery)
            self.db.insert_event(
                conn,
                self._event(
                    action="reply_enqueued",
                    message=f"答复 {reply['id']} 已按核准材料进入公众投递队列",
                    feedback_number=reply["feedback_number"],
                    entity_type="public_reply",
                    entity_id=reply["id"],
                    actor_id=actor["id"],
                    data={"delivery_id": delivery_id, "kind": reply.get("kind")},
                ),
            )

            continuation = self._build_continuation(
                case,
                self.db.list_in_tx(conn, "approval_slip"),
                self.db.list_in_tx(conn, "public_reply"),
                self.db.list_in_tx(conn, "delivery"),
                self.db.list_in_tx(conn, "public_message"),
            )

        return {
            "ok": True,
            "message": f"答复 {reply['id']} 已进入待投递队列；发送前将再次核销事实核准联",
            "reply": reply,
            "delivery": delivery,
            "continuation": continuation,
        }

    # ----------------------------------------------------------- public send

    def deliver_delivery(
        self, delivery_id: str, actor_id: str | None, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload = payload or {}
        actor = self._actor(actor_id)
        if actor["role"] != "public_gateway":
            raise WorkflowError(
                "只有公众投递入口可以执行接收/送达", 403, "GATEWAY_ROLE_FORBIDDEN"
            )

        with self.db.tx() as conn:
            delivery = self.db.get_in_tx(conn, "delivery", delivery_id)
            if delivery is None:
                raise WorkflowError(f"公众投递 {delivery_id} 不存在", 404, "DELIVERY_NOT_FOUND")

            if delivery.get("state") == "delivered":
                message = self.db.get_in_tx(conn, "public_message", delivery.get("message_id", ""))
                return {
                    "ok": True,
                    "message": "该投递已经被公众接收，返回既有送达结果",
                    "delivery": delivery,
                    "public_message": message,
                    "already_delivered": True,
                }
            if delivery.get("state") == "revoked":
                raise WorkflowError(
                    "该旧投递已被撤销/拒收，不能再被公众接走",
                    409,
                    "DELIVERY_REVOKED",
                    {"revocation_id": delivery.get("revocation_id")},
                )
            if delivery.get("state") != "queued":
                raise WorkflowError(
                    f"投递状态 {delivery.get('state')} 不能送达", 409, "DELIVERY_NOT_QUEUED"
                )

            reply = self.db.get_in_tx(conn, "public_reply", delivery["reply_id"])
            if reply is None:
                raise WorkflowError("投递关联的答复稿件不存在", 404, "REPLY_NOT_FOUND")
            case = self.db.get_in_tx(conn, "feedback_case", reply["feedback_number"])
            if case is None:
                raise WorkflowError("反馈案件不存在", 404, "FEEDBACK_CASE_NOT_FOUND")

            self._validate_reply(reply)

            all_replies = self.db.list_in_tx(conn, "public_reply")
            all_messages = self.db.list_in_tx(conn, "public_message")
            if reply.get("kind") == "first":
                delivered_first = next(
                    (
                        r
                        for r in all_replies
                        if r.get("feedback_number") == reply["feedback_number"]
                        and r.get("kind") == "first"
                        and r.get("state") == "delivered"
                        and r["id"] != reply["id"]
                    ),
                    None,
                )
                if delivered_first is not None:
                    raise WorkflowError(
                        "反馈号已有首次答复被公众接收，不能再送达第二份首次答复",
                        409,
                        "FIRST_REPLY_ALREADY_DELIVERED",
                        {"delivered_first_reply_id": delivered_first["id"]},
                    )
            else:
                parent = self.db.get_in_tx(conn, "public_reply", reply.get("parent_reply_id", ""))
                if parent is None or parent.get("state") != "delivered":
                    raise WorkflowError(
                        "补正的原首次答复尚未送达，不能发送补正",
                        409,
                        "CORRECTION_REQUIRES_DELIVERED_FIRST",
                    )

            # 发送前核销核准联；同一事务内完成，避免“已发送但未核销”。
            slips: list[dict[str, Any]] = []
            for slip_id in reply.get("approval_slip_ids", []):
                slip = self.db.get_in_tx(conn, "approval_slip", slip_id)
                if slip is None:
                    raise WorkflowError(f"核准联 {slip_id} 不存在", 422, "APPROVAL_SLIP_NOT_FOUND")
                if slip.get("status") == "已核销" and slip.get("consumed_by_reply_id") != reply["id"]:
                    raise WorkflowError(
                        f"核准联 {slip_id} 已被其他答复核销",
                        409,
                        "APPROVAL_SLIP_CONSUMED",
                        {"consumed_by_reply_id": slip.get("consumed_by_reply_id")},
                    )
                if slip.get("status") != "已核准":
                    raise WorkflowError(
                        f"核准联 {slip_id} 状态不可发送：{slip.get('status')}",
                        409,
                        "APPROVAL_SLIP_NOT_USABLE",
                    )
                slips.append(slip)

            message_count = len(
                [m for m in all_messages if m.get("feedback_number") == reply["feedback_number"]]
            )
            received_at = now_iso()
            message_id = f"PUB-MSG-{datetime.now():%Y%m%d}-{message_count + 1:03d}-{uuid.uuid4().hex[:4].upper()}"
            approver_names = list(
                dict.fromkeys(
                    snapshot.get("approver_name", "")
                    for snapshot in reply.get("approval_snapshots", [])
                    if snapshot.get("approver_name")
                )
            )
            public_message = {
                "id": message_id,
                "message_number": f"PUB-{datetime.now():%Y%m%d}-{message_count + 1:03d}",
                "feedback_number": reply["feedback_number"],
                "reply_id": reply["id"],
                "delivery_id": delivery["id"],
                "kind": reply.get("kind", "first"),
                "public_sequence": message_count + 1,
                "title": reply.get("title", ""),
                "body": reply.get("body", ""),
                "author_actor_id": reply.get("author_actor_id"),
                "author_name": reply.get("author_name"),
                "region_at_creation": reply.get("region_at_creation"),
                "approval_snapshots": reply.get("approval_snapshots", []),
                "approver_names": approver_names,
                "approval_slip_ids": reply.get("approval_slip_ids", []),
                "citation_evidence_ids": reply.get("citation_evidence_ids", []),
                "channel": delivery.get("channel"),
                "received_at": received_at,
                "status": "公众已接收",
            }
            self.db.upsert(conn, "public_message", message_id, public_message)

            delivery["state"] = "delivered"
            delivery["delivered_at"] = received_at
            delivery["message_id"] = message_id
            delivery.setdefault("attempts", []).append(
                {"at": received_at, "action": "deliver", "result": "公众已接收"}
            )
            reply["state"] = "delivered"
            reply["delivered_at"] = received_at
            reply["public_message_id"] = message_id

            for slip in slips:
                slip["status"] = "已核销"
                slip["consumed_by_reply_id"] = reply["id"]
                slip["consumed_at"] = received_at
                self.db.upsert(conn, "approval_slip", slip["id"], slip)

            if reply.get("kind") == "first":
                case["delivered_first_reply_id"] = reply["id"]
                case["candidate_first_reply_id"] = reply["id"]
                case["status"] = "首次答复已送达"
            else:
                case.setdefault("correction_reply_ids", []).append(reply["id"])
                case["status"] = "补正已送达"
            case["updated_at"] = received_at

            self.db.upsert(conn, "public_reply", reply["id"], reply)
            self.db.upsert(conn, "delivery", delivery["id"], delivery)
            self.db.upsert(conn, "feedback_case", case["id"], case)
            self.db.insert_event(
                conn,
                self._event(
                    action="public_reply_delivered",
                    message=(
                        f"公众已接收{reply.get('kind')}答复 {reply['id']}；"
                        f"核准联 {', '.join(reply.get('approval_slip_ids', []))} 已核销"
                    ),
                    feedback_number=reply["feedback_number"],
                    entity_type="public_message",
                    entity_id=message_id,
                    actor_id=actor["id"],
                    data={
                        "reply_id": reply["id"],
                        "delivery_id": delivery["id"],
                        "kind": reply.get("kind"),
                    },
                ),
            )

            continuation = self._build_continuation(
                case,
                self.db.list_in_tx(conn, "approval_slip"),
                self.db.list_in_tx(conn, "public_reply"),
                self.db.list_in_tx(conn, "delivery"),
                self.db.list_in_tx(conn, "public_message"),
            )

        return {
            "ok": True,
            "message": f"公众已接收{public_message['kind']}答复，事实核准联已在发送前核销",
            "delivery": delivery,
            "reply": reply,
            "public_message": public_message,
            "continuation": continuation,
        }

    # ------------------------------------------------------------ revocation

    def revoke_delivery(
        self, delivery_id: str, actor_id: str | None, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload = payload or {}
        actor = self._actor(actor_id)
        if actor["role"] not in {"public_gateway", "handler", "inspection_leader"}:
            raise WorkflowError("当前角色不能撤销公众投递", 403, "REVOKE_ROLE_FORBIDDEN")

        existing_revocation = next(
            (
                r
                for r in self.db.list("revocation")
                if r.get("delivery_id") == delivery_id
            ),
            None,
        )

        with self.db.tx() as conn:
            delivery = self.db.get_in_tx(conn, "delivery", delivery_id)
            if delivery is None:
                raise WorkflowError(f"公众投递 {delivery_id} 不存在", 404, "DELIVERY_NOT_FOUND")
            reply = self.db.get_in_tx(conn, "public_reply", delivery["reply_id"])
            if reply is None:
                raise WorkflowError("投递关联答复不存在", 404, "REPLY_NOT_FOUND")
            case = self.db.get_in_tx(conn, "feedback_case", reply["feedback_number"])

            if delivery.get("state") == "delivered":
                raise WorkflowError(
                    "旧答复已经被公众接收，不能撤销；新增事实只能按原反馈号发送补正",
                    409,
                    "DELIVERY_ALREADY_RECEIVED",
                    {
                        "delivery_id": delivery_id,
                        "message_id": delivery.get("message_id"),
                        "feedback_number": reply["feedback_number"],
                        "next_action": "create_correction",
                        "correction_path": f"/api/disclosure/feedback-cases/{reply['feedback_number']}/corrections",
                    },
                )

            if delivery.get("state") == "revoked":
                revocation = self.db.get_in_tx(
                    conn, "revocation", delivery.get("revocation_id", "")
                )
                continuation = self._build_continuation(
                    case,
                    self.db.list_in_tx(conn, "approval_slip"),
                    self.db.list_in_tx(conn, "public_reply"),
                    self.db.list_in_tx(conn, "delivery"),
                    self.db.list_in_tx(conn, "public_message"),
                )
                return {
                    "ok": True,
                    "message": "旧投递此前已撤销，返回既有撤销结果",
                    "revocation": revocation,
                    "delivery": delivery,
                    "reply": reply,
                    "already_revoked": True,
                    "continuation": continuation,
                }

            if delivery.get("state") != "queued":
                raise WorkflowError(
                    f"投递状态 {delivery.get('state')}，不满足可撤销条件",
                    409,
                    "DELIVERY_NOT_REVOCABLE",
                )

            compliance = self._compliance_check(reply)
            if not compliance["compliant"]:
                raise WorkflowError(
                    "旧稿未通过当前公开许可校验，不能作为有效撤销对象",
                    422,
                    "REPLY_NOT_PUBLIC_COMPLIANT",
                    {"issues": compliance["issues"]},
                )

            revoked_at = now_iso()
            revocation_id = self._new_id("RV")
            revocation = {
                "id": revocation_id,
                "revocation_number": f"RV-{datetime.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}",
                "feedback_number": reply["feedback_number"],
                "delivery_id": delivery_id,
                "reply_id": reply["id"],
                "kind": reply.get("kind", "first"),
                "conditional_revocation": True,
                "eligibility": {
                    "eligible": True,
                    "conditions": [
                        "投递仍处于公众投递队列",
                        "尚未生成公众接收记录",
                        "旧稿及其核准材料符合当前公开许可",
                    ],
                    "checked_at": revoked_at,
                },
                "reason": payload.get("reason")
                or "公众入口拒收仍未送达的旧投递，并回传撤销结果",
                "requested_by_actor_id": actor["id"],
                "processed_by_actor_id": actor["id"],
                "processed_by_name": actor["name"],
                "result": "撤销成功：旧投递未送达，公众入口已拒收，撤销结果已回传原反馈办理链",
                "created_at": revoked_at,
            }
            self.db.upsert(conn, "revocation", revocation_id, revocation)

            delivery["state"] = "revoked"
            delivery["revoked_at"] = revoked_at
            delivery["revocation_id"] = revocation_id
            delivery.setdefault("attempts", []).append(
                {"at": revoked_at, "action": "revoke", "result": "未送达拒收并撤销"}
            )
            reply["state"] = "revoked"
            reply["revoked_at"] = revoked_at
            reply["revocation_id"] = revocation_id

            if case is not None:
                case.setdefault("revoked_reply_ids", []).append(reply["id"])
                if case.get("active_delivery_id") == delivery_id:
                    case["active_delivery_id"] = None
                case["updated_at"] = revoked_at

            self.db.upsert(conn, "delivery", delivery["id"], delivery)
            self.db.upsert(conn, "public_reply", reply["id"], reply)
            if case is not None:
                self.db.upsert(conn, "feedback_case", case["id"], case)
            self.db.insert_event(
                conn,
                self._event(
                    action="delivery_revoked",
                    message=(
                        f"公众入口撤销未送达旧投递 {delivery_id}；撤销结果 {revocation['revocation_number']} "
                        "已返回原反馈办理链"
                    ),
                    feedback_number=reply["feedback_number"],
                    entity_type="revocation",
                    entity_id=revocation_id,
                    actor_id=actor["id"],
                    data={"delivery_id": delivery_id, "reply_id": reply["id"]},
                ),
            )

            continuation = self._build_continuation(
                case or self._case(reply["feedback_number"]),
                self.db.list_in_tx(conn, "approval_slip"),
                self.db.list_in_tx(conn, "public_reply"),
                self.db.list_in_tx(conn, "delivery"),
                self.db.list_in_tx(conn, "public_message"),
            )

        return {
            "ok": True,
            "message": revocation["result"],
            "revocation": revocation,
            "delivery": delivery,
            "reply": reply,
            "continuation": continuation,
        }

    # ------------------------------------------------------------ correction

    def create_correction(
        self, feedback_number: str, actor_id: str | None, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        payload = payload or {}
        actor = self._actor(actor_id)
        if actor["role"] not in {"handler", "inspection_leader"}:
            raise WorkflowError("只有当前承办经办人可以按原反馈号登记补正", 403, "CORRECTION_ROLE_FORBIDDEN")

        with self.db.tx() as conn:
            case = self.db.get_in_tx(conn, "feedback_case", feedback_number)
            if case is None:
                raise WorkflowError(
                    f"反馈号 {feedback_number} 不存在", 404, "FEEDBACK_CASE_NOT_FOUND"
                )
            if actor["role"] == "handler" and actor["id"] != case.get("current_handler_id"):
                raise WorkflowError(
                    f"案件当前由 {case.get('current_handler_id')} 承办，乙区之外的经办人不能登记补正",
                    403,
                    "CASE_OWNER_FORBIDDEN",
                )

            parent_id = case.get("delivered_first_reply_id")
            parent = self.db.get_in_tx(conn, "public_reply", parent_id or "")
            if parent is None or parent.get("state") != "delivered":
                raise WorkflowError(
                    "原反馈尚无已被公众接收的首次答复；新事实应进入尚未办成的首次答复，"
                    "不能登记为补正",
                    409,
                    "CORRECTION_REQUIRES_DELIVERED_FIRST",
                    {
                        "feedback_number": feedback_number,
                        "delivered_first_reply_id": parent_id,
                        "next_action": "revoke_or_submit_first",
                    },
                )

            slip_ids = list(payload.get("approval_slip_ids") or [])
            source_reply_id = payload.get("source_reply_id")
            if not slip_ids and source_reply_id:
                source = self.db.get_in_tx(conn, "public_reply", str(source_reply_id))
                if source is None:
                    raise WorkflowError(f"来源稿件 {source_reply_id} 不存在", 404, "REPLY_NOT_FOUND")
                slip_ids = [
                    sid
                    for sid in source.get("approval_slip_ids", [])
                    if (slip := self.db.get_in_tx(conn, "approval_slip", sid))
                    and slip.get("status") == "已核准"
                ]
            if not slip_ids:
                raise WorkflowError(
                    "补正必须引用至少一个已核准且尚未核销的事实核准联",
                    422,
                    "CORRECTION_APPROVAL_REQUIRED",
                )

            slips: list[dict[str, Any]] = []
            parent_evidence = set(parent.get("citation_evidence_ids", []))
            new_evidence: list[str] = []
            for slip_id in slip_ids:
                slip = self.db.get_in_tx(conn, "approval_slip", str(slip_id))
                if slip is None:
                    raise WorkflowError(f"核准联 {slip_id} 不存在", 404, "APPROVAL_SLIP_NOT_FOUND")
                if slip.get("feedback_number") != feedback_number:
                    raise WorkflowError(
                        f"核准联 {slip_id} 不属于反馈 {feedback_number}",
                        403,
                        "SLIP_FEEDBACK_MISMATCH",
                    )
                if slip.get("status") != "已核准":
                    raise WorkflowError(
                        f"核准联 {slip_id} 状态为 {slip.get('status')}，不能用于补正",
                        409,
                        "APPROVAL_SLIP_NOT_USABLE",
                    )
                for item in slip.get("items", []):
                    if not item.get("public_eligible", False):
                        raise WorkflowError(
                            f"核准联 {slip_id} 含非公开片段 {item.get('evidence_id')}",
                            422,
                            "EVIDENCE_NOT_PUBLIC_APPROVABLE",
                        )
                    if item.get("plot_number") not in case.get("related_plot_numbers", []):
                        raise WorkflowError(
                            "补正引用了反馈地块边界外的材料",
                            403,
                            "PLOT_OUTSIDE_CASE_BOUNDARY",
                        )
                    if item["evidence_id"] not in parent_evidence:
                        new_evidence.append(item["evidence_id"])
                slips.append(slip)

            if not new_evidence and not payload.get("allow_duplicate_facts", False):
                raise WorkflowError(
                    "所选核准事实已包含在原首次答复中；补正应记录尚未涵盖的新事实",
                    422,
                    "NO_NEW_FACT_FOR_CORRECTION",
                    {"parent_reply_id": parent["id"]},
                )

            if payload.get("body"):
                body = str(payload["body"])
            else:
                lines = [
                    f"关于原反馈号 {feedback_number} 首次答复（{parent['id']}）的补正说明：",
                    "因案件交接后核验到尚未涵盖的新增可公开事实，现依据下列事实核准联补充公开：",
                ]
                index = 1
                for slip in slips:
                    for item in slip.get("items", []):
                        lines.append(
                            f"{index}. 【{item.get('plot_number')}·{item.get('field_name')}】"
                            f"{item.get('excerpt')}（核准人：{slip.get('approver_name')}，"
                            f"核准时间：{slip.get('approved_at')}，核准联：{slip.get('slip_number')}）"
                        )
                        index += 1
                lines.append(
                    "本补正按原反馈号办理，不改变原首次答复发出时所使用的摘录、核准人和核准联依据。"
                )
                body = "\n".join(lines)

            correction_count = len(case.get("correction_reply_ids", [])) + 1
            correction_id = self._new_id("R-CORR")
            correction = {
                "id": correction_id,
                "reply_number": f"RPL-{feedback_number}-CORR-{correction_count:02d}",
                "feedback_number": feedback_number,
                "kind": "correction",
                "sequence": correction_count,
                "title": payload.get("title")
                or f"关于{feedback_number}首次答复的补正（新增核准事实第{correction_count}次）",
                "author_actor_id": actor["id"],
                "author_name": actor["name"],
                "region_at_creation": actor.get("region", ""),
                "body": body,
                "approval_slip_ids": [slip["id"] for slip in slips],
                "citation_evidence_ids": [
                    item["evidence_id"] for slip in slips for item in slip.get("items", [])
                ],
                "approval_snapshots": [slip_snapshot(slip) for slip in slips],
                "state": "ready",
                "delivery_id": None,
                "parent_reply_id": parent["id"],
                "correction_number": f"CORR-{feedback_number}-{correction_count:02d}",
                "is_alternative_first": False,
                "created_at": now_iso(),
                "submitted_at": None,
                "delivered_at": None,
                "revoked_at": None,
                "compliance": {"compliant": True, "issues": [], "checked_at": now_iso()},
            }
            correction["compliance"] = self._compliance_check(correction)
            if not correction["compliance"]["compliant"]:
                raise WorkflowError(
                    "补正内容未通过公开许可校验",
                    422,
                    "REPLY_NOT_PUBLIC_COMPLIANT",
                    {"issues": correction["compliance"]["issues"]},
                )

            self.db.upsert(conn, "public_reply", correction["id"], correction)
            self.db.insert_event(
                conn,
                self._event(
                    action="correction_created",
                    message=(
                        f"乙区按原反馈号创建补正 {correction['correction_number']}，"
                        f"引用新增核准联 {', '.join(correction['approval_slip_ids'])}"
                    ),
                    feedback_number=feedback_number,
                    entity_type="public_reply",
                    entity_id=correction["id"],
                    actor_id=actor["id"],
                    data={"parent_reply_id": parent["id"], "new_evidence_ids": new_evidence},
                ),
            )

        view = self.case_view(feedback_number)
        return {
            "ok": True,
            "message": f"已按原反馈号登记补正 {correction['correction_number']}，可提交投递",
            "entry": correction,
            "reply": correction,
            "continuation": view["continuation"],
        }

    # ------------------------------------------------------------- audit

    def invariants(self) -> dict[str, Any]:
        checks: list[dict[str, Any]] = []
        all_messages = self.db.list("public_message")
        all_replies = self.db.list("public_reply")
        all_slips = self.db.list("approval_slip")

        for case in self.db.list("feedback_case"):
            fb = case["feedback_number"]
            messages = [m for m in all_messages if m.get("feedback_number") == fb]
            first_messages = [m for m in messages if m.get("kind") == "first"]
            checks.append(
                {
                    "check": "one_received_first_reply_per_feedback",
                    "feedback_number": fb,
                    "ok": len(first_messages) <= 1,
                    "actual": len(first_messages),
                    "message_ids": [m["id"] for m in first_messages],
                }
            )

            for message in messages:
                combined = json_dumps(message)
                leaked = [
                    marker
                    for marker in ("13900001234", "EV-PLOT004-TRANSCRIPT", "EV-PLOT004-CONTACT")
                    if marker in combined
                ]
                phone = PHONE_RE.findall(message.get("body", ""))
                checks.append(
                    {
                        "check": "public_message_has_no_other_district_restricted_material",
                        "feedback_number": fb,
                        "message_id": message["id"],
                        "ok": not leaked and not phone,
                        "leaked_markers": leaked,
                        "phone_matches": phone,
                    }
                )

            for reply in [r for r in all_replies if r.get("feedback_number") == fb]:
                if reply.get("state") == "delivered":
                    snapshots = reply.get("approval_snapshots", [])
                    checks.append(
                        {
                            "check": "delivered_reply_keeps_issuance_approval_snapshot",
                            "feedback_number": fb,
                            "reply_id": reply["id"],
                            "ok": bool(snapshots)
                            and all(s.get("approver_name") and s.get("items") for s in snapshots),
                            "approvers": [s.get("approver_name") for s in snapshots],
                        }
                    )

        for slip in all_slips:
            if slip.get("status") == "已核销":
                consumed_reply = next(
                    (r for r in all_replies if r.get("id") == slip.get("consumed_by_reply_id")),
                    None,
                )
                checks.append(
                    {
                        "check": "consumed_slip_bound_to_delivered_or_queued_reply",
                        "slip_id": slip["id"],
                        "ok": consumed_reply is not None,
                        "consumed_by_reply_id": slip.get("consumed_by_reply_id"),
                    }
                )

        ok = all(check["ok"] for check in checks)
        return {"ok": ok, "checks": checks, "summary": {"checks": len(checks), "failed": sum(not c["ok"] for c in checks)}}


def json_dumps(value: Any) -> str:
    import json

    return json.dumps(value, ensure_ascii=False)


# Shared singleton used by the HTTP router and the application.
workflow = DisclosureWorkflow()
