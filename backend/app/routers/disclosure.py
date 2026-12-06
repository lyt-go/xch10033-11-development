"""事实核准联与公开答复工作流的 HTTP 适配层。

路由只负责从请求/请求头提取办理主体并调用领域服务；权限、状态机和不变量
全部在 ``app.disclosure.service`` 中实现。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Query, Request

from app.disclosure.service import WorkflowError, workflow

router = APIRouter(prefix="/api/disclosure", tags=["事实核准与公开答复"])


def _actor_id(request: Request, payload: dict[str, Any] | None = None, query_actor: str | None = None) -> str | None:
    payload = payload or {}
    return (
        query_actor
        or payload.get("actor_id")
        or payload.get("actor")
        or request.headers.get("x-actor-id")
        or request.headers.get("x-actor")
    )


@router.post("/scenario/reset", summary="重置为FB-2026-1206-001标准交接场景")
def reset_scenario() -> dict[str, Any]:
    return workflow.reset_seed()


@router.get("/status", summary="工作流存储状态")
def workflow_status() -> dict[str, Any]:
    return workflow.status()


@router.get("/actors", summary="办理主体与地块授权")
def list_actors() -> dict[str, Any]:
    return workflow.list_actors()


@router.get("/evidence", summary="按角色和地块核查证据字段")
def list_evidence(
    request: Request,
    actor_id: str | None = Query(default=None, description="办理主体ID；也可用 X-Actor-Id 头"),
    actor: str | None = Query(default=None, description="actor_id 的短名/中文别名"),
    plot_number: str | None = Query(default=None, description="地块编号，如 PLOT-002"),
) -> dict[str, Any]:
    return workflow.list_evidence(
        _actor_id(request, query_actor=actor_id or actor), plot_number
    )


@router.get("/approval-slips", summary="查询事实核准联")
def list_approval_slips(
    feedback_number: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    return workflow.list_slips(feedback_number=feedback_number, status=status)


@router.post("/approval-slips", summary="检查负责人选择地块和证据片段形成核准联")
def create_approval_slip(
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.create_approval_slip(_actor_id(request, payload), payload)


@router.get("/feedback-cases", summary="查询反馈号案件列表")
def list_feedback_cases() -> dict[str, Any]:
    cases = workflow.db.list("feedback_case")
    return {"ok": True, "items": cases, "total": len(cases)}


@router.get("/feedback-cases/{feedback_number}", summary="按原反馈号查询完整办理视图")
def get_feedback_case(feedback_number: str) -> dict[str, Any]:
    return workflow.case_view(feedback_number)


@router.post("/feedback-cases/{feedback_number}/continue", summary="乙区按原反馈号提交继续办理")
def continue_feedback_case(
    feedback_number: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.continue_case(feedback_number, _actor_id(request, payload), payload)


@router.post("/feedback-cases/{feedback_number}/corrections", summary="为已送达首次答复登记同号补正")
def create_correction(
    feedback_number: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.create_correction(feedback_number, _actor_id(request, payload), payload)


@router.get("/replies", summary="查询公开答复稿件")
def list_replies(feedback_number: str | None = Query(default=None)) -> dict[str, Any]:
    return workflow.list_replies(feedback_number=feedback_number)


@router.get("/replies/{reply_id}", summary="查询单份答复及其核准快照")
def get_reply(reply_id: str) -> dict[str, Any]:
    reply = workflow._reply(reply_id)
    return {"ok": True, "entry": reply, "reply": reply}


@router.post("/replies/{reply_id}/submit", summary="经办人按核准材料提交/进入待投递")
def submit_reply(
    reply_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.submit_reply(reply_id, _actor_id(request, payload), payload)


@router.get("/deliveries", summary="查询公众投递记录")
def list_deliveries(feedback_number: str | None = Query(default=None)) -> dict[str, Any]:
    return workflow.list_deliveries(feedback_number=feedback_number)


@router.get("/deliveries/{delivery_id}", summary="查询单条公众投递")
def get_delivery(delivery_id: str) -> dict[str, Any]:
    delivery = workflow._delivery(delivery_id)
    return {"ok": True, "entry": delivery, "delivery": delivery}


@router.post("/deliveries/{delivery_id}/deliver", summary="公众入口接走待投递原稿并核销核准联")
def deliver_delivery(
    delivery_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.deliver_delivery(delivery_id, _actor_id(request, payload), payload)


@router.post("/deliveries/{delivery_id}/revoke", summary="公众入口拒收未送达旧投递并回传撤销结果")
def revoke_delivery(
    delivery_id: str,
    request: Request,
    payload: dict[str, Any] = Body(default_factory=dict),
) -> dict[str, Any]:
    return workflow.revoke_delivery(delivery_id, _actor_id(request, payload), payload)


@router.get("/public-inbox", summary="查询公众实际接收的首次答复和补正")
def public_inbox(feedback_number: str | None = Query(default=None)) -> dict[str, Any]:
    return workflow.public_inbox(feedback_number=feedback_number)


@router.get("/invariants", summary="核对唯一首次答复、权限边界和快照不变量")
def invariants() -> dict[str, Any]:
    return workflow.invariants()


# Re-exported for application exception registration.
__all__ = ["router", "WorkflowError", "workflow"]
