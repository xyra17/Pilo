"""User-selected public sources. No browser cookies or private repository tokens."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import os
import re
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException
from pydantic import Field

from .store import Strict, check

SEARCH_TOKEN = os.getenv("PILO_BRAVE_API_KEY", "").strip()
KINDS = {"github": "读取公开 GitHub 项目", "search": "搜索公开网页"}
GITHUB = "https://api.github.com/repos/"
REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}$")
CODE = re.compile(
    r"\.(?:py|go|rs|ts|tsx|jsx|swift|kt|java|js|mjs|html|css|scss|vue|svelte|sh|rb|c|h|cpp|lua|md|mdx|toml|json|ya?ml|txt|ini|gradle|sql|proto|dart|zig|ex|cs|php|r|conf)$|(?:^|/)(?:Makefile|Dockerfile|LICENSE|README)$",
    re.IGNORECASE,
)


class Repository(Strict):
    repo: str = Field(min_length=3, max_length=250)
    path: str = Field("", max_length=280)
    ref: str = Field("", max_length=128, pattern=r"^[0-9a-f]{0,64}$")


class Query(Strict):
    query: str = Field(min_length=1, max_length=350)


def prepare(kind, values):
    if kind == "search":
        check(SEARCH_TOKEN, "没有配置搜索密钥，可以选择在浏览器中搜索", 409)
        return Query.model_validate(values).model_dump()
    item = Repository.model_validate(values)
    repo = item.repo.removeprefix("https://github.com/").rstrip("/").removesuffix(".git")
    check(
        REPOSITORY.fullmatch(repo) and repo.split("/")[1] not in (".", ".."),
        "请输入公开项目，格式为 作者/项目名",
        422,
    )
    path = item.path
    if path:
        check(
            not re.search(r"[\\\x00-\x1f\x7f]", path)
            and all(v not in ("", ".", "..") for v in path.split("/"))
            and CODE.search(path),
            "请选择仓库中的代码、说明或配置文件",
            422,
        )
    if item.ref:
        check(len(item.ref) in (40, 64), "版本标识长度不正确", 422)
    return {"repo": repo, "path": path, "ref": item.ref}


async def fetch(client, url, params=None, optional=False, limit=3 * 1024**2):
    try:
        async with client.stream("GET", url, params=params) as r:
            if r.status_code in (403, 429):
                raise HTTPException(429, "服务暂时限制了请求频率，请稍后再试。")
            if r.status_code == 404 and optional:
                return None
            check(r.status_code != 404, "没有找到公开项目或文件。请核对名称和访问范围。", 404)
            check(r.is_success, "公开服务暂时不可用，请确认项目地址和服务配置", 502)
            data = bytearray()
            async for chunk in r.aiter_bytes():
                check(len(data) + len(chunk) <= limit, "资料过大，请选择一个更小的文件。", 413)
                data.extend(chunk)
        return json.loads(data)
    except (httpx.HTTPError, ValueError):
        raise HTTPException(502, "读取资料时连接中断。请检查网络并稍后重试。") from None


def decode(value):
    check(isinstance(value, dict) and value.get("encoding") == "base64", "请选择较小的文本文件", 422)
    try:
        result = base64.b64decode(value["content"]).decode("utf-8-sig")
        check("\x00" not in result, "这个文件不是纯文本", 422)
        return result
    except (ValueError, TypeError, KeyError):
        raise HTTPException(422, "文件编码不受支持，请选择 UTF-8 文本。") from None


async def github(payload, transport=None):
    repo = payload["repo"]
    url = GITHUB + repo
    home = "https://github.com/" + repo
    default = {"User-Agent": "Pilo-Personal/2.0", "Accept": "application/vnd.github+json"}
    async with httpx.AsyncClient(
        trust_env=False, timeout=16, transport=transport, headers=default, follow_redirects=False
    ) as c:
        if payload["path"]:
            path = quote(payload["path"], safe="/")
            ref = payload.get("ref")
            data = await fetch(c, url + "/contents/" + path, {"ref": ref} if ref else None)
            value = decode(data)
            check(value.strip(), "这个文件是空的", 422)
            endpoint = home + "/blob/" + (ref or "HEAD") + "/" + path
            return {
                "summary": "已读取公开文件" + ("的前 30,000 字" if len(value) > 30000 else ""),
                "name": payload["path"][:180],
                "text": value[:30000],
                "url": endpoint,
                "undo": False,
            }
        meta = await fetch(c, url)
        check(
            not meta.get("private") and meta.get("full_name", "").casefold() == repo.casefold(),
            "项目已重命名或不再公开，请核对地址。",
            409,
        )
        branch = meta.get("default_branch") or "main"
        latest = await fetch(c, url + "/commits/" + quote(branch, safe=""), optional=True)
        ref = latest.get("sha") if latest else None
        check(ref and re.fullmatch("[a-f0-9]{40,64}", ref), "仓库中还没有可读取的提交。", 422)
        readme, tree, issues = await asyncio.gather(
            fetch(c, url + "/readme", {"ref": ref}, optional=True),
            fetch(c, url + "/git/trees/" + ref, {"recursive": "1"}, optional=True, limit=14 * 1024**2),
            fetch(c, url + "/issues", {"state": "open", "per_page": 12}, optional=True)
            if meta.get("has_issues")
            else asyncio.sleep(0, result=[]),
        )
        files = [
            x["path"]
            for x in (tree or {}).get("tree", [])
            if x["type"] == "blob"
            and x.get("size", 0) < 800000
            and CODE.search(x.get("path", ""))
            and len(x["path"]) <= 280
        ]
        directory = list(dict.fromkeys(x.split("/")[0] for x in files))
        pending = [
            {"id": x["number"], "title": x["title"][:160], "url": home + "/issues/" + str(x["number"])}
            for x in (issues or [])
            if not x.get("pull_request")
        ][:6]
        license = (meta.get("license") or {}).get("spdx_id") or "暂未识别"
        first = [
            repo,
            meta.get("description") or "",
            "版本 " + ref,
            "主要语言 " + str(meta.get("language") or "未标注"),
            "许可证 " + license,
            "最近推送 " + str(meta.get("pushed_at", "")),
            "根目录节选 " + "、".join(directory[:30]),
        ]
        hints = [
            x
            for x in files
            if re.search(
                r"(?:^|/)(?:tests?|spec|__tests__|\.github/workflows)/|(?:\.spec|\.test|_test)\.",
                x,
                re.IGNORECASE,
            )
        ]
        if hints:
            first.append("测试与工作流文件节选（未运行）\n" + "\n".join(hints[:14]))
        first.extend("Issue #" + str(x["id"]) + " " + x["title"] for x in pending)
        if readme and readme.get("encoding") == "base64":
            with contextlib.suppress(HTTPException):
                first.append("README 节选\n" + decode(readme)[:11000])
        return {
            "summary": "已读取仓库、目录和公开记录。没有运行项目代码。",
            "name": repo,
            "text": "\n".join(filter(bool, first)),
            "url": home,
            "repo": repo,
            "ref": ref,
            "files": files[:450],
            "more": len(files) > 450 or bool(tree and tree.get("truncated")),
            "issues": pending,
            "undo": False,
        }


async def search(payload, transport=None):
    check(SEARCH_TOKEN, "未配置搜索服务", 409)
    headers = {"X-Subscription-Token": SEARCH_TOKEN, "Accept": "application/json"}
    async with httpx.AsyncClient(
        trust_env=False, timeout=14, transport=transport, headers=headers, follow_redirects=False
    ) as c:
        data = await fetch(
            c,
            "https://api.search.brave.com/res/v1/web/search",
            {"q": payload["query"], "count": 8, "text_decorations": "false"},
        )
        hits = []
        for r in data.get("web", {}).get("results", [])[:8]:
            url = r.get("url", "")
            if not url.startswith("https://") or not urlsplit(url).hostname:
                continue
            hits.append(
                {
                    "title": r.get("title", url)[:180],
                    "url": url[:1800],
                    "snippet": r.get("description", "")[:550],
                }
            )
        return {
            "summary": f"找到 {len(hits)} 条网页摘要，正文尚未读取。",
            "name": payload["query"][:200],
            "text": "\n\n".join(x["title"] + "\n" + x["snippet"] + "\n" + x["url"] for x in hits),
            "hits": hits,
            "undo": False,
        }
