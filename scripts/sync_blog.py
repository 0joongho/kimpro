#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0joongho.kr v3.8 — 네이버 블로그(yj_casefiles) RSS → index.html / llms.txt 자동 동기화.

- Python 3 표준 라이브러리만 사용합니다. (pip install 불필요)
- index.html 과 llms.txt 의 아래 마커 사이 내용만 다시 씁니다.
    <!-- BLOG_CASES_START -->
    ...자동 생성 영역...
    <!-- BLOG_CASES_END -->
- 변경이 있을 때만 파일을 씁니다. (불필요한 커밋·mtime 변경 방지)
- 네트워크 오류 · XML 파싱 오류 · 반영할 항목 0건이면 기존 파일을 건드리지 않고
  non-zero exit code 로 종료합니다.

사용 예:
    python3 scripts/sync_blog.py                 # 실제 RSS로 동기화
    python3 scripts/sync_blog.py --dry-run       # 파일을 쓰지 않고 변경 여부만 확인
    python3 scripts/sync_blog.py --rss-file sample.xml   # 로컬 RSS로 오프라인 테스트
"""

from __future__ import annotations

import argparse
import html
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterable

RSS_URL = "https://rss.blog.naver.com/yj_casefiles.xml"
BLOG_BASE = "https://blog.naver.com/yj_casefiles"

ROOT = Path(__file__).resolve().parent.parent
INDEX_HTML = ROOT / "index.html"
LLMS_TXT = ROOT / "llms.txt"

START_MARK = "<!-- BLOG_CASES_START -->"
END_MARK = "<!-- BLOG_CASES_END -->"

KST = timezone(timedelta(hours=9))

# ── 포함 기준 ────────────────────────────────────────────────
INCLUDE_CATEGORIES = {"의료형사", "의료법·행정", "의료민사", "병원자문", "칼럼"}
INCLUDE_TITLE_TOKENS = ("[의료판례", "[칼럼", "[실무")
# 사건번호 패턴: 2025도16747, 2022다219427, 2022구합12345, 2020헌마123, 2019가합123, 2018노123 등
CASE_NO_RE = re.compile(r"\d{4}(?:도|다|두|구합|헌마|헌바|가합|노)\d+")

# ── 제외 기준 (포함보다 우선) ────────────────────────────────
EXCLUDE_CATEGORIES = {"공지"}
EXCLUDE_TITLE_TOKENS = ("[공지]", "[안내]", "[후기]")

# 요약 길이: 1~2줄, 약 90~110자
SUMMARY_MAX = 110
SUMMARY_GOOD = 88
# 회차 번호: "[의료판례 9회차]" 등 (정렬 동률 시 역순 기준)
ROUND_RE = re.compile(r"(\d+)\s*회차")
LOGNORE_RE = re.compile(r"[?&]logNo=(\d+)")
PATH_NO_RE = re.compile(r"/(\d{6,})(?:[/?#]|$)")


class SyncError(Exception):
    """동기화를 중단해야 하는 오류."""


# ──────────────────────────────────────────────────────────────
# RSS 가져오기 · 파싱
# ──────────────────────────────────────────────────────────────

def fetch_rss_bytes(url: str, timeout: float = 30.0) -> bytes:
    """네이버 블로그 RSS를 내려받아 바이트로 반환한다."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; 0joongho-kr-sync/1.0; +https://0joongho.kr)",
            "Accept": "application/rss+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        status = getattr(resp, "status", 200)
        if status != 200:
            raise SyncError(f"RSS HTTP 응답 코드 {status}")
        data = resp.read()
    if not data.strip():
        raise SyncError("RSS 응답이 비어 있습니다.")
    return data


