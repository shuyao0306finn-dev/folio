"""Read a single user-opened results page or user-exported records. No search automation."""

from __future__ import annotations

import csv
import io
import json
import re
from urllib.parse import unquote, urlsplit

from . import cnki, imports
from .browser import BrowserError

SITES = {
    "scholar": ("Google 学术", "scholar.google.com", "https://scholar.google.com/"),
    "wos": ("Web of Science", "webofscience.com", "https://www.webofscience.com/wos/woscc/basic-search"),
}
LIMIT = 100
DOI = re.compile(r"10\.\d{4,9}/[^\s?#\"<>]+", re.I)

# Executed only on explicit request, never clicks a result, changes selection or turns pages.
READ_PAGE = r"""(() => {
 const mode = '__SITE__', gs = mode === 'scholar', host = location.hostname;
 const result = (rows=[], error='') => JSON.stringify({rows,error});
 if (location.protocol !== 'https:' || !(gs ? host === 'scholar.google.com' :
     /(^|\.)webofscience\.com$/.test(host))) return result([], '请切换到对应的检索结果页');
 if (document.querySelector('form#captcha-form, #captcha, #challenge-form') ||
   /unusual traffic|verify you are human|人机验证/i.test(document.body.innerText.slice(0,600)))
   return result([], '请先在浏览器中完成验证');
 const nodes = Array.from(document.querySelectorAll(gs ? '.gs_r.gs_or, .gs_r[data-cid]' :
   'app-record, app-summary-record, [data-ta="record-container"]'));
 if (!gs && !nodes.length) {
   for (const a of document.querySelectorAll('a[href*="/full-record/"]')) {
     const card = a.closest('article, [role="listitem"], .summary-record, .record');
     if (card && !nodes.includes(card)) nodes.push(card);
   }
 }
 if (!nodes.length && !gs && /basic-search|field-search/.test(location.pathname))
   return result([], '已进入 Web of Science 检索页。请先检索，在结果页勾选需要的文献后再读取。');
 if (!nodes.length && gs && !location.search)
   return result([], '请先在 Google 学术输入关键词并检索，再读取当前页。');
 const rows = [];
 const selectedCount = gs ? 0 : nodes.filter(el => el.querySelector('input[type=checkbox]:checked, [role=checkbox][aria-checked="true"]')).length;
 for (const n of nodes) {
   if (!n.getClientRects().length || n.parentElement.closest('app-record, app-summary-record')) continue;
   const checked = !gs && !!n.querySelector('input[type=checkbox]:checked,[role=checkbox][aria-checked="true"]');
   const title = gs ? n.querySelector('.gs_rt a[href]') || n.querySelector('.gs_rt') :
     n.querySelector('a[href*="/full-record/"]') || n.querySelector('[data-ta="summary-record-title-link"], .title-link, .title');
   if (!title || !title.innerText.trim()) continue;
   const all = Array.from(n.querySelectorAll('a[href]')).filter(a => /^https?:$/.test(a.protocol));
   const pdf = gs ? all.find(a => a.matches('.gs_or_ggsm a, .gs_ggs a, a.gs_aa_fv') &&
     (/PDF/i.test(a.textContent) || /\.pdf(?:[?#]|$)/i.test(a.href))) :
     all.find(a => !/(^|\.)webofscience\.com$/.test(a.hostname) && (/\.pdf(?:[?#]|$)/i.test(a.href) || /\bPDF\b/i.test(a.innerText)));
   const doi = all.find(a => /^(dx\.)?doi\.org$/i.test(a.hostname));
   const author = n.querySelector(gs ? '.gs_a' : '[data-ta="authors"], .authors');
   const by = (author?.innerText || '').trim();
   const date = gs ? by : n.querySelector('[data-ta="summary-record-pubdate"]')?.textContent || n.innerText;
   const source = gs ? '' : (n.querySelector('.summary-source-title-link')?.innerText || '').replace('arrow_drop_down','').trim();
   const authors = gs ? [] : Array.from(n.querySelectorAll('a.authors')).map(a=>a.innerText.trim()).filter(Boolean);
   const direct = pdf && (/\bPDF\b/i.test(pdf.textContent) || /\.pdf(?:[?#]|$)/i.test(pdf.href));
   const article = all.find(a => /^(?:https:)$/.test(a.protocol) &&
     !/(^|\.)webofscience\.com$/.test(a.hostname) && /publisher|full text|出版商|全文/i.test(a.innerText));
   rows.push({title: title.innerText.replace(/^\s*\[[^\]]+\]\s*/, '').trim(),
      author: gs ? by.replace(/\s+/g,' ').split(' - ')[0].replace(/, /g,'; ') : (authors.join('; ') || by),
      source, date: (date.match(/(?:19|20)\d\d/)||[])[0]||'',
      doi: doi?.href || (n.innerText.match(/10\.\d{4,9}\/[^\s]+/i)||[])[0] || '',
      url: article?.href || (title.hostname && /(^|\.)webofscience\.com$/.test(title.hostname) ? title.origin + title.pathname : title.href) || '', pdf: direct ? pdf.href : '',
      selected: checked});
 }
 if (selectedCount > rows.filter(r=>r.selected).length) return result([], '已检测到勾选，但对应的题名尚未加载。请滚动到选中的条目或使用导出文件。');
 return result(rows);
})()"""


