"""FB-2026-1206-001 事实核准联与公开答复并发交接规则测试。

运行：
    cd backend
    .venv/bin/python -m unittest tests.test_disclosure_workflow -v
"""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

# 避免导入服务单例时在仓库中生成默认 runtime 数据库。
os.environ.setdefault(
    "WORKBENCH_DB", str(Path(tempfile.gettempdir()) / "soil-dw-unittest.sqlite3")
)

from app.disclosure.seed_data import FEEDBACK_NUMBER, SLIP_1  # noqa: E402
from app.disclosure.service import WorkflowError, DisclosureWorkflow  # noqa: E402
from app.disclosure.store import DisclosureStore  # noqa: E402

FB = FEEDBACK_NUMBER
JIA_DELIVERY = "D-FB20261206-01-JIA"
JIA_REPLY = "R-FB20261206-01-JIA"
YI_REPLY = "R-FB20261206-02-YI"
SLIP_OLD = "AP-20261201-01"
SLIP_NEW = "AP-20261205-02"
NEW_FACT = "186 mg/kg"
OLD_FACT = "含镍废水处理设施运行正常"
FORBIDDEN_VALUES = ("13900001234", "EV-PLOT004-TRANSCRIPT", "EV-PLOT004-CONTACT")


class WorkflowTestBase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.db = DisclosureStore(Path(self.tmp.name) / "workflow.sqlite3")
        self.w = DisclosureWorkflow(self.db)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def assertWorkflowError(self, code: str, fn, *args, **kwargs) -> WorkflowError:
        with self.assertRaises(WorkflowError) as ctx:
            fn(*args, **kwargs)
        self.assertEqual(ctx.exception.code, code)
        return ctx.exception

    def public_first_messages(self) -> list[dict]:
        messages = self.w.public_inbox(FB)["items"]
        return [m for m in messages if m.get("kind") == "first"]

    def public_corrections(self) -> list[dict]:
        messages = self.w.public_inbox(FB)["items"]
        return [m for m in messages if m.get("kind") == "correction"]


class PermissionBoundaryTests(WorkflowTestBase):
    def test_coorganizer_only_sees_assigned_plot_fields(self) -> None:
        result = self.w.list_evidence("coorganizer-zhou")
        ids = {item["id"] for item in result["items"]}
        plots = {item["plot_number"] for item in result["items"]}

        self.assertEqual(plots, {"PLOT-002"})
        self.assertIn("EV-PLOT002-CHECK-20261010", ids)
        self.assertIn("EV-PLOT002-RECHECK-20261202", ids)
        self.assertNotIn("EV-PLOT004-TRANSCRIPT-20260920", ids)
        self.assertNotIn("EV-PLOT004-CONTACT-20260910", ids)

        error = self.assertWorkflowError(
            "PLOT_ASSIGNMENT_FORBIDDEN",
            self.w.list_evidence,
            "coorganizer-zhou",
            "PLOT-004",
        )
        self.assertEqual(error.status_code, 403)
        self.assertEqual(error.details["assigned_plot_numbers"], ["PLOT-002"])
        self.assertEqual(error.details["requested_plot_number"], "PLOT-004")

    def test_handler_sees_only_public_evidence(self) -> None:
        result = self.w.list_evidence("handler-yi")
        self.assertTrue(all(item["public_eligible"] for item in result["items"]))
        serialized = json.dumps(result["items"], ensure_ascii=False)
        self.assertNotIn("13900001234", serialized)
        self.assertNotIn("内部执法笔录", serialized)

    def test_only_leader_can_approve_and_sensitive_other_plot_is_rejected(self) -> None:
        self.assertWorkflowError(
            "APPROVER_ROLE_FORBIDDEN",
            self.w.create_approval_slip,
            "coorganizer-zhou",
            {"feedback_number": FB, "evidence_ids": ["EV-PLOT002-RECHECK-20261202"]},
        )
        self.assertWorkflowError(
            "EVIDENCE_NOT_PUBLIC_APPROVABLE",
            self.w.create_approval_slip,
            "inspection-leader-he",
            {"feedback_number": FB, "evidence_ids": ["EV-PLOT004-CONTACT-20260910"]},
        )
        self.assertWorkflowError(
            "EVIDENCE_NOT_PUBLIC_APPROVABLE",
            self.w.create_approval_slip,
            "inspection-leader-he",
            {"feedback_number": FB, "evidence_ids": ["EV-PLOT004-TRANSCRIPT-20260920"]},
        )
        self.assertWorkflowError(
            "PLOT_OUTSIDE_CASE_BOUNDARY",
            self.w.create_approval_slip,
            "inspection-leader-he",
            {"feedback_number": FB, "evidence_ids": ["EV-PLOT004-PUBLIC-DDT"]},
        )

        created = self.w.create_approval_slip(
            "inspection-leader-he",
            {"feedback_number": FB, "evidence_ids": ["EV-PLOT002-RECHECK-20261202"]},
        )
        self.assertEqual(created["approval_slip"]["approver_name"], "何永强")
        self.assertEqual(created["approval_slip"]["status"], "已核准")