def parse_rss_items(data: bytes) -> list[ET.Element]:
    """RSS XML에서 <item> 목록을 꺼낸다."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise SyncError(f"RSS XML 파싱 오류: {exc}") from exc
    channel = root.find("channel")
    if channel is None:
        raise SyncError("RSS에 <channel> 요소가 없습니다.")
    return channel.findall("item")


def _text(item: ET.Element, tag: str) -> str:
    el = item.find(tag)
    if el is None or el.text is None:
        return ""
    return el.text.strip()


def parse_pubdate(value: str) -> datetime | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def extract_log_no(link: str, guid: str) -> str:
    """link/guid에서 logNo(포스트 번호)를 꺼낸다."""
    for value in (link, guid):
        m = LOGNORE_RE.search(value or "")
        if m:
            return m.group(1)
    for value in (guid, link):
        m = PATH_NO_RE.search(value or "")
        if m:
            return m.group(1)
    return ""


def extract_post_url(link: str, guid: str, log_no: str) -> str:
    """추적 파라미터가 붙지 않은 포스트 URL을 만든다."""
    for value in (guid, link):
        if value:
            base = value.split("?", 1)[0].split("#", 1)[0].strip()
            if base.startswith("https://") or base.startswith("http://"):
                return base
    if log_no:
        return f"{BLOG_BASE}/{log_no}"
    return ""


# ──────────────────────────────────────────────────────────────
# 선별 · 요약
# ──────────────────────────────────────────────────────────────

def should_include(title: str, category: str) -> bool:
    """제외 기준을 먼저 보고, 포함 기준에 하나라도 맞으면 True."""
    if category in EXCLUDE_CATEGORIES:
        return False
    if any(token in title for token in EXCLUDE_TITLE_TOKENS):
        return False
    if category in INCLUDE_CATEGORIES:
        return True
    if any(token in title for token in INCLUDE_TITLE_TOKENS):
        return True
    if CASE_NO_RE.search(title):
        return True
    return False


def clean_summary_text(raw: str) -> str:
    """RSS description에서 HTML 태그·엔티티·군더더기를 걷어낸다."""
    if not raw:
        return ""
    s = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1\s*>", " ", raw)
    s = re.sub(r"(?i)<br\s*/?>", " ", s)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = s.replace("\u00a0", " ")
    s = re.sub(r"\s+", " ", s).strip()
    # 네이버 RSS가 잘린 글 끝에 붙이는 "......." 제거
    s = re.sub(r"(?:\.{3,}|…{2,})\s*$", "", s).strip()
    # "바쁜 분들을 위한 핵심 3줄 요약" 머리말 제거
    s = re.sub(r"^바쁜\s*분들을\s*위한\s*핵심\s*(?:3줄\s*)?요약\s*", "", s)
    # 목록 번호·소제목 머리말 제거 ("1. 사건 개요 및 타임라인 ..." 등)
    s = re.sub(r"^\d+\s*[.)]\s*", "", s)
    s = re.sub(
        r"^(?:사건\s*개요\s*및\s*타임라인|사건\s*개요|핵심\s*(?:3줄\s*)?요약)\s*",
        "",
        s,
    )
    return s.strip()


def split_sentences(s: str) -> list[str]:
    """문장 부호 기준으로 나누되, '1.' '2026.' 같은 숫자 뒤 마침표는 제외한다."""
    parts: list[str] = []
    start = 0
    for m in re.finditer(r"[.?!]+(?=\s|$)", s):
        prev = s[m.start() - 1] if m.start() > 0 else ""
        if set(m.group()) == {"."} and prev.isdigit():
            continue
        parts.append(s[start:m.end()].strip())
        start = m.end()
    tail = s[start:].strip()
    if tail:
        parts.append(tail)
    return [p for p in parts if p]


def _cut_at_word(s: str, max_len: int) -> str:
    """max_len 안에서 단어 경계로 자르고 말줄임표를 붙인다."""
    s = s.rstrip()
    if len(s) <= max_len:
        return s
    cut = s[: max_len - 1]  # 말줄임표 한 글자 자리 확보
    idx = cut.rfind(" ")
    if idx >= int(len(cut) * 0.55):
        cut = cut[:idx]
    cut = cut.rstrip(" ,;:·-—")
    return cut + "…"


def make_summary(raw_description: str) -> str:
    """description을 1~2문장, 약 90~110자 요약으로 정리한다."""
    s = clean_summary_text(raw_description)
    if not s:
        return ""
    out = ""
    for sent in split_sentences(s):
        cand = f"{out} {sent}".strip() if out else sent
        if len(cand) <= SUMMARY_MAX:
            out = cand
            if len(out) >= SUMMARY_GOOD:
                break
            continue
        if not out:
            out = _cut_at_word(sent, SUMMARY_MAX)
        elif len(out) < SUMMARY_GOOD:
            out = _cut_at_word(cand, SUMMARY_MAX)
        break
    if not out:
        out = _cut_at_word(s, SUMMARY_MAX)
    return out


def collect_items(data: bytes) -> list[dict]:
    """RSS에서 항목을 선별·중복제거·정렬해 반환한다."""
    raw_items = parse_rss_items(data)
    by_key: dict[str, dict] = {}
    for item in raw_items:
        title = _text(item, "title")
        category_el = item.find("category")
        category = (category_el.text or "").strip() if category_el is not None else ""
        link = _text(item, "link")
        guid = _text(item, "guid")
        pubdate_raw = _text(item, "pubDate")
        description = _text(item, "description")

        if not title:
            continue
        if not should_include(title, category):
            continue

        log_no = extract_log_no(link, guid)
        url = extract_post_url(link, guid, log_no)
        if not url:
            continue
        key = log_no or url
        if key in by_key:
            # logNo 중복: 먼저 나온(최신) 항목을 유지
            continue

        dt = parse_pubdate(pubdate_raw)
        round_match = ROUND_RE.search(title)
        by_key[key] = {
            "log_no": log_no,
            "title": title,
            "category": category,
            "url": url,
            "pubdate": dt,
            "round": int(round_match.group(1)) if round_match else 0,
            "summary": make_summary(description),
        }

    items = list(by_key.values())
    # 발행일 최신순, 동률이면 회차 번호 역순. pubDate 없는 항목은 맨 뒤로.
    items.sort(
        key=lambda it: (
            it["pubdate"].timestamp() if it["pubdate"] else float("-inf"),
            it["round"],
        ),
        reverse=True,
    )
    return items


# ──────────────────────────────────────────────────────────────
# 렌더링 · 파일 갱신
# ──────────────────────────────────────────────────────────────

def _escape_text(value: str) -> str:
    # 요소 안 텍스트: 태그/& 만 처리 (작은따옴표는 그대로 두어 가독성 유지)
    return html.escape(value, quote=False)


def _escape_attr(value: str) -> str:
    return html.escape(value, quote=True)


def render_index_items(items: Iterable[dict]) -> str:
    """index.html 마커 내부 — 기존 .insight-item 카드와 동일한 마크업."""
    blocks: list[str] = []
    for it in items:
        dt: datetime = it["pubdate"] or datetime(1970, 1, 1, tzinfo=KST)
        date_txt = f"{dt.year}. {dt.month}. {dt.day}"
        blocks.append(
            f'<a class="insight-item" href="{_escape_attr(it["url"])}" target="_blank" rel="noopener">\n'
            f'  <div class="insight-meta"><span>{date_txt}</span>'
            f'<span class="cat">{_escape_text(it["category"])}</span></div>\n'
            f'  <div class="insight-main">\n'
            f'    <h3 class="serif">{_escape_text(it["title"])}</h3>\n'
            f'    <p>{_escape_text(it["summary"])}</p>\n'
            f'  </div>\n'
            f'  <span class="insight-arrow" aria-hidden="true">↗</span>\n'
            f'</a>'
        )
    return "\n".join(blocks)


def render_llms_items(items: Iterable[dict]) -> str:
    """llms.txt 마커 내부 — '- [YYYY-MM-DD | 카테고리] 제목 — URL' 목록."""
    lines: list[str] = []
    for it in items:
        dt: datetime = it["pubdate"] or datetime(1970, 1, 1, tzinfo=KST)
        lines.append(
            f'- [{dt.strftime("%Y-%m-%d")} | {it["category"]}] {it["title"]} — {it["url"]}'
        )
    return "\n".join(lines)


def update_marked_block(text: str, start_mark: str, end_mark: str, inner: str, label: str) -> str:
    """마커 사이 내용만 inner 로 교체한다. 마커가 없거나 중복이면 SyncError."""
    start = text.find(start_mark)
    if start == -1:
        raise SyncError(f"{label}: 시작 마커 {start_mark} 를 찾지 못했습니다.")
    if text.find(start_mark, start + len(start_mark)) != -1:
        raise SyncError(f"{label}: 시작 마커 {start_mark} 가 여러 개 있습니다.")
    end = text.find(end_mark, start + len(start_mark))
    if end == -1:
        raise SyncError(f"{label}: 종료 마커 {end_mark} 를 찾지 못했습니다.")

    line_start = text.rfind("\n", 0, start) + 1
    indent = text[line_start:start]
    if indent.strip():
        indent = ""  # 마커 앞에 다른 내용이 붙어 있으면 들여쓰기를 강제하지 않는다

    if inner:
        inner_indented = "\n".join(
            (indent + line) if line else line for line in inner.split("\n")
        )
        replacement = "\n" + inner_indented + "\n" + indent
    else:
        replacement = "\n" + indent
    return text[: start + len(start_mark)] + replacement + text[end:]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _write(path: Path, text: str) -> None:
    with path.open("w", encoding="utf-8", newline="\n") as fp:
        fp.write(text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="네이버 블로그 RSS를 0joongho.kr index.html·llms.txt에 동기화합니다."
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="파일을 쓰지 않고 변경 여부만 확인합니다.",
    )
    parser.add_argument(
        "--rss-file",
        metavar="PATH",
        help="네트워크 대신 로컬 RSS XML 파일을 읽어 테스트합니다.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="RSS 다운로드 제한 시간(초). 기본 30.",
    )
    args = parser.parse_args(argv)

    # 1) RSS 읽기
    try:
        if args.rss_file:
            data = Path(args.rss_file).read_bytes()
        else:
            data = fetch_rss_bytes(RSS_URL, timeout=args.timeout)
    except Exception as exc:  # noqa: BLE001 - 어떤 네트워크 오류든 안전 종료
        print(f"[sync-blog] RSS를 불러오지 못했습니다: {exc}", file=sys.stderr)
        print("[sync-blog] 기존 파일은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    # 2) 선별
    try:
        items = collect_items(data)
    except SyncError as exc:
        print(f"[sync-blog] {exc}", file=sys.stderr)
        print("[sync-blog] 기존 파일은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    print(f"[sync-blog] 반영 대상 {len(items)}건")
    for it in items:
        stamp = it["pubdate"].strftime("%Y-%m-%d") if it["pubdate"] else "----------"
        print(f"  - {stamp} [{it['category']}] {it['title']}")
    if not items:
        print("[sync-blog] 반영할 항목이 0건입니다. 기존 파일은 수정하지 않았습니다.", file=sys.stderr)
        return 2

    # 3) 새 내용을 메모리에서 모두 만든 뒤 (마커 검증 포함)에만 파일 쓰기
    try:
        index_text = _read(INDEX_HTML)
        llms_text = _read(LLMS_TXT)
        new_index = update_marked_block(
            index_text, START_MARK, END_MARK, render_index_items(items), INDEX_HTML.name
        )
        new_llms = update_marked_block(
            llms_text, START_MARK, END_MARK, render_llms_items(items), LLMS_TXT.name
        )
    except SyncError as exc:
        print(f"[sync-blog] {exc}", file=sys.stderr)
        print("[sync-blog] 기존 파일은 수정하지 않았습니다.", file=sys.stderr)
        return 1

    changed: list[str] = []
    for path, old_text, new_text in (
        (INDEX_HTML, index_text, new_index),
        (LLMS_TXT, llms_text, new_llms),
    ):
        if new_text != old_text:
            changed.append(path.name)
            if not args.dry_run:
                _write(path, new_text)

    if changed:
        if args.dry_run:
            print(f"[sync-blog] 변경 예정: {', '.join(changed)} (--dry-run: 쓰지 않음)")
        else:
            print(f"[sync-blog] 반영 완료: {', '.join(changed)}")
    else:
        print("[sync-blog] 변경 사항 없음 — 파일을 쓰지 않았습니다.")

    if args.dry_run:
        print("[sync-blog] --dry-run 모드로 종료합니다.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
