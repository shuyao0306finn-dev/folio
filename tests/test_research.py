"""研究工作台回归测试。独立文献库和本地模拟响应。"""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock
from folio import history, research, notes, llm, server
from folio.state import State
from test_folio_v03 import make_cfg, add_paper


class ResearchTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg = make_cfg(Path(temp.name))
        self.cfg.path_value("obsidian.vault").mkdir()
        self.state = State.load(self.cfg.state_path)
        for slug in ("first", "second"):
            add_paper(self.cfg, self.state, slug, title=slug, with_summary=True)
        self.keys = ["first", "second"]
        post = patch("folio.llm.requests.post")
        self.post = post.start()
        self.addCleanup(post.stop)
        self.respond({"answer": "测试回答", "evidence": [
            {"slug": "first", "quote": "表现证据让能力目标从口号变成可观察的学习结果。", "page": 45},
            {"slug": "first", "quote": "不存在的原文材料和引文", "page": 7},
            {"slug": "unknown", "quote": "不应收录的引用"}]})

    def respond(self, data):
        self.post.return_value = Mock(status_code=200)
        self.post.return_value.json.return_value = {
            "choices": [{"message": {"content": json.dumps(data)}}],
            "usage": {"prompt_tokens": 50, "completion_tokens": 10, "total_tokens": 60},
        }

    def api(self, op, **data):
        return research.dispatch(self.cfg, self.state, op, data)

    def test_qa_restart_and_followup(self):
        result = self.api("ask", question="论文结论", slugs=self.keys)
        self.state = State.load(self.cfg.state_path)
        saved = self.api("read", id=result["id"])
        self.assertFalse(saved["changed"])
        turn = saved["body"]["turns"][0]
        self.assertEqual(len(turn["evidence"]), 2)
        self.assertEqual(turn["evidence"][0]["match_kind"], "exact")
        self.assertNotEqual(turn["evidence"][0]["page"], 45)
        self.assertIsNone(turn["evidence"][1]["page"])
        self.assertTrue(self.api("ask", question="论文结论", slugs=self.keys)["cached"])
        follow = dict(question="具体证据", id=saved["id"], updated=saved["updated"])
        self.assertEqual(len(self.api("ask", **follow)["body"]["turns"]), 2)
        self.assertTrue(self.api("ask", **follow)["cached"])
        self.assertIn("论文结论", str(self.post.call_args))
        self.assertEqual(self.post.call_count, 2)
        with self.assertRaises(ValueError):
            self.api("ask", **dict(follow, question="过期的追问"))

    def test_changed_material(self):
        rec = self.api("ask", question="证据", slugs=self.keys)
        self.cfg.md_path("first", self.state.papers["first"]).write_text("新正文", encoding="utf-8")
        self.assertTrue(self.api("read", id=rec["id"])["changed"])
        with self.assertRaises(ValueError):
            self.api("ask", question="续问", id=rec["id"], updated=rec["updated"])
        self.assertNotEqual(self.api("ask", question="证据", slugs=self.keys)["id"], rec["id"])

    def test_comparison_cache_and_revision(self):
        self.respond({"common": [], "gaps": [], "conflicts": [], "note": "共同特点"})
        res = self.api("compare", slugs=self.keys)
        self.assertTrue(self.api("compare", slugs=self.keys[::-1])["cached"])
        self.assertEqual(self.post.call_count, 1)
        self.assertIn("共同特点", self.api("export", id=res["record_id"])["markdown"])
        notes.save_user(self.cfg, "first", notes="不发送个人笔记", summary_edit="人工修订摘要")
        self.assertTrue(self.api("read", id=res["record_id"])["changed"])
        self.api("compare", slugs=self.keys)
        self.assertIn("人工修订摘要", str(self.post.call_args))
        self.assertNotIn("不发送个人笔记", str(self.post.call_args))
        self.api("compare", slugs=self.keys, force=True)
        self.assertEqual(len(self.api("list", kind="compare")["items"]), 3)
        self.cfg.data["deepseek"]["model"] = "another"
        self.assertFalse(self.api("compare", slugs=self.keys)["cached"])

    def test_version_history(self):
        summaries = self.api("list", kind="summary")["items"]
        self.assertEqual(len(summaries), 2)
        self.assertIn("text", self.api("read", id=summaries[0]["id"])["body"])
        history.snapshot(self.cfg, "first", self.state.papers["first"], "summary", "新版", "模型二")
        self.assertEqual(len(self.api("list", kind="summary")["items"]), 3)

    def test_history_and_vault(self):
        rec = self.api("ask", slugs=["first"], question="测试问题")
        key = rec["id"]
        self.api("rename", id=key, title="研究题目")
        self.assertEqual(self.api("list", q="研究题目")["items"][0]["id"], key)
        path = Path(self.api("vault", id=key)["path"])
        self.assertEqual(self.api("vault", id=key)["path"], str(path))
        path.write_text("手写内容", encoding="utf-8")
        self.assertNotEqual(self.api("vault", id=key)["path"], str(path))
        self.assertEqual(path.read_text(encoding="utf-8"), "手写内容")
        self.api("delete", id=key)
        with self.assertRaises(ValueError):
            self.api("read", id=key)
        server.clear_local_data(self.cfg)
        self.assertTrue(path.exists())
        self.assertEqual(self.api("list")["items"], [])
        self.assertEqual(self.api("usage")["summary"]["attempts"], 0)

    def test_usage_not_secrets(self):
        self.api("rate", input=2, output=5)
        self.api("ask", slugs=self.keys, question="这段话不可写入用量明细")
        result = self.api("usage")
        self.assertNotIn("这段话不可写入用量明细", str(result))
        self.assertAlmostEqual(result["summary"]["cost"], .00015)
        history.record_call(self.cfg, "问答", "fake-model", "失败", None, "")
        self.assertEqual(self.api("usage")["summary"]["measured"], 1)
        self.assertEqual(self.api("usage")["summary"]["attempts"], 2)
        self.assertIsNone(self.api("usage")["items"][0]["total"])

    def test_no_model_for_invalid_input(self):
        with self.assertRaises(ValueError):
            self.api("ask", slugs=["missing"], question="问题")
        with self.assertRaises(ValueError):
            self.api("compare", slugs=["first", "first"])
        self.assertFalse(self.post.called)

    def test_error_no_phantom_answer(self):
        self.respond({})
        with self.assertRaises(ValueError):
            self.api("ask", slugs=self.keys, question="未回答")
        self.assertEqual(self.api("list", kind="qa")["items"], [])
        self.post.return_value.status_code = 403
        self.post.return_value.text = "拒绝"
        with self.assertRaises(llm.LLMError):
            self.api("ask", slugs=self.keys, question="服务拒绝")
        self.assertEqual(self.api("usage")["items"][0]["status"], "HTTP 403")

    def test_long_doc(self):
        pieces, partial = research.excerpts("初始材料" * 3000 + "计算方法", "计算方法", 2500)
        self.assertTrue(partial)
        self.assertIn("计算方法", pieces[-1]["text"])
        self.assertLessEqual(sum(len(x["text"]) for x in pieces), 2500)


    def test_rate_invalid(self):
        for bad in [None, -1, "20", float("nan")]:
            with self.assertRaises(ValueError):
                self.api("rate", input=bad, output=0)

    def test_question_order_is_meaningful(self):
        self.api("ask", slugs=self.keys, question="第一篇的结论")
        self.api("ask", slugs=self.keys[::-1], question="第一篇的结论")
        self.assertEqual(self.post.call_count, 2)

    def test_paper_scope_rejects_empty(self):
        self.cfg.md_path("first", self.state.papers["first"]).write_text("", encoding="utf-8")
        with self.assertRaises(ValueError):
            self.api("ask", slugs=self.keys, question="结论")
        self.assertFalse(self.post.called)

    def test_old_model_secret_not_reused(self):
        from folio import settings
        self.cfg.path.write_text("", encoding="utf-8")
        with patch.object(llm, "api_key", return_value="example-only"):
            with self.assertRaises(ValueError):
                settings.apply(self.cfg, {"base_url": "https://example.invalid/v1"})
            self.assertEqual(self.cfg.path.read_text(), "")
