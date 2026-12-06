"""确定性场景种子：同一反馈号下的甲稿、乙新稿、核准联和投递队列。

场景中的地块边界刻意包含：
- PLOT-002：本次反馈、乙区协办人被授权核查的地块；
- PLOT-004：另一厂区，含不得进入公开答复的内部笔录和群众联系方式。
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

FEEDBACK_NUMBER = "FB-2026-1206-001"
PLOT_CASE = "PLOT-002"
PLOT_OTHER = "PLOT-004"

ACTORS: list[dict[str, Any]] = [
    {
        "id": "inspection-leader-he",
        "name": "何永强",
        "role": "inspection_leader",
        "role_label": "检查负责人",
        "region": "生态环境执法检查支队",
        "assigned_plot_numbers": [],
    },
    {
        "id": "coorganizer-zhou",
        "name": "周敏",
        "role": "coorganizer",
        "role_label": "协办人",
        "region": "乙区",
        "assigned_plot_numbers": ["PLOT-002"],
    },
    {
        "id": "handler-jia",
        "name": "甲经办人",
        "role": "handler",
        "role_label": "原承办经办人",
        "region": "甲区",
        "assigned_plot_numbers": ["PLOT-002"],
    },
    {
        "id": "handler-yi",
        "name": "乙经办人",
        "role": "handler",
        "role_label": "乙区承办经办人",
        "region": "乙区",
        "assigned_plot_numbers": ["PLOT-002"],
    },
    {
        "id": "public-gateway",
        "name": "公众投递入口",
        "role": "public_gateway",
        "role_label": "公众投递入口",
        "region": "公众服务渠道",
        "assigned_plot_numbers": [],
    },
    {
        "id": "public-citizen",
        "name": "公众申请人",
        "role": "public",
        "role_label": "公众",
        "region": "",
        "assigned_plot_numbers": [],
    },
]

EVIDENCE: list[dict[str, Any]] = [
    {
        "id": "EV-PLOT002-CHECK-20261010",
        "plot_number": "PLOT-002",
        "plant_name": "江城电镀集团",
        "source_module": "enterprise_super",
        "source_record_id": 3,
        "source_type": "现场检查记录",
        "field_name": "现场核查结论",
        "evidence_text": (
            "2026-10-10现场检查：江城电镀集团含镍废水处理设施运行正常，"
            "含镍废水排放达标；监管档案编号 ES-003。"
        ),
        "public_excerpt": (
            "2026年10月10日现场核查显示，江城电镀集团含镍废水处理设施运行正常，"
            "含镍废水排放达标。"
        ),
        "public_eligible": True,
        "sensitivity_level": "public",
        "restriction_reason": "",
    },
    {
        "id": "EV-PLOT002-RECHECK-20261202",
        "plot_number": "PLOT-002",
        "plant_name": "江城电镀集团",
        "source_module": "enterprise_super",
        "source_record_id": 6,
        "source_type": "复核检查记录",
        "field_name": "雨水排口土壤筛查",
        "evidence_text": (
            "2026-12-02复核检查：PLOT-002电镀车间雨水排口下游0-20cm土壤总镍"
            "快速筛查值为186 mg/kg，高于建设用地第二类用地筛选值150 mg/kg；"
            "已采集复核样品并要求企业排查雨水管网。"
        ),
        "public_excerpt": (
            "2026年12月2日复核发现，PLOT-002电镀车间雨水排口下游表层土壤总镍"
            "筛查值为186 mg/kg，高于150 mg/kg筛选值；已采集复核样品并启动管网排查。"
        ),
        "public_eligible": True,
        "sensitivity_level": "public",
        "restriction_reason": "",
    },
    {
        "id": "EV-PLOT004-PUBLIC-DDT",
        "plot_number": "PLOT-004",
        "plant_name": "江城农药集团",
        "source_module": "detect_result",
        "source_record_id": 5,
        "source_type": "检测结果",
        "field_name": "DDT检测结论",
        "evidence_text": "PLOT-004地块DDT检出值12.3 mg/kg，标准限值1.0 mg/kg，判定超标。",
        "public_excerpt": "PLOT-004地块DDT检出值12.3 mg/kg，超过1.0 mg/kg标准限值，已纳入高风险管控。",
        "public_eligible": True,
        "sensitivity_level": "public",
        "restriction_reason": "",
    },
    {
        "id": "EV-PLOT004-TRANSCRIPT-20260920",
        "plot_number": "PLOT-004",
        "plant_name": "江城农药集团",
        "source_module": "enterprise_super",
        "source_record_id": 2,
        "source_type": "内部检查笔录",
        "field_name": "内部检查笔录",
        "evidence_text": (
            "2026-09-20内部笔录：废水站巡检员称8月曾见危废暂存间地面有黄色积液，"
            "企业负责人要求不要将该情况写入对外公开材料。"
        ),
        "public_excerpt": "",
        "public_eligible": False,
        "sensitivity_level": "internal_record",
        "restriction_reason": "内部执法笔录，尚未被核准为可公开事实",
    },
    {
        "id": "EV-PLOT004-CONTACT-20260910",
        "plot_number": "PLOT-004",
        "plant_name": "江城农药集团",
        "source_module": "public_disclose",
        "source_record_id": 2,
        "source_type": "公众反馈附件",
        "field_name": "群众联系方式",
        "evidence_text": (
            "PLOT-004周边居民代表刘某某，联系电话13900001234，"
            "住址为城西农药厂东侧宿舍3栋；要求电话回访。"
        ),
        "public_excerpt": "",
        "public_eligible": False,
        "sensitivity_level": "personal_contact",
        "restriction_reason": "包含群众姓名、电话号码和住址等个人信息",
    },
]

EVIDENCE_BY_ID = {item["id"]: item for item in EVIDENCE}


def evidence_snapshot(evidence_id: str) -> dict[str, Any]:
    evidence = EVIDENCE_BY_ID[evidence_id]
    return {
        "evidence_id": evidence["id"],
        "plot_number": evidence["plot_number"],
        "plant_name": evidence["plant_name"],
        "source_module": evidence["source_module"],
        "source_record_id": evidence["source_record_id"],
        "source_type": evidence["source_type"],
        "field_name": evidence["field_name"],
        "excerpt": evidence["public_excerpt"] or evidence["evidence_text"],
        "public_eligible": evidence["public_eligible"],
        "sensitivity_level": evidence["sensitivity_level"],
        "restriction_reason": evidence["restriction_reason"],
    }


def slip_snapshot(slip: dict[str, Any]) -> dict[str, Any]:
    return {
        "slip_id": slip["id"],
        "slip_number": slip["slip_number"],
        "feedback_number": slip["feedback_number"],
        "plot_numbers": slip["selected_plot_numbers"],
        "leader_actor_id": slip["leader_actor_id"],
        "approver_id": slip["approver_id"],
        "approver_name": slip["approver_name"],
        "approver_role": slip["approver_role"],
        "approved_at": slip["approved_at"],
        "items": deepcopy(slip["items"]),
    }


SLIP_1: dict[str, Any] = {
    "id": "AP-20261201-01",
    "slip_number": "FA-2026-1201-01",
    "feedback_number": FEEDBACK_NUMBER,
    "inspection_record_ref": "enterprise_super#3",
    "selected_plot_numbers": ["PLOT-002"],
    "leader_actor_id": "inspection-leader-he",
    "approver_id": "inspection-leader-he",
    "approver_name": "何永强",
    "approver_role": "检查负责人",
    "approved_at": "2026-12-01T10:30:00+08:00",
    "status": "已核准",
    "items": [evidence_snapshot("EV-PLOT002-CHECK-20261010")],
    "consumed_by_reply_id": None,
    "consumed_at": None,
    "remark": "仅核准可公开的现场检查结论片段",
}

SLIP_2: dict[str, Any] = {
    "id": "AP-20261205-02",
    "slip_number": "FA-2026-1205-02",
    "feedback_number": FEEDBACK_NUMBER,
    "inspection_record_ref": "enterprise_super#6",
    "selected_plot_numbers": ["PLOT-002"],
    "leader_actor_id": "inspection-leader-he",
    "approver_id": "inspection-leader-he",
    "approver_name": "何永强",
    "approver_role": "检查负责人",
    "approved_at": "2026-12-05T16:20:00+08:00",
    "status": "已核准",
    "items": [evidence_snapshot("EV-PLOT002-RECHECK-20261202")],
    "consumed_by_reply_id": None,
    "consumed_at": None,
    "remark": "核准乙区交接后补充的复核事实",
}

CASE: dict[str, Any] = {
    "id": FEEDBACK_NUMBER,
    "feedback_number": FEEDBACK_NUMBER,
    "title": "公众申请公开PLOT-002电镀地块现场检查及最新核查情况",
    "channel": "政府信息公开申请",
    "applicant_actor_id": "public-citizen",
    "related_plot_numbers": ["PLOT-002"],
    "current_region": "甲区",
    "current_handler_id": "handler-jia",
    "assigned_plot_numbers": ["PLOT-002"],
    "status": "办理中",
    "candidate_first_reply_id": "R-FB20261206-01-JIA",
    "delivered_first_reply_id": None,
    "active_delivery_id": "D-FB20261206-01-JIA",
    "handoffs": [],
    "revoked_reply_ids": [],
    "correction_reply_ids": [],
    "created_at": "2026-12-06T07:50:00+08:00",
    "updated_at": "2026-12-06T08:40:00+08:00",
}

REPLY_JIA: dict[str, Any] = {
    "id": "R-FB20261206-01-JIA",
    "reply_number": "RPL-FB2026-001-JIA",
    "feedback_number": FEEDBACK_NUMBER,
    "kind": "first",
    "sequence": 1,
    "title": "关于FB-2026-1206-001政府信息公开申请的首次答复（甲稿）",
    "author_actor_id": "handler-jia",
    "author_name": "甲经办人",
    "region_at_creation": "甲区",
    "body": (
        "甲区承办人根据事实核准联FA-2026-1201-01答复如下：\n"
        "2026年10月10日现场核查显示，江城电镀集团含镍废水处理设施运行正常，"
        "含镍废水排放达标。\n"
        "以上摘录已经检查负责人何永强于2026-12-01核准。"
    ),
    "approval_slip_ids": ["AP-20261201-01"],
    "citation_evidence_ids": ["EV-PLOT002-CHECK-20261010"],
    "approval_snapshots": [slip_snapshot(SLIP_1)],
    "state": "queued",
    "delivery_id": "D-FB20261206-01-JIA",
    "parent_reply_id": None,
    "correction_number": None,
    "is_alternative_first": False,
    "created_at": "2026-12-06T08:20:00+08:00",
    "submitted_at": "2026-12-06T08:40:00+08:00",
    "delivered_at": None,
    "revoked_at": None,
    "compliance": {
        "compliant": True,
        "issues": [],
        "checked_at": "2026-12-06T08:39:00+08:00",
        "checks": ["核准联有效", "摘录均为可公开字段", "未含其他厂区内部笔录", "未含群众联系方式"],
    },
}

REPLY_YI: dict[str, Any] = {
    "id": "R-FB20261206-02-YI",
    "reply_number": "RPL-FB2026-002-YI-NEW",
    "feedback_number": FEEDBACK_NUMBER,
    "kind": "first",
    "sequence": 1,
    "title": "关于FB-2026-1206-001政府信息公开申请的答复（乙区交接新稿）",
    "author_actor_id": "handler-yi",
    "author_name": "乙经办人",
    "region_at_creation": "乙区",
    "body": (
        "乙区承办人根据事实核准联FA-2026-1201-01、FA-2026-1205-02答复如下：\n"
        "一、2026年10月10日现场核查显示，江城电镀集团含镍废水处理设施运行正常，"
        "含镍废水排放达标。\n"
        "二、2026年12月2日复核发现，PLOT-002电镀车间雨水排口下游表层土壤总镍"
        "筛查值为186 mg/kg，高于150 mg/kg筛选值；已采集复核样品并启动管网排查。\n"
        "以上摘录均经检查负责人何永强核准，核准时间分别为2026-12-01和2026-12-05。"
    ),
    "approval_slip_ids": ["AP-20261201-01", "AP-20261205-02"],
    "citation_evidence_ids": [
        "EV-PLOT002-CHECK-20261010",
        "EV-PLOT002-RECHECK-20261202",
    ],
    "approval_snapshots": [slip_snapshot(SLIP_1), slip_snapshot(SLIP_2)],
    "state": "ready",
    "delivery_id": None,
    "parent_reply_id": None,
    "correction_number": None,
    "is_alternative_first": True,
    "prepared_during_handoff": True,
    "created_at": "2026-12-06T09:10:00+08:00",
    "submitted_at": None,
    "delivered_at": None,
    "revoked_at": None,
    "compliance": {
        "compliant": True,
        "issues": [],
        "checked_at": "2026-12-06T09:12:00+08:00",
        "checks": ["两份核准联均有效", "新增事实已核准", "仅引用PLOT-002可公开字段", "未带入PLOT-004材料"],
    },
}

DELIVERY_JIA: dict[str, Any] = {
    "id": "D-FB20261206-01-JIA",
    "delivery_number": "DEL-FB2026-001-JIA",
    "feedback_number": FEEDBACK_NUMBER,
    "reply_id": REPLY_JIA["id"],
    "channel": "公众信息公开投递入口",
    "sender_actor_id": "handler-jia",
    "gateway_actor_id": "public-gateway",
    "state": "queued",
    "created_at": "2026-12-06T08:40:00+08:00",
    "queued_at": "2026-12-06T08:40:00+08:00",
    "delivered_at": None,
    "revoked_at": None,
    "message_id": None,
    "revocation_id": None,
    "attempts": [
        {"at": "2026-12-06T08:40:00+08:00", "action": "enqueue", "result": "已进入公众投递队列"}
    ],
}

EVENTS: list[dict[str, Any]] = [
    {
        "id": "EVT-SEED-001",
        "feedback_number": FEEDBACK_NUMBER,
        "entity_type": "feedback_case",
        "entity_id": FEEDBACK_NUMBER,
        "actor_id": "public-citizen",
        "action": "feedback_created",
        "message": "同一反馈号FB-2026-1206-001建立，要求公开PLOT-002现场检查情况。",
        "data": {"related_plot_numbers": ["PLOT-002"]},
        "created_at": "2026-12-06T07:50:00+08:00",
    },
    {
        "id": "EVT-SEED-002",
        "feedback_number": FEEDBACK_NUMBER,
        "entity_type": "approval_slip",
        "entity_id": SLIP_1["id"],
        "actor_id": "inspection-leader-he",
        "action": "fact_approval_issued",
        "message": "检查负责人何永强核准PLOT-002现场检查结论片段，形成事实核准联FA-2026-1201-01。",
        "data": {"evidence_ids": SLIP_1["items"][0]["evidence_id"]},
        "created_at": SLIP_1["approved_at"],
    },
    {
        "id": "EVT-SEED-003",
        "feedback_number": FEEDBACK_NUMBER,
        "entity_type": "approval_slip",
        "entity_id": SLIP_2["id"],
        "actor_id": "inspection-leader-he",
        "action": "fact_approval_issued",
        "message": "检查负责人何永强核准PLOT-002雨水排口复核新事实，形成事实核准联FA-2026-1205-02。",
        "data": {"evidence_ids": SLIP_2["items"][0]["evidence_id"]},
        "created_at": SLIP_2["approved_at"],
    },
    {
        "id": "EVT-SEED-004",
        "feedback_number": FEEDBACK_NUMBER,
        "entity_type": "public_reply",
        "entity_id": REPLY_JIA["id"],
        "actor_id": "handler-jia",
        "action": "reply_enqueued",
        "message": "甲稿依据FA-2026-1201-01提交，已进入公众投递队列，尚未被公众接收。",
        "data": {"delivery_id": DELIVERY_JIA["id"]},
        "created_at": "2026-12-06T08:40:00+08:00",
    },
    {
        "id": "EVT-SEED-005",
        "feedback_number": FEEDBACK_NUMBER,
        "entity_type": "public_reply",
        "entity_id": REPLY_YI["id"],
        "actor_id": "handler-yi",
        "action": "alternative_draft_ready",
        "message": "乙区交接新稿已编制完成，包含两份核准联中的新旧事实，尚待继续办理。",
        "data": {"approval_slip_ids": REPLY_YI["approval_slip_ids"]},
        "created_at": "2026-12-06T09:12:00+08:00",
    },
]


def build_seed() -> dict[str, list[dict[str, Any]]]:
    """Return fresh seed aggregates; callers persist them in a transaction."""
    return {
        "actor": deepcopy(ACTORS),
        "evidence_fragment": deepcopy(EVIDENCE),
        "approval_slip": deepcopy([SLIP_1, SLIP_2]),
        "feedback_case": deepcopy([CASE]),
        "public_reply": deepcopy([REPLY_JIA, REPLY_YI]),
        "delivery": deepcopy([DELIVERY_JIA]),
        "public_message": [],
        "revocation": [],
        "correction": [],
    }


def seed_events() -> list[dict[str, Any]]:
    return deepcopy(EVENTS)