def clean_url(value):
    value = str(value or "").strip()
    if not value or len(value) > 4096 or re.search(r"[\x00-\x20\\]", value):
        return ""
    try:
        parts = urlsplit(value)
        if (
            parts.scheme not in ("https", "http")
            or not parts.hostname
            or ":" in parts.hostname
            or parts.username is not None
        ):
            return ""
        if parts.port not in (None, 443 if parts.scheme == "https" else 80):
            return ""
        return parts._replace(scheme="https", netloc=parts.hostname, fragment="").geturl()
    except ValueError:
        return ""


def doi_of(value):
    raw = re.sub(
        r"^(?:doi:\s*|https?://(?:dx\.)?doi.org/)", "", unquote(str(value or "").strip()), flags=re.I
    )
    return raw.lower() if DOI.fullmatch(raw) and len(raw) <= 300 else ""


def normalize(item):
    if not isinstance(item, dict):
        raise ValueError("题录格式无效")
    row = {k: " ".join(str(item.get(k) or "").split())[:500] for k in ("title", "author", "source", "date")}
    row["date"] = row["date"][:20]
    row["pdf"] = clean_url(item.get("pdf"))
    row["url"] = clean_url(item.get("url"))
    row["doi"] = doi_of(item.get("doi")) or doi_of(row["url"])
    if not row["doi"] and not row["pdf"] and row["url"].startswith("https://arxiv.org/abs/"):
        row["pdf"] = row["url"].replace("/abs/", "/pdf/", 1)
    if not row["doi"]:
        match = DOI.search(unquote(row["url"]))
        if match:
            row["doi"] = doi_of(match[0].removesuffix(".pdf"))
    row["selected"] = item.get("selected") is True
    if not row["doi"] and not row["url"] and row["pdf"]:
        row["url"] = row["pdf"]
    if not row["title"]:
        row["title"] = row["doi"] or row["pdf"] or row["url"]
    return row


def _wos(text):
    if "\t" in text.splitlines()[0]:
        records = csv.DictReader(io.StringIO(text), delimiter="\t")
    else:
        records, fields, tag = [], {}, ""
        for line in text.splitlines() + ["ER"]:
            if line.strip() == "ER":
                if fields:
                    records.append(fields)
                fields, tag = {}, ""
            elif line.startswith("   ") and tag:
                fields[tag] += ("; " if tag in ("AU", "AF") else " ") + line.strip()
            elif len(line) > 3 and line[2] == " ":
                tag = line[:2]
                fields[tag] = line[3:].strip()
    for r in records:

        def val(*keys):
            return next((r.get(k) for k in keys if r.get(k)), "")

        if val("TI", "Article Title"):
            yield dict(
                title=val("TI", "Article Title"),
                author=val("AF", "AU", "Author Full Names", "Authors"),
                doi=val("DI", "DOI", "DOI Link"),
                date=val("PY", "Publication Year"),
                source=val("SO", "Source Title"),
                url=val("URL", "UR"),
                pdf=val("PDF"),
            )


def parse(text):
    if not isinstance(text, str) or len(text) > 4_000_000:
        raise ValueError("题录文本过大，请分批导入")
    text = text.lstrip("\ufeff").strip()
    if re.search(r"(?m)^TY\s+- ", text):
        items = imports.parse_ris(text)
    elif re.search(r"(?m)^@\w+\s*[{(]", text):
        items = imports.parse_bibtex(text)
    elif re.search(r"(?m)^(?:FN |PT |TI )", text) or "\t" in text.partition("\n")[0]:
        items = list(_wos(text))
    else:
        items = []
        for line in text.splitlines():
            line = line.strip()
            if line:
                if doi_of(line):
                    items.append(dict(doi=line))
                elif clean_url(line):
                    items.append(dict(url=line))
                else:
                    raise ValueError("请粘贴 DOI 或完整链接，每行一条；也可使用导出的题录文件")
    return prepare(items)


def prepare(items):
    if not isinstance(items, list) or len(items) > LIMIT:
        raise ValueError(f"每批最多 {LIMIT} 篇，请缩小页面条数或拆分文件")
    rows = [normalize(x) for x in items]
    if not rows or not all(r["title"] for r in rows):
        raise ValueError("未识别到题录。请确认停在结果页，或改用导出的文件")
    return rows


def read_page(cfg, site):
    name, host, _ = SITES[site]
    drv = cnki.driver(cfg)
    script = READ_PAGE.replace("__SITE__", site)
    try:
        # Prefer the active search page if several tabs for one site exist.
        if drv.name == "safari" and host in drv.url():
            raw = drv.js(script, timeout=15)
        else:
            raw = drv.js_on_host(host, script, timeout=20)
        out = json.loads(raw)
    except (ValueError, BrowserError, OSError) as exc:
        if (
            site == "wos"
            and drv.name == "safari"
            and any(urlsplit(tab).hostname == "access.clarivate.com" for tab in drv.tab_urls())
        ):
            raise ValueError(
                "WoS 需要登录。请从学校图书馆进入 Web of Science，检索后保留结果页再读取。"
            ) from exc
        raise ValueError(
            f"未能读取 {name}。请用「打开」进入检索结果页，检查浏览器授权，或改用文件导入"
        ) from exc
    if out.get("error"):
        raise ValueError(out["error"])
    return prepare(out.get("rows") or [])
