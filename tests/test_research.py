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

    def test_folder_isolation_cache_and_followup(self):
        args = dict(question="研究方法", slugs=self.keys)
        first = self.api("ask", **args)
        key = self.api("create_folder", name=" 课程研究 ")["id"]
        second = self.api("ask", folder=key, **args)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.api("ask", folder=key, **args)["id"], second["id"])
        self.api("rename_folder", id=key, name="读书会")
        self.api("move", id=first["id"], folder=key)
        self.assertEqual(self.api("list")["folders"], [{"id": key, "name": "读书会", "count": 2}])
        self.api("move", id=second["id"], folder="")
        self.assertEqual(self.api("ask", **args)["id"], second["id"])
        continued = self.api("ask", id=first["id"], question="追问", updated=first["updated"])
        self.assertEqual(continued["folder"], key)
        self.assertEqual(len(continued["body"]["turns"]), 2)
        self.api("delete", id=first["id"])
        self.assertEqual(self.api("folders")["folders"][0]["count"], 0)
        history.clear(self.cfg)
        self.assertEqual(self.api("list"), {"items": [], "folders": []})

    def test_folder_input_and_separate_libraries(self):
        key = self.api("create_folder", name="Paper")["id"]
        for name in ("paper", "  ", "a"*43, None):
            with self.assertRaises(ValueError):
                self.api("create_folder", name=name)
        with tempfile.TemporaryDirectory() as other:
            cfg = make_cfg(Path(other))
            self.assertEqual(history.folders(cfg), [])
            with self.assertRaises(ValueError):
                research.ask(cfg, State.load(cfg.state_path), dict(question="问题", folder=key))
        with self.assertRaises(ValueError):
            self.api("ask", slugs=self.keys, question="问题", folder="missing")
        self.post.assert_not_called()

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

    def test_local_search_never_calls_model_or_returns_unselected_notes(self):
        for key in self.keys:
            path = self.cfg.md_path(key, self.state.papers[key])
            path.write_text("<!-- 第 9 页 -->\n青少年认知迁移的实验设计" if key == "first" else "课堂观察",
                            encoding="utf-8")
        notes.save_user(self.cfg, "second", summary_edit="青少年认知迁移")
        result = self.api("search", question="认知迁移")
        self.assertEqual(result["scanned"], 2)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["items"][0]["slug"], "first")
        self.assertEqual(result["items"][0]["page"], 9)
        self.assertIn("认知迁移", result["items"][0]["snippet"])
        self.assertEqual(self.api("search", question="海洋塑料")["items"], [])
        self.assertFalse(self.post.called)

    def test_distant_relevant_passage_in_20_papers(self):
        slugs = [f"doc{i}" for i in range(20)]
        for key in slugs:
            add_paper(self.cfg, self.state, key, title=key)
            self.cfg.md_path(key, self.state.papers[key]).write_text(
                "<!-- 第 1 页 -->\n" + "开篇" * 3000 + "\n<!-- 第 40 页 -->\n" +
                "图像识别误差" + "介绍" * 800, encoding="utf-8")
        rec = self.api("ask", slugs=slugs, question="图像识别误差")
        turn = rec["body"]["turns"][0]
        self.assertTrue(turn["partial"])
        self.assertLessEqual(sum(p["chars"] for p in turn["coverage"]), 36000)
        self.assertEqual(len(turn["coverage"]), 20)
        self.assertTrue(all(40 in p["pages"] for p in turn["coverage"]))
        self.assertEqual(str(self.post.call_args).count("图像识别误差"), 21)

    def test_redistribute_budget(self):
        from folio.retrieval import budgets
        result = budgets({"a": "x"*100, "b": "x"*40000, "c": "x"*50000})
        self.assertEqual(result, {"a":100, "b":17950, "c":17950})

    def test_only_sent_evidence_retains_inline_reference(self):
        self.cfg.md_path("first", self.state.papers["first"]).write_text(
            "<!-- 第 3 页 -->\n" + "画面空间感知" * 8000 +
            "\n<!-- 第 4 页 -->\n未发送的另一段证据" + "甲" * 1200, encoding="utf-8")
        self.respond({"answer":"甲【1】乙【2】丙【3】丁【4】", "evidence":[
            {"slug":"second", "quote":"不要引用未选内容"},
            {"slug":"first", "quote":"画面空间感知", "page":85},
            {"slug":"first", "quote":"未发送的另一段证据"}]})
        rec = self.api("ask", slugs=["first"], question="画面空间感知")
        turn = rec["body"]["turns"][0]
        self.assertEqual(turn["answer"], "甲〔引用待核对〕乙【2】丙〔引用待核对〕丁〔引用待核对〕")
        self.assertEqual(turn["evidence"][0]["page"],3)
        self.assertEqual(turn["evidence"][0]["index"],2)
        self.assertIsNone(turn["evidence"][1]["page"])
        self.assertIn("【2】画面空间感知", self.api("export", id=rec["id"])["markdown"])

    def test_empty_pages_are_skipped(self):
        self.cfg.md_path("first", self.state.papers["first"]).write_text("<!-- 第 9 页 -->", encoding="utf-8")
        self.assertEqual(self.api("search", question="作品评价")["skipped"], 1)
        with self.assertRaises(ValueError):
            self.api("ask", slugs=["first"], question="作品评价")
        self.assertFalse(self.post.called)

    def test_direct_quote_mismatch_and_ambiguity(self):
        quote = "材料仅用于演示，未开展真人实验。"
        refs = [dict(index=1, match_kind="exact", quote="本文没有招募读者。"),
                dict(index=3, match_kind="exact", quote=quote)]
        text = "作者写道“材料仅用于演示， 未开展真人实验”【1】。"
        answer, changes = research.cited_answer(text, refs)
        self.assertEqual(answer, text.replace("【1】", "【3】"))
        self.assertEqual(changes, [dict(original=1, resolved=3)])
        refs.append(dict(index=4, match_kind="exact", quote=quote))
        self.assertIn("待核对",research.cited_answer(text, refs)[0])
        self.assertIn("待核对",research.cited_answer(text.replace("未开展", "已开展"), refs)[0])

    def test_chunk_edges_and_page_breaks(self):
        text = "甲"*846 + "结果是百分之五" + "乙"*15
        chunks, cut = research.excerpts(text, "结果", 1800)
        self.assertFalse(cut)
        self.assertEqual(chunks, [{"page": 0, "text": text}])
        pieces, cut = research.excerpts("甲"*850+"乙"*850+"丙"*850, "丙丙", 1800)
        self.assertTrue(cut)
        self.assertEqual(len(pieces), 2)
        self.assertFalse(research.evidence.contains_quote("结果为10%", "结果为10"))
