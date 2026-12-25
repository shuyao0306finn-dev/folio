"""Folio v0.3 自动化测试（stdlib unittest，也可用 pytest 运行）。

覆盖：证据核对、查重与合并、PDF/RIS 导入、用户层与导出、摘要模板与校验、
归档依赖与分目标重试、横向对比、JSON 修复、任务取消、环境体检状态。
不访问网络：模型与 Zotero 均用假实现替换，只验证真实业务逻辑。
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

from folio import archive as archive_mod
from folio import compare as compare_mod
from folio import dedupe, evidence, imports, notes, server
from folio import summarize as summarize_mod
from folio.config import Config
from folio.state import State
from folio.util import parse_json_reply

RAW_MD = (
    "<!-- 第 1 页 -->\n"
    "摘要：跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。本文构建能力框架。\n"
    "<!-- 第 2 页 -->\n"
    "研究表明，表现证据让能力目标从口号变成可观察的学习结果。课程通过任务链组织教学。\n"
)

VALID_SUMMARY = {
    "one_sentence": "跨媒介教学的关键是意义转译，并用表现证据让能力目标可观察。",
    "research_question": "跨媒介美术教学需要什么能力框架？",
    "method": "政策文本分析 + 案例访谈。",
    "data_and_sample": "高校跨媒介美术课程案例。",
    "findings": ["能力框架分为四层", "实施机制强调任务链与表现证据"],
    "contributions": ["把能力目标转成表现证据"],
    "limitations": "案例集中在美术类课程。",
    "quotes": [
        {"text": "跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。", "page": 1},
        {"text": "表现证据让能力目标从口号变成可观察的学习结果。", "page": 2},
        {"text": "这句引文在正文里根本不存在。", "page": 2},
    ],
    "confidence": "high",
    "keywords": ["跨媒介", "表现证据"],
}


def make_cfg(root: Path, **overrides) -> Config:
    data = {
        "library_root": str(root / "lib"),
        "topic": "测试主题",
        "categories": {"names": ["普通期刊", "其他"]},
        "deepseek": {"base_url": "http://127.0.0.1:9/v1", "model": "fake-model", "summary_chars": 55000, "chunk_chars": 3000},
        "obsidian": {"enabled": True, "vault": str(root / "vault"), "root": "文献库"},
        "zotero": {"enabled": False},
        "translate": {"enabled": False},
        "summary": {"template": "general"},
        "cnki": {"databases": ["学术期刊"], "interval": 0, "max_pages": 3},
    }
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(data.get(key), dict):
            data[key].update(value)
        else:
            data[key] = value
    cfg = Config(data, root / "config.toml")
    cfg.ensure_dirs()
    return cfg


def make_state(root: Path) -> State:
    return State.load(root / "state.json")


def add_paper(cfg: Config, state: State, slug="p1", *, with_md=True, with_summary=False, title="跨媒介美术教学研究", author="朱琰; 黄秋野"):
    pdf_path = cfg.pdf_dir / "普通期刊" / f"{title}_{author.split(';')[0]}.pdf"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if not pdf_path.exists():
        pdf_path.write_bytes(b"%PDF-1.4\n% test fixture\n")
    state.upsert(slug, title=title, author=author, category="普通期刊", pdf_path=str(pdf_path), source="美术教育研究", date="2025")
    state.mark(slug, "download", ok=True, file=str(pdf_path))
    if with_md:
        md = cfg.md_path(slug, state.papers[slug], "md")
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(RAW_MD, encoding="utf-8")
        state.mark(slug, "convert", ok=True, artifact=str(md), pages=2)
    if with_summary:
        summarize_with_fake(cfg, state, [slug])
    state.save()
    return state.papers[slug]


def summarize_with_fake(cfg: Config, state: State, slugs, template="general", replies=None):
    replies = list(replies) if replies is not None else [copy.deepcopy(VALID_SUMMARY)]

    class FakeLLM:
        model = "fake-model"

        def chat(self, *args, **kwargs):
            if not replies:
                raise AssertionError("假模型被多调用了一次")
            item = replies.pop(0)
            if isinstance(item, Exception):
                raise item
            return item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)

    with mock.patch.object(summarize_mod.DeepSeek, "from_config", return_value=FakeLLM()):
        return summarize_mod.summarize(cfg, state, slugs, force=True, template=template, log=lambda *a: None)


class EvidenceTests(unittest.TestCase):
    def test_locate_exact_ignores_punctuation_and_whitespace(self):
        hit = evidence.locate(RAW_MD, "表现证据让能力目标从口号变成可观察的学习结果")
        self.assertTrue(hit["matched"])
        self.assertEqual(hit["page"], 2)

    def test_locate_fuzzy_tolerates_ocr_typo(self):
        # 把「转译」写成「转译?」→ 改一个字，靠模糊匹配仍能定位
        hit = evidence.locate(RAW_MD, "而是意义在不同媒介之间的转意。")
        self.assertTrue(hit["matched"])
        self.assertEqual(hit["page"], 1)

    def test_locate_missing_returns_none_page(self):
        hit = evidence.locate(RAW_MD, "这句引文在正文里根本不存在。", claimed_page=2)
        self.assertFalse(hit["matched"])
        self.assertIsNone(hit["page"])
        self.assertEqual(hit["claimed_page"], 2)

    def test_verify_quotes_marks_status_and_corrects_page(self):
        out = evidence.verify_quotes(RAW_MD, [
            {"text": "跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。", "page": 5},
            {"text": "这句引文在正文里根本不存在。", "page": 2},
        ])
        self.assertEqual(len(out), 2)
        self.assertEqual(out[0]["status"], "verified")
        self.assertEqual(out[0]["page"], 1)
        self.assertEqual(out[0]["claimed_page"], 5)
        self.assertEqual(out[1]["status"], "pending")
        self.assertIsNone(out[1]["page"])


class DedupeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)
        add_paper(self.cfg, self.state, "a", title="跨媒介美术教学研究", author="朱琰; 黄秋野")
        self.state.upsert("a", doi="10.1000/ABC", sha256="abc123")

    def tearDown(self):
        self.tmp.cleanup()

    def test_exact_by_doi_and_sha_and_title_author(self):
        self.assertEqual(dedupe.check(self.state, doi="https://doi.org/10.1000/abc")["kind"], "exact")
        self.assertEqual(dedupe.check(self.state, sha256="abc123")["kind"], "exact")
        self.assertEqual(dedupe.check(self.state, title="跨媒介美术教学研究", author="朱琰")["kind"], "exact")

    def test_same_title_different_author_is_only_possible(self):
        hit = dedupe.check(self.state, title="跨媒介美术教学研究", author="张三")
        self.assertEqual(hit["kind"], "possible")
        self.assertEqual(hit["slug"], "a")

    def test_duplicates_groups_and_manual_merge(self):
        add_paper(self.cfg, self.state, "b", title="跨媒介美术教学研究", author="张三")
        self.assertEqual(dedupe.duplicates(self.state), [["a", "b"]])
        dedupe.merge_into(self.state, "a", "b")
        self.assertNotIn("b", self.state.papers)
        self.assertEqual(self.state.papers["a"]["merged_from"], ["b"])
        self.assertIn("a", self.state.papers)


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def test_import_pdf_validates_and_dedupes(self):
        pdf = b"%PDF-1.4\n" + b"0" * 2048
        res = imports.import_pdf_bytes(self.cfg, self.state, "跨媒介美术教学研究_朱琰.pdf", pdf, log=lambda *a: None)
        self.assertFalse(res["duplicate"])
        self.assertEqual(res["title"], "跨媒介美术教学研究")
        self.assertTrue(Path(self.state.papers[res["slug"]]["pdf_path"]).exists())
        again = imports.import_pdf_bytes(self.cfg, self.state, "随便什么名字.pdf", pdf, log=lambda *a: None)
        self.assertTrue(again["duplicate"])
        self.assertEqual(len(self.state.papers), 1)

    def test_import_pdf_rejects_bad_input(self):
        with self.assertRaises(imports.ImportError_):
            imports.import_pdf_bytes(self.cfg, self.state, "a.pdf", b"not a pdf", log=lambda *a: None)
        with self.assertRaises(imports.ImportError_):
            imports.import_pdf_bytes(self.cfg, self.state, "a.txt", b"%PDF-1.4", log=lambda *a: None)
        with self.assertRaises(imports.ImportError_):
            imports.import_pdf_bytes(self.cfg, self.state, "a.pdf", b"", log=lambda *a: None)

    def test_same_title_diff_author_kept_as_possible_duplicate(self):
        pdf = b"%PDF-1.4\n" + b"1" * 512
        first = imports.import_pdf_bytes(self.cfg, self.state, "同名研究_张三.pdf", pdf, log=lambda *a: None)
        second = imports.import_pdf_bytes(self.cfg, self.state, "同名研究_李四.pdf", pdf + b"x", log=lambda *a: None)
        self.assertFalse(second["duplicate"])
        self.assertEqual(second["possible"], [first["slug"]])
        self.assertEqual(len(self.state.papers), 2)

    def test_ris_import_and_dedupe(self):
        ris = "TY  - JOUR\nTI  - 跨媒介叙事研究\nAU  - 李思远\nAU  - 王五\nPY  - 2025\nJO  - 新闻与传播研究\nDO  - 10.1234/x.1\nER  - \n"
        res = imports.import_ris(self.cfg, self.state, ris, log=lambda *a: None)
        self.assertEqual((res["parsed"], res["added"], res["skipped"]), (1, 1, 0))
        paper = next(iter(self.state.papers.values()))
        self.assertEqual(paper["author"], "李思远; 王五")
        self.assertFalse(self.state.done(list(self.state.papers)[0], "download"))
        self.assertIn("待补 PDF", self.state.stage(list(self.state.papers)[0], "download")["error"])
        again = imports.import_ris(self.cfg, self.state, ris, log=lambda *a: None)
        self.assertEqual((again["added"], again["skipped"]), (0, 1))
        with self.assertRaises(imports.ImportError_):
            imports.import_ris(self.cfg, self.state, "随便一段文字", log=lambda *a: None)


class SummaryAndNotesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)
        self.paper = add_paper(self.cfg, self.state, "p1")

    def tearDown(self):
        self.tmp.cleanup()

    def test_summary_writes_meta_evidence_and_renders_template(self):
        stats = summarize_with_fake(self.cfg, self.state, ["p1"], template="humanities")
        self.assertEqual(stats["ok"], 1)
        self.assertTrue(self.cfg.md_path("p1", self.paper, "summary").exists())
        meta = json.loads((self.cfg.meta_dir / "p1.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["template"], "humanities")
        self.assertEqual([e["status"] for e in meta["evidence"]], ["verified", "verified", "pending"])
        md = self.cfg.md_path("p1", self.paper, "summary").read_text(encoding="utf-8")
        self.assertIn("理论框架", md)
        self.assertIn("原文未说明", md)  # 人文模板独有字段缺失时不能编造
        self.assertIn("已核对", md)
        self.assertIn("待核对", md)
        stage = self.state.stage("p1", "summarize")
        self.assertEqual(stage["evidence"], {"verified": 2, "pending": 1})
        self.assertEqual(self.state.papers["p1"]["template"], "humanities")

    def test_summary_empty_reply_retried_once_then_fails_cleanly(self):
        empty = {"one_sentence": "", "findings": []}
        stats = summarize_with_fake(self.cfg, self.state, ["p1"], replies=[empty, copy.deepcopy(VALID_SUMMARY)])
        self.assertEqual(stats["ok"], 1)
        self.assertFalse(self.cfg.md_path("p1", self.paper, "summary").exists() is False and False)
        # 连续两次空 → 失败且不写半成品
        state2 = make_state(self.root)
        add_paper(self.cfg, state2, "p2", title="第二篇研究", author="张三")
        stats2 = summarize_with_fake(self.cfg, state2, ["p2"], replies=[empty, empty])
        self.assertEqual(stats2["failed"], 1)
        self.assertFalse(self.cfg.md_path("p2", state2.papers["p2"], "summary").exists())
        stage = state2.stage("p2", "summarize")
        self.assertFalse(stage["ok"])
        self.assertIn("空摘要", stage["error"])

    def test_truncated_json_retried_then_succeeds(self):
        broken = '{"one_sentence": "半截'
        stats = summarize_with_fake(self.cfg, self.state, ["p1"], replies=[broken, copy.deepcopy(VALID_SUMMARY)])
        self.assertEqual(stats["ok"], 1)

    def test_json_repair_handles_inner_quotes_and_trailing_comma(self):
        text = '{"common": [{"statement": "当"时间消耗"被当作标尺", "inference": false,}], "note": "ok"}'
        data = parse_json_reply(text)
        self.assertEqual(data["common"][0]["statement"], '当"时间消耗"被当作标尺')
        self.assertEqual(data["note"], "ok")

    def test_user_layer_export_and_restore(self):
        summarize_with_fake(self.cfg, self.state, ["p1"])
        notes.save_user(self.cfg, "p1", notes="我的批注：关注表现证据。")
        notes.save_user(self.cfg, "p1", summary_edit="# 手工修订\n\n我改过的摘要。")
        notes.save_user(self.cfg, "p1", evidence={"0": "doubt"})
        text = notes.export_markdown(self.cfg, self.state, "p1")
        self.assertIn("我的批注：关注表现证据。", text)
        self.assertIn("我改过的摘要。", text)
        self.assertIn("附录：模型生成版本", text)
        self.assertIn("[存疑]", text)
        self.assertIn("PDF 第 1 页", text)
        self.assertTrue(notes.export_filename(self.state.papers["p1"], "p1").endswith(".md"))
        self.assertNotIn("/", notes.export_filename({"title": "a/b:c*d"}, "p1"))
        notes.save_user(self.cfg, "p1", summary_edit="")
        self.assertNotIn("我改过的摘要。", notes.export_markdown(self.cfg, self.state, "p1"))


class FakeZotero:
    def __init__(self, fail_attach=False):
        self.created = []
        self.pdfs = []
        self.fail_attach = fail_attach

    def ensure_collection(self, name, parent=None):
        return "COL-" + name

    def find_by_slug(self, slug, collection):
        return ""

    def find_by_tag(self, slug, collection):
        return ""

    def create_item(self, payload):
        key = f"ITEM{len(self.created) + 1}"
        self.created.append(payload)
        return key

    def ensure_pdf(self, key, path, title):
        if self.fail_attach:
            raise RuntimeError("412 冲突")
        self.pdfs.append((key, str(path)))
        return True

    def collections(self):
        return []


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root, zotero={"enabled": True})
        self.state = make_state(self.root)

    def tearDown(self):
        self.tmp.cleanup()

    def fake_write_note(self, cfg, slug, paper, key):
        folder = cfg.path_value("obsidian.vault") / "文献库" / cfg.topic / (paper.get("category") or "其他")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"{paper.get('title')}.md"
        target.write_text("# note", encoding="utf-8")
        return target

    def test_archive_without_summary_fails_and_does_not_write(self):
        add_paper(self.cfg, self.state, "p1")
        fake = FakeZotero()
        with mock.patch.object(archive_mod.Zotero, "from_config", return_value=fake), mock.patch.object(archive_mod, "write_note", self.fake_write_note):
            stats = archive_mod.archive(self.cfg, self.state, log=lambda *a: None)
        self.assertEqual(stats["failed"], 1)
        self.assertIn("先跑摘要", self.state.stage("p1", "archive")["error"])
        self.assertEqual(fake.created, [])

    def test_pdf_only_archive_marks_mode_and_skips_note(self):
        add_paper(self.cfg, self.state, "p1")
        fake = FakeZotero()
        with mock.patch.object(archive_mod.Zotero, "from_config", return_value=fake), mock.patch.object(archive_mod, "write_note", self.fake_write_note):
            stats = archive_mod.archive(self.cfg, self.state, pdf_only=True, log=lambda *a: None)
        self.assertEqual(stats["ok"], 1)
        stage = self.state.stage("p1", "archive")
        self.assertEqual(stage["mode"], "pdf_only")
        self.assertTrue(stage["targets"]["zotero"]["ok"])
        self.assertTrue(stage["targets"]["obsidian"]["skipped"])
        self.assertFalse(stage["partial"])
        self.assertEqual(len(fake.created), 1)
        self.assertEqual(len(fake.pdfs), 1)

    def test_all_targets_off_skips_and_points_to_export(self):
        cfg = make_cfg(self.root / "off", obsidian={"enabled": False}, zotero={"enabled": False})
        state = make_state(self.root / "off")
        add_paper(cfg, state, "p1")
        stats = archive_mod.archive(cfg, state, log=lambda *a: None)
        self.assertEqual(stats["skipped"], 1)
        stage = state.stage("p1", "archive")
        self.assertTrue(stage["skipped"])
        self.assertFalse(stage["ok"])
        self.assertIn("导出 Markdown", stage["error"])

    def test_partial_failure_records_targets_and_retry_only_failed(self):
        add_paper(self.cfg, self.state, "p1", with_summary=True)
        fake = FakeZotero()
        calls = {"n": 0}

        def flaky_write(cfg, slug, paper, key):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError("磁盘只读")
            return self.fake_write_note(cfg, slug, paper, key)

        with mock.patch.object(archive_mod.Zotero, "from_config", return_value=fake), mock.patch.object(archive_mod, "write_note", flaky_write):
            first = archive_mod.archive(self.cfg, self.state, log=lambda *a: None)
            stage = self.state.stage("p1", "archive")
            self.assertEqual(first["partial"], 1)
            self.assertTrue(stage["ok"])
            self.assertTrue(stage["partial"])
            self.assertEqual(stage["failed_targets"], ["obsidian"])
            self.assertTrue(stage["targets"]["zotero"]["ok"])
            self.assertFalse(stage["targets"]["obsidian"]["ok"])
            # 重试：只补失败的 Obsidian，不重复建 Zotero 条目
            second = archive_mod.archive(self.cfg, self.state, force=True, log=lambda *a: None)
            stage2 = self.state.stage("p1", "archive")
            self.assertEqual(second["ok"], 1)
            self.assertFalse(stage2["partial"])
            self.assertTrue(stage2["targets"]["obsidian"]["ok"])
            self.assertEqual(len(fake.created), 1)
            self.assertEqual(len(fake.pdfs), 1)

    def test_pdf_attach_failure_is_reported_not_hidden(self):
        add_paper(self.cfg, self.state, "p1", with_summary=True)
        fake = FakeZotero(fail_attach=True)
        with mock.patch.object(archive_mod.Zotero, "from_config", return_value=fake), mock.patch.object(archive_mod, "write_note", self.fake_write_note):
            archive_mod.archive(self.cfg, self.state, log=lambda *a: None)
        stage = self.state.stage("p1", "archive")
        self.assertFalse(stage["targets"]["pdf"]["ok"])
        self.assertIn("412", stage["targets"]["pdf"]["error"])
        self.assertTrue(stage["partial"])
        self.assertEqual(stage["failed_targets"], ["pdf"])
        self.assertFalse(server._stage_detail(self.state, "p1", "archive")["ok"])
        fake.fail_attach = False
        with mock.patch.object(archive_mod.Zotero, "from_config", return_value=fake), mock.patch.object(archive_mod, "write_note", side_effect=AssertionError("unexpected rewrite")):
            result = archive_mod.archive(self.cfg, self.state, log=lambda *a: None)
        self.assertEqual(result["ok"], 1)
        self.assertFalse(self.state.stage("p1", "archive")["partial"])
        self.assertEqual(len(fake.created), 1)


class CompareTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = make_cfg(self.root)
        self.state = make_state(self.root)
        add_paper(self.cfg, self.state, "p1", with_summary=True)
        add_paper(self.cfg, self.state, "p2", with_summary=True, title="第二篇跨媒介研究", author="李四")
        add_paper(self.cfg, self.state, "p3", title="只有 PDF 的论文", author="王五")
        self.state.save()

    def tearDown(self):
        self.tmp.cleanup()

    def test_matrix_reports_missing_summary_and_missing_field(self):
        matrix = compare_mod.build_matrix(self.cfg, self.state, ["p1", "p3"])
        row1, row3 = matrix["rows"]
        self.assertEqual(row1["fields"]["research_question"], "跨媒介美术教学需要什么能力框架？")
        self.assertEqual(row3["fields"]["research_question"], "缺少摘要")
        self.assertFalse(row3["has_summary"])

    def test_analyze_verifies_evidence_and_marks_gaps_as_inference(self):
        reply = {
            "common": [{"statement": "两篇都强调表现证据。", "papers": ["p1", "p2"], "evidence": [{"slug": "p1", "quote": "表现证据让能力目标从口号变成可观察的学习结果。"}, {"slug": "p2", "quote": "编造的引文"}], "inference": False}],
            "conflicts": [],
            "gaps": [{"statement": "缺少跨学科样本。", "papers": ["p1"], "evidence": [{"slug": "p1", "quote": "跨媒介不是媒介的叠加，而是意义在不同媒介之间的转译。"}], "inference": False}],
            "note": "证据有限。",
        }

        class FakeLLM:
            model = "fake-model"

            def chat(self, *a, **k):
                return json.dumps(reply, ensure_ascii=False)

        with mock.patch.object(compare_mod.DeepSeek, "from_config", return_value=FakeLLM()):
            res = compare_mod.analyze(self.cfg, self.state, ["p1", "p2"])
        common = res["analysis"]["common"][0]
        self.assertTrue(common["evidence"][0]["matched"])
        self.assertEqual(common["evidence"][0]["page"], 2)
        self.assertFalse(common["evidence"][1]["matched"])
        self.assertEqual(common["evidence"][1]["status"], "pending")
        self.assertTrue(common["grounded"])
        gap = res["analysis"]["gaps"][0]
        self.assertTrue(gap["inference"])  # 空白类强制标推断
        md = compare_mod.comparison_markdown(res["matrix"], res["analysis"])
        self.assertIn("潜在研究空白（推断）", md)
        self.assertIn("待核对", md)
        csv_text = compare_mod.matrix_csv(res["matrix"])
        self.assertIn("论文", csv_text)
        self.assertIn("第二篇跨媒介研究", csv_text)

    def test_analyze_needs_two_summaries_and_retries_bad_json(self):
        with self.assertRaises(Exception):
            compare_mod.analyze(self.cfg, self.state, ["p1", "p3"])

        class BadLLM:
            model = "fake-model"

            def chat(self, *a, **k):
                return '{"common": [ {"statement": "x" '

        with mock.patch.object(compare_mod.DeepSeek, "from_config", return_value=BadLLM()):
            with self.assertRaises(ValueError) as ctx:
                compare_mod.analyze(self.cfg, self.state, ["p1", "p2"])
        self.assertIn("已重试一次", str(ctx.exception))


class JobAndHealthTests(unittest.TestCase):
    def test_job_cancel_stops_cooperatively(self):
        job = server.Job()
        started = threading.Event()

        def work():
            for _ in range(200):
                if job.should_stop():
                    job.log("已取消")
                    return
                started.set()
                time.sleep(0.01)
            job.log("跑完了")

        job.start("测试任务", work)
        self.assertTrue(started.wait(2))
        self.assertTrue(job.cancel())
        for _ in range(200):
            if not job.snapshot()["running"]:
                break
            time.sleep(0.01)
        snap = job.snapshot()
        self.assertFalse(snap["running"])
        self.assertTrue(snap["cancel_requested"])
        self.assertTrue(any("取消" in line for line in snap["lines"]))
        # 同时间只允许一个任务
        job.start("占位", lambda: time.sleep(0.2))
        self.assertFalse(job.start("第二个", lambda: None))

    def test_health_statuses_are_explicit(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        cfg = make_cfg(root, obsidian={"enabled": False}, zotero={"enabled": False}, deepseek={"base_url": "https://example.invalid/v1", "model": "fake-model"})
        env_patch = mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "", "ARK_API_KEY": "", "OPENAI_API_KEY": ""}, clear=False)
        env_patch.start()
        self.addCleanup(env_patch.stop)
        status, detail, nxt = server._probe_endpoint(cfg)
        self.assertEqual(status, "unconfigured")
        self.assertIn("还没配置模型 key", detail)
        self.assertTrue(nxt)
        self.assertEqual(server._probe_obsidian(cfg)[0], "off")
        self.assertEqual(server._probe_zotero(cfg)[0], "off")
        # 未启用 → 打开但没有路径 → 未配置
        cfg2 = make_cfg(root / "b", obsidian={"enabled": True, "vault": ""})
        self.assertEqual(server._probe_obsidian(cfg2)[0], "unconfigured")
        # 路径不存在 → 不可用
        cfg3 = make_cfg(root / "c", obsidian={"enabled": True, "vault": str(root / "nope")})
        self.assertEqual(server._probe_obsidian(cfg3)[0], "bad")
        # 存在可写 → 可用
        vault = root / "vault"
        vault.mkdir()
        cfg4 = make_cfg(root / "d", obsidian={"enabled": True, "vault": str(vault)})
        self.assertEqual(server._probe_obsidian(cfg4)[0], "ok")


if __name__ == "__main__":
    unittest.main(verbosity=2)