class RevokeFirstRouteTests(WorkflowTestBase):
    def test_jia_draft_can_enter_queue_before_yi_handoff(self) -> None:
        # 将种子中的甲稿回退到入队前，验证“甲稿进入待投递”是真实状态流转。
        with self.db.tx() as conn:
            reply = self.db.get_in_tx(conn, "public_reply", JIA_REPLY)
            self.assertIsNotNone(reply)
            reply.update({"state": "ready", "submitted_at": None, "delivery_id": None})
            self.db.upsert(conn, "public_reply", JIA_REPLY, reply)
            conn.execute(
                "DELETE FROM dw_records WHERE kind = 'delivery' AND id = ?",
                (JIA_DELIVERY,),
            )

        result = self.w.submit_reply(JIA_REPLY, "甲")
        self.assertTrue(result["ok"])
        self.assertEqual(result["delivery"]["state"], "queued")
        self.assertEqual(
            self.db.get("public_reply", JIA_REPLY)["delivery_id"],
            result["delivery"]["id"],
        )
        self.assertEqual(self.w._actor("乙")["id"], "handler-yi")

    def test_revoke_old_queue_then_yi_new_draft_is_sole_first_reply(self) -> None:
        continue_result = self.w.continue_case(
            FB, "handler-yi", {"reason": "乙区接手原反馈继续办理"}
        )
        self.assertTrue(continue_result["ok"])
        self.assertEqual(continue_result["case"]["current_handler_id"], "handler-yi")
        self.assertEqual(continue_result["case"]["current_region"], "乙区")
        actions = {a["action"] for a in continue_result["continuation"]["next_actions"]}
        self.assertIn("revoke_undelivered_delivery", actions)
        self.assertIn("deliver_original_delivery", actions)

        # 旧稿仍在队列时，乙稿不能另开一条首次投递。
        self.assertWorkflowError(
            "FIRST_REPLY_QUEUE_CONFLICT", self.w.submit_reply, YI_REPLY, "handler-yi"
        )

        revoked = self.w.revoke_delivery(
            JIA_DELIVERY, "public-gateway", {"reason": "公众入口有效撤销未送达旧投递"}
        )
        self.assertTrue(revoked["ok"])
        self.assertTrue(revoked["revocation"]["eligibility"]["eligible"])
        self.assertEqual(self.db.get("delivery", JIA_DELIVERY)["state"], "revoked")
        self.assertEqual(self.db.get("public_reply", JIA_REPLY)["state"], "revoked")
        # 未发送的核准联不能被核销，仍可供乙稿引用。
        self.assertIsNone(self.db.get("approval_slip", SLIP_OLD)["consumed_by_reply_id"])
        self.assertEqual(self.db.get("approval_slip", SLIP_OLD)["status"], "已核准")

        # 重复撤销返回既有结果，不产生第二条撤销。
        again = self.w.revoke_delivery(JIA_DELIVERY, "public-gateway")
        self.assertTrue(again["already_revoked"])
        self.assertEqual(len(self.w.db.list("revocation")), 1)

        submitted = self.w.submit_reply(YI_REPLY, "handler-yi")
        yi_delivery_id = submitted["delivery"]["id"]
        self.assertEqual(submitted["delivery"]["state"], "queued")

        delivered = self.w.deliver_delivery(yi_delivery_id, "public-gateway")
        message = delivered["public_message"]

        first_messages = self.public_first_messages()
        self.assertEqual(len(first_messages), 1)
        self.assertEqual(first_messages[0]["reply_id"], YI_REPLY)
        self.assertEqual(len(self.public_corrections()), 0)
        self.assertIn(OLD_FACT, message["body"])
        self.assertIn(NEW_FACT, message["body"])
        self.assertEqual(message["approver_names"], ["何永强"])

        serialized = json.dumps(message, ensure_ascii=False)
        for forbidden in FORBIDDEN_VALUES:
            self.assertNotIn(forbidden, serialized)

        self.assertEqual(self.db.get("approval_slip", SLIP_OLD)["status"], "已核销")
        self.assertEqual(self.db.get("approval_slip", SLIP_OLD)["consumed_by_reply_id"], YI_REPLY)
        self.assertEqual(self.db.get("approval_slip", SLIP_NEW)["consumed_by_reply_id"], YI_REPLY)

        # 乙稿已经被接收后，不能再撤销。
        yi_delivery = self.db.get("delivery", yi_delivery_id)
        error = self.assertWorkflowError(
            "DELIVERY_ALREADY_RECEIVED",
            self.w.revoke_delivery,
            yi_delivery_id,
            "public-gateway",
        )
        self.assertEqual(error.status_code, 409)
        self.assertEqual(error.details["next_action"], "create_correction")

        invariants = self.w.invariants()
        self.assertTrue(invariants["ok"], invariants)


