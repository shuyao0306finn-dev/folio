"""阶段 5a：Zotero Web API —— 建分类、建条目、传 PDF。"""

from __future__ import annotations

import hashlib
from pathlib import Path

import requests

from .config import Config, ConfigError
from .util import reason


class ZoteroError(RuntimeError):
    pass


class _DirtyFile(ZoteroError):
    """云端留了文件记录但实际取不到（历史残留），需要删掉附件重来。"""


class Zotero:
    def __init__(self, api_key: str, user_id: str, library_type: str = "user") -> None:
        self.library_type = library_type if library_type in {"user", "group"} else "user"
        self.base = f"https://api.zotero.org/{self.library_type}s/{user_id}"
        self.session = requests.Session()
        self.session.headers.update({"Zotero-API-Version": "3", "Authorization": f"Bearer {api_key}"})

    @classmethod
    def from_config(cls, cfg: Config) -> "Zotero | None":
        if not cfg.get("zotero.enabled"):
            return None
        try:
            key = cfg.env("ZOTERO_API_KEY")
            user = cfg.env("ZOTERO_USER_ID")
        except ConfigError:
            raise ZoteroError(
                f"已启用 Zotero 但没填 key：在 {cfg.env_path()} 里填 ZOTERO_API_KEY 和 ZOTERO_USER_ID"
                "（zotero.org/settings/keys 新建，勾选允许写文件和笔记）"
            ) from None
        return cls(key, user, str(cfg.get("zotero.library_type", "user")))

    # ---- 基础请求 ----
    def _call(self, method: str, url: str, **kwargs):
        try:
            return self.session.request(method, url, timeout=kwargs.pop("timeout", 60), **kwargs)
        except requests.RequestException as exc:
            raise ZoteroError(f"连不上 Zotero（{reason(exc)}）") from exc

    def _check(self, response, action: str):
        if response.status_code < 400:
            return response
        if response.status_code in (401, 403):
            raise ZoteroError(f"{action}失败：key 没权限。检查 key 是否勾选了「写」和「文件」权限")
        if response.status_code == 404:
            raise ZoteroError(f"{action}失败：userID 或 library_type 不对（HTTP 404）")
        if response.status_code == 429:
            raise ZoteroError(f"{action}失败：Zotero 限流了，歇几十秒再试")
        if response.status_code in (413, 507):
            raise ZoteroError(f"{action}失败：Zotero 存储空间不足，去 zotero.org 清理或升级存储")
        raise ZoteroError(f"{action}失败 HTTP {response.status_code}：{response.text[:200]}")

    def _request(self, method: str, path: str, **kwargs):
        return self._check(self._call(method, f"{self.base}/{path.lstrip('/')}", **kwargs), "Zotero 请求")

    # ---- 分类 ----
    def collections(self) -> list[dict]:
        result, start = [], 0
        while True:
            data = self._request("GET", f"collections?limit=100&start={start}").json()
            if not data:
                return result
            result.extend(data)
            start += 100

    def ensure_collection(self, name: str, parent: str | None = None) -> str:
        cache = getattr(self, "_collection_cache", None)
        if cache is None:
            cache = {}
            for item in self.collections():
                data = item.get("data") or {}
                cache[(data.get("name"), data.get("parentCollection") or None)] = item["key"]
            self._collection_cache = cache
        if (name, parent) in cache:
            return cache[(name, parent)]
        payload = {"name": name}
        if parent:
            payload["parentCollection"] = parent
        data = self._request("POST", "collections", json=[payload]).json()
        key = data["successful"]["0"]["key"]
        cache[(name, parent)] = key
        return key

    # ---- 条目 ----
    def find_by_slug(self, slug: str, collection: str) -> str | None:
        """按 extra 里的 Folio slug 找已有条目，避免重复建档。"""
        marker = f"Folio slug: {slug}"
        start = 0
        while True:
            data = self._request("GET", f"collections/{collection}/items/top?limit=100&start={start}").json()
            if not data:
                return None
            for item in data:
                if marker in str((item.get("data") or {}).get("extra") or "").splitlines():
                    return item["key"]
            if len(data) < 100:
                return None
            start += 100

    def find_by_tag(self, tag: str, collection: str) -> str | None:
        """旧版本把 slug 当标签；新版本不再用，只用于认领历史条目。"""
        data = self._request("GET", f"collections/{collection}/items/top?tag={requests.utils.quote(tag)}&limit=1").json()
        return data[0]["key"] if data else None

    def create_item(self, payload: dict) -> str:
        data = self._request("POST", "items", json=[payload]).json()
        return data["successful"]["0"]["key"]

    # ---- 附件 ----
    def ensure_pdf(self, parent_key: str, pdf: Path, title: str) -> bool:
        """条目已在时用：核实云端文件，保留旧版本及暂时无法验证的附件。"""
        digest = hashlib.md5(pdf.read_bytes()).hexdigest()
        try:
            children = self._request("GET", f"items/{parent_key}/children").json()
        except (ZoteroError, ValueError) as exc:
            raise ZoteroError("暂时无法检查已有附件，请稍后重试") from exc
        for child in children or []:
            data = child.get("data") or {}
            if data.get("itemType") != "attachment" or data.get("contentType") != "application/pdf":
                continue
            key = str(data.get("key") or data.get("itemKey") or "")
            if not key:
                continue
            stored = str(data.get("md5") or "").lower()
            if stored and stored != digest:
                continue  # A different version belongs to the user.
            if self._file_ok(key, digest):
                return True
            if stored == digest:
                raise ZoteroError("已有附件暂时无法下载核实，已保留原件，请稍后重试")
        return self.upload_pdf(parent_key, pdf, title)

    def _delete_item(self, key: str, version=None) -> None:
        headers = {}
        if version not in (None, "", 0, "0"):
            headers["If-Unmodified-Since-Version"] = str(version)
        else:
            meta = self._call("GET", f"{self.base}/items/{key}")
            if meta.status_code < 400:
                headers["If-Unmodified-Since-Version"] = str(meta.headers.get("Last-Modified-Version") or 0)
        self._call("DELETE", f"{self.base}/items/{key}", headers=headers)

    def _new_attachment(self, parent_key: str, pdf: Path, title: str) -> str:
        attachment = {
            "itemType": "attachment",
            "linkMode": "imported_file",
            "title": f"{title}.pdf",
            "filename": pdf.name,
            "contentType": "application/pdf",
            "parentItem": parent_key,
            "tags": [],
        }
        data = self._request("POST", "items", json=[attachment]).json()
        entry = data.get("successful", {}).get("0") if isinstance(data, dict) else None
        key = str((entry or {}).get("key") or "")
        if not key:
            raise ZoteroError(f"建附件条目后没拿到 key：{str(data)[:200]}")
        return key

    def upload_pdf(self, parent_key: str, pdf: Path, title: str) -> bool:
        """Zotero Web API 三步上传：申请授权（form）→ 传文件（multipart）→ 注册。"""
        content = pdf.read_bytes()
        digest = hashlib.md5(content).hexdigest()
        mtime = int(pdf.stat().st_mtime * 1000)
        for attempt in (1, 2):
            key = self._new_attachment(parent_key, pdf, title)
            try:
                return self._push(key, pdf, content, digest, mtime)
            except _DirtyFile:
                self._delete_item(key)  # 脏记录自愈：删掉这个附件，重建再传一次
                if attempt == 2:
                    raise ZoteroError("Zotero 上这条附件反复取不到文件，已在 Zotero 里删掉重试仍不行，请稍后再跑一次") from None
        return False

    def _push(self, key: str, pdf: Path, content: bytes, digest: str, mtime: int) -> bool:
        # 1) 申请上传授权：必须 form-urlencoded + params=1，才会返回 S3 表单参数
        auth = self._call(
            "POST",
            f"{self.base}/items/{key}/file",
            data={
                "md5": digest,
                "filename": pdf.name,
                "filesize": str(len(content)),
                "mtime": str(mtime),
                "contentType": "application/pdf",
                "charset": "",
                "params": "1",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded", "If-None-Match": "*"},
        )
        if auth.status_code == 412:
            if self._file_ok(key):
                return True
            raise _DirtyFile("云端有文件记录但取不到")
        self._check(auth, "申请上传授权")
        info = auth.json()
        if info.get("exists"):
            return True
        url = str(info.get("url") or "")
        if not url:
            raise ZoteroError("申请上传授权没返回地址：Zotero 存储空间可能已满")

        # 2) 传文件：multipart，key 字段必须排第一个，file 最后
        params = {str(k): str(v) for k, v in (info.get("params") or {}).items()}
        fields: list[tuple] = []
        if "key" in params:
            fields.append(("key", (None, params.pop("key"))))
        for name, value in params.items():
            fields.append((name, (None, value)))
        fields.append(("file", (pdf.name, content, str(info.get("contentType") or "application/pdf"))))
        try:
            put = requests.post(url, files=fields, timeout=300)
        except requests.RequestException as exc:
            raise ZoteroError(f"上传到 Zotero 存储失败（{reason(exc)}）") from exc
        if put.status_code not in {200, 201, 204}:
            raise ZoteroError(f"上传到 Zotero 存储失败 HTTP {put.status_code}：{put.text[:200]}")

        # 3) 注册上传，把文件和条目对上
        upload_key = str(info.get("uploadKey") or "")
        if upload_key:
            reg = self._call(
                "POST",
                f"{self.base}/items/{key}/file",
                data={"upload": upload_key},
                headers={"Content-Type": "application/x-www-form-urlencoded", "If-None-Match": "*"},
            )
            self._check(reg, "注册上传")

        # 4) 回查：确认真的能下下来，且内容没被污染
        if not self._file_ok(key, digest):
            raise ZoteroError("上传走完了但云端取不到这个文件，或内容和本地不一致")
        return True

    def _file_ok(self, key: str, digest: str | None = None) -> bool:
        """探测云端文件能不能下载；给了 digest 就顺带核对内容。"""
        try:
            response = self._call("GET", f"{self.base}/items/{key}/file", stream=True, allow_redirects=True, timeout=120)
        except ZoteroError:
            return False
        try:
            if response.status_code != 200:
                return False
            if not digest:
                return True
            hasher = hashlib.md5()
            for block in response.iter_content(1 << 16):
                hasher.update(block)
            return hasher.hexdigest() == digest
        finally:
            response.close()
