"""Offline integration checks for user-selected records and simulated publisher responses."""

import io
import json
import socket
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import pypdfium2 as pdfium
from test_folio_v03 import make_cfg

from folio import cnki, downloads, server, sources
from folio import fulltext as ft
from folio.state import State


def stop():
    return False


def article():
    return sources.normalize({"title": "An example paper", "doi": "10.7777/demo", "author": "Smith, Eve"})


class SourcesTest(unittest.TestCase):
    def test_scholar_bibtex(self):
        r = sources.parse(
            "@article{w,title={Long {PDF} case},author={Lee and Wang},doi={https://doi.org/10.9999/ABC}}"
        )[0]
        self.assertEqual((r["doi"], r["title"], r["author"]), ("10.9999/abc", "Long PDF case", "Lee; Wang"))

    def test_ris(self):
        row = sources.parse("TY  - JOUR\nTI  - Sample\nL1  - https://pub.example/a.pdf\nER  -")[0]
        self.assertTrue(row["pdf"].endswith("/a.pdf"))

    def test_wos_plain(self):
        text = "\ufeffFN Clarivate\nVR 1.0\nPT J\nAU Li\n   Liu\nTI A title\n   continued\nPY 2023\nDI 10.7777/wos\nER\nPT J\nTI Part two\nER\nEF"
        rows = sources.parse(text)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            (rows[0]["title"], rows[0]["author"], rows[0]["doi"]),
            ("A title continued", "Li; Liu", "10.7777/wos"),
        )

    def test_wos_tab(self):
        rows = sources.parse("Article Title\tAuthor Full Names\tDOI\nA title\tLiu, Wei\t10.7777/abc")
        self.assertEqual(rows[0]["author"], "Liu, Wei")
        self.assertEqual(sources.parse("TI\tDI\nSecond\t10.7777/def")[0]["doi"], "10.7777/def")

    def test_doi_list(self):
        rows = sources.parse("https://doi.org/10.7777/ABC\n10.7777/X\nhttps://arxiv.org/abs/1706.03762")
        self.assertEqual([r["doi"] for r in rows], ["10.7777/abc", "10.7777/x", ""])
        self.assertIn("/pdf/", rows[2]["pdf"])

    def test_bad_source(self):
        for bad in (
            "",
            "blob:123",
            "file:///tmp/sample.pdf",
            "https://user:password@example.com/",
            "https://host:123/",
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                sources.parse(bad)
        with self.assertRaises(ValueError):
            sources.prepare([article()] * 101)

    def test_read_one_page(self):
        d = Mock(name="Chrome")
        d.js_on_host.return_value = json.dumps({"rows": [{**article(), "selected": True}]})
        with patch.object(cnki, "driver", return_value=d):
            self.assertTrue(sources.read_page(None, "wos")[0]["selected"])
            self.assertEqual(d.js_on_host.call_count, 1)
            self.assertNotIn(".click(", d.js_on_host.call_args.args[1])
            d.js_on_host.return_value = json.dumps({"error": "请人工验证"})
            with self.assertRaisesRegex(ValueError, "验证"):
                sources.read_page(None, "wos")


class PublicAccessTest(unittest.TestCase):
    def test_reject_non_public_addresses(self):
        for addr in ("127.0.0.1", "10.0.0.1", "169.254.169.254", "::1", "192.168.0.1", "224.0.0.1"):
            with (
                self.subTest(addr=addr),
                patch.object(socket, "getaddrinfo", return_value=[(2, 1, 6, "", (addr, 443))]),
            ):
                with self.assertRaises(ft.Failure) as failure:
                    ft._endpoint("test.example")
                self.assertEqual(failure.exception.code, "unsafe")

    def test_redirect_revalidated(self):
        resp = Mock(status=302, headers={"Location": "http://127.0.0.1/private"})
        with (
            patch.object(ft, "_endpoint", side_effect=["93.184.216.34", ft.Failure("unsafe")]) as ip,
            patch.object(ft.urllib3.HTTPSConnectionPool, "urlopen", return_value=resp) as request,
        ):
            with self.assertRaises(ft.Failure):
                ft._fetch("https://pub.example/start", stop)
            self.assertEqual(ip.call_count, 2)
            self.assertEqual(request.call_count, 1)
            self.assertFalse(request.call_args.kwargs["redirect"])
            self.assertNotIn("Cookie", request.call_args.kwargs["headers"])

    def test_http_classification(self):
        for status, code in [
            (401, "login"),
            (402, "paid"),
            (403, "denied"),
            (429, "limited"),
            (404, "unavailable"),
            (503, "http"),
        ]:
            with (
                self.subTest(status=status),
                patch.object(ft, "_endpoint", return_value="93.184.216.34"),
                patch.object(ft.urllib3.HTTPSConnectionPool, "urlopen", return_value=Mock(status=status)),
            ):
                with self.assertRaises(ft.Failure) as fail:
                    ft._fetch("https://pub.example/paper", stop)
                self.assertEqual(fail.exception.code, code)

    def test_no_payment_or_login_followup(self):
        for text, code in [
            ("Purchase this article", "paid"),
            ("Subscribe to read", "paid"),
            ("Log in to download", "login"),
            ("Verify you are human", "verify"),
            ("付费阅读", "paid"),
        ]:
            raw = (
                '<html><meta name="citation_pdf_url" content="/private.pdf"><p>' + text + "</p></html>"
            ).encode()
            with (
                self.subTest(text=text),
                patch.object(ft, "_fetch", return_value=("https://pub.example", raw)) as request,
            ):
                with self.assertRaises(ft.Failure) as fail:
                    ft.resolve({**article(), "pdf": "https://pub.example/doc"}, stop)
                self.assertEqual(fail.exception.code, code)
                request.assert_called_once()

    def test_corrupt_pdf(self):
        with patch.object(ft, "_fetch", return_value=("https://pub.example", b"%PDF-damaged")):
            with self.assertRaisesRegex(ft.Failure, "PDF"):
                ft._document("https://pub.example", stop, article())

    def test_closed_not_called_paid(self):
        with (
            patch.object(
                ft,
                "_json",
                return_value={
                    "doi": "10.7777/demo",
                    "open_access": {"is_oa": False},
                    "locations": [{"is_oa": False, "pdf_url": "https://pub.example/private.pdf"}],
                },
            ),
            patch.object(ft, "_document") as doc,
        ):
            with self.assertRaises(ft.Failure) as fail:
                ft.resolve(article(), stop)
            self.assertEqual(fail.exception.code, "missing")
            doc.assert_not_called()

    def test_ambiguous_title(self):
        data = {
            "message": {
                "items": [{"DOI": "10.7777/" + k, "title": ["An example paper"]} for k in ("abc", "def")]
            }
        }
        with patch.object(ft, "_json", return_value=data):
            with self.assertRaises(ft.Failure) as fail:
                ft.lookup_title(article(), stop)
            self.assertEqual(fail.exception.code, "nomatch")

    def test_transfer_limit(self):
        resp = Mock(status=200, headers={"Content-Length": str(ft.MAX_PDF_BYTES + 1)})
        with (
            patch.object(ft, "_endpoint", return_value="93.184.216.34"),
            patch.object(ft.urllib3.HTTPSConnectionPool, "urlopen", return_value=resp),
        ):
            with self.assertRaisesRegex(ft.Failure, "上限"):
                ft._fetch("https://pub.example/a.pdf", stop)
            resp.stream.assert_not_called()


class BatchTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = make_cfg(Path(tmp.name))
        self.state = State.load(self.cfg.state_path)
        buffer = io.BytesIO()
        with pdfium.PdfDocument.new() as doc:
            with closing(doc.new_page(200, 300)):
                pass
            doc.save(buffer)
        self.pdf = buffer.getvalue()
        self.progress = Mock()

    def batch(self, rows, stop=stop):
        downloads.run(self.cfg, self.state, "wos", rows, Mock(), self.progress, stop)

    def test_mixed_batch_and_restart(self):
        r = article()
        rows = [
            {**r, "doi": "10.7777/paid", "pdf": "https://pub.example/pay"},
            {**r, "pdf": "https://pub.example/a.pdf"},
            r,
        ]
        with patch.object(
            ft,
            "_fetch",
            side_effect=[
                ("https://pub.example/pay", b"<p>Buy this article</p>"),
                ("https://pub.example/a.pdf", self.pdf),
            ],
        ) as get:
            self.batch(rows)
            self.assertEqual(get.call_count, 2)
        self.assertEqual(self.progress.call_args.args[:2], (3, 3))
        self.assertEqual([i["code"] for i in downloads.history(self.cfg)], ["duplicate", "ok", "paid"])
        saved = State.load(self.cfg.state_path)
        self.assertEqual(len(saved.papers), 1)
        paper = next(iter(saved.papers.values()))
        self.assertEqual(paper["database"], "Web of Science")
        self.assertEqual(paper["doi"], r["doi"])
        self.assertEqual(Path(paper["pdf_path"]).read_bytes(), self.pdf)
        self.assertTrue(downloads.existing(saved, r))
        server.clear_local_data(self.cfg)
        self.assertFalse(downloads.history(self.cfg))
        self.assertTrue(Path(paper["pdf_path"]).is_file())

    def test_attach_existing(self):
        self.state.upsert("abc", title="Original title", doi=article()["doi"], user_field="preserved")
        with patch.object(ft, "resolve", return_value=self.pdf):
            self.batch([article()])
        self.assertEqual(len(self.state.papers), 1)
        self.assertEqual(self.state.papers["abc"]["user_field"], "preserved")
        self.assertTrue(self.state.done("abc", "download"))

    def test_cancel_no_false_completion(self):
        with patch.object(ft, "resolve", side_effect=ft.Failure("cancelled")):
            self.batch([article(), article()])
        self.assertEqual(self.progress.call_args.args[:2], (0, 2))
        self.assertEqual(len(downloads.history(self.cfg)), 1)
        self.assertFalse(self.state.papers)

    def test_journal_redacts_and_recovers(self):
        downloads.record(
            self.cfg, "scholar", {**article(), "url": "https://pub.example/doc?token=SECRET"}, "timeout"
        )
        with downloads.journal(self.cfg).open("a") as out:
            out.write("broken\n")
        downloads.record(self.cfg, "wos", article(), "timeout")
        records = downloads.history(self.cfg)
        self.assertEqual(len(records), 2)
        self.assertNotIn("SECRET", str(records))
        self.assertEqual([r["retry"] for r in records], [True, False])

    def test_cnki_skips_before_download(self):
        path = self.cfg.pdf_dir / "p.pdf"
        path.write_bytes(self.pdf)
        self.state.upsert("p", source_id="https://kns.cnki.net/p", pdf_path=str(path))
        rows = [
            {"title": "A", "href": "https://kns.cnki.net/p"},
            {"title": "B", "href": "https://kns.cnki.net/q"},
        ]
        with patch.object(cnki, "download_one", return_value=(None, "知网提示账户余额不足")) as get:
            cnki.download_rows(rows, self.cfg, self.state, interval=0, log=Mock())
            get.assert_called_once()
        self.assertEqual([x["code"] for x in downloads.history(self.cfg)], ["paid", "duplicate"])

    def test_cnki_cancel(self):
        cnki.download_rows(
            [{"title": "A"}],
            self.cfg,
            self.state,
            log=Mock(),
            progress=self.progress,
            should_stop=lambda: True,
        )
        self.assertEqual(self.progress.call_args.args[:2], (0, 1))


class SchoolLibraryTests(unittest.TestCase):
    def test_match_year_surname_and_editorial_label(self):
        row = sources.normalize(dict(title="Attention Is All You Need", author="Annaswamy, A", date="2026"))
        data = {
            "message": {
                "items": [
                    {
                        "title": ["Attention Is All You Need"],
                        "DOI": "10.1111/other",
                        "author": [{"family": "Vaswani"}],
                        "published": {"date-parts": [[2026]]},
                    },
                    {
                        "title": ["Attention Is All You Need [From the Editor]"],
                        "DOI": "10.1111/matched",
                        "author": [{"family": "Annaswamy"}],
                        "published": {"date-parts": [[2026]]},
                    },
                ]
            }
        }
        with patch.object(ft, "_json", return_value=data):
            self.assertEqual(ft.lookup_title(row, stop), "10.1111/matched")
            row["date"] = "2018"
            with self.assertRaises(ft.Failure):
                ft.lookup_title(row, stop)

    def test_direct_doi_mismatch(self):
        data = b'<html><meta name="citation_doi" content="10.8888/wrong"><meta name="citation_pdf_url" content="/pdf"></html>'
        with patch.object(ft, "_fetch", return_value=("https://pub.example", data)) as fetch:
            with self.assertRaises(ft.Failure) as fail:
                ft._document("https://pub.example", stop, article())
            self.assertEqual(fail.exception.code, "nomatch")
            fetch.assert_called_once()