class DeliverFirstCorrectionRouteTests(WorkflowTestBase):
    def test_original_delivered_then_new_fact_is_same_number_correction(self) -> None:
        self.w.continue_case(FB, "handler-yi", {"reason": "乙区接手"})

        delivered_a = self.w.deliver_delivery(JIA_DELIVERY, "public-gateway")
        message_a = delivered_a["public_message"]
        self.assertEqual(message_a["kind"], "first")
        self.assertEqual(message_a["reply_id"], JIA_REPLY)
        self.assertIn(OLD_FACT, message_a["body"])
        self.assertNotIn(NEW_FACT, message_a["body"])

        error = self.assertWorkflowError(
            "DELIVERY_ALREADY_RECEIVED",
            self.w.revoke_delivery,
            JIA_DELIVERY,
            "public-gateway",
        )
        self.assertEqual(error.status_code, 409)
        self.assertIn("corrections", error.details["correction_path"])

        # 尚无已送达首次答复时不能登记补正；本分支 A 已送达，故直接创建。
        correction = self.w.create_correction(
            FB, "handler-yi", {"approval_slip_ids": [SLIP_NEW]}
        )
        correction_id = correction["reply"]["id"]
        self.assertEqual(correction["reply"]["kind"], "correction")
        self.assertEqual(correction["reply"]["parent_reply_id"], JIA_REPLY)
        self.assertIn(NEW_FACT, correction["reply"]["body"])
        self.assertIn(JIA_REPLY, correction["reply"]["body"])

        submitted = self.w.submit_reply(correction_id, "handler-yi")
        correction_delivery_id = submitted["delivery"]["id"]
        correction_sent = self.w.deliver_delivery(
            correction_delivery_id, "public-gateway"
        )
        message_c = correction_sent["public_message"]

        first_messages = self.public_first_messages()
        corrections = self.public_corrections()
        self.assertEqual(len(first_messages), 1)
        self.assertEqual(first_messages[0]["id"], message_a["id"])
        self.assertEqual(len(corrections), 1)
        self.assertEqual(corrections[0]["id"], message_c["id"])
        self.assertEqual(corrections[0]["reply_id"], correction_id)
        self.assertIn(NEW_FACT, message_c["body"])

        # 调案只改当前归属，旧答复的作者、正文、核准摘录和核准人保持发出时快照。
        old_reply = self.db.get("public_reply", JIA_REPLY)
        self.assertEqual(old_reply["author_actor_id"], "handler-jia")
        self.assertEqual(old_reply["region_at_creation"], "甲区")
        self.assertIn(OLD_FACT, old_reply["body"])
        snapshot = old_reply["approval_snapshots"][0]
        self.assertEqual(snapshot["approver_id"], SLIP_1["approver_id"])
        self.assertEqual(snapshot["approver_name"], "何永强")
        self.assertEqual(snapshot["approved_at"], SLIP_1["approved_at"])
        self.assertEqual(snapshot["items"][0]["excerpt"], SLIP_1["items"][0]["excerpt"])

        view = self.w.case_view(FB)
        self.assertEqual(view["case"]["current_handler_id"], "handler-yi")
        self.assertEqual(view["case"]["current_region"], "乙区")
        self.assertEqual(view["continuation"]["public_first_reply_count"], 1)
        self.assertEqual(view["continuation"]["public_correction_count"], 1)

        self.assertEqual(self.db.get("approval_slip", SLIP_OLD)["consumed_by_reply_id"], JIA_REPLY)
        self.assertEqual(
            self.db.get("approval_slip", SLIP_NEW)["consumed_by_reply_id"], correction_id
        )

        serialized_correction = json.dumps(message_c, ensure_ascii=False)
        for forbidden in FORBIDDEN_VALUES:
            self.assertNotIn(forbidden, serialized_correction)

        invariants = self.w.invariants()
        self.assertTrue(invariants["ok"], invariants)

    def test_correction_requires_delivered_first_reply(self) -> None:
        error = self.assertWorkflowError(
            "CORRECTION_REQUIRES_DELIVERED_FIRST",
            self.w.create_correction,
            FB,
            "handler-jia",
            {"approval_slip_ids": [SLIP_NEW]},
        )
        self.assertEqual(error.status_code, 409)
        self.assertEqual(error.details["next_action"], "revoke_or_submit_first")


if __name__ == "__main__":
    unittest.main(verbosity=2)
