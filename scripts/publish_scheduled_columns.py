#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0joongho.kr 예약 칼럼 자동 공개 스크립트.

scheduled-columns/schedule.json 에서 발행일(publishDate, Asia/Seoul)이 오늘 이하이고
아직 공개되지 않은(published != true) 칼럼을 columns/ 로 옮기고,
index.html(칼럼 목록·ItemList JSON-LD), sitemap.xml, llms.txt 에 반영한다.

- Python 3 표준 라이브러리만 사용합니다.
- 변경이 없으면 아무 파일도 쓰지 않고 정상 종료(exit 0)합니다.
- --dry-run : 저장소를 임시 복사본에서 똑같이 실행하고 검증한 뒤 결과만 출력합니다.
- --date YYYY-MM-DD : 기준일을 수동 지정(테스트용).

사용 예:
    python3 scripts/publish_scheduled_columns.py
    python3 scripts/publish_scheduled_columns.py --dry-run --date 2027-01-05
    python3 scripts/publish_scheduled_columns.py --dry-run --date 2027-02-06 --verbose
"""

from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
SITE = "https://0joongho.kr"

INDEX_START = "<!-- SCHEDULED_COLUMNS_START -->"
INDEX_END = "<!-- SCHEDULED_COLUMNS_END -->"
LLMS_HEADING = "## 법률 칼럼 · 실무 해설 (COLUMNS)"


class PublishError(Exception):
    pass


def log(msg: str) -> None:
    print(msg, flush=True)


def today_kst() -> str:
    return datetime.now(KST).date().isoformat()


def fmt_card_date(iso: str) -> str:
    y, m, d = iso.split("-")
    return f"{int(y)}. {int(m)}. {int(d)}"


def read_schedule(root: Path) -> dict:
    path = root / "scheduled-columns" / "schedule.json"
    if not path.exists():
        raise PublishError("scheduled-columns/schedule.json 이 없습니다.")
    return json.loads(path.read_text(encoding="utf-8"))


def write_schedule(root: Path, data: dict) -> None:
    path = root / "scheduled-columns" / "schedule.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def all_slugs(schedule: dict) -> set[str]:
    return {e["slug"] for e in schedule["entries"]}


def published_entries(schedule: dict) -> list[dict]:
    """공개된 예약 칼럼 — 최신 발행일이 먼저 오도록."""
    items = [e for e in schedule["entries"] if e.get("published") is True]
    items.sort(key=lambda e: (e["publishDate"], e.get("order", 0)), reverse=True)
    return items


def due_entries(schedule: dict, today: str) -> list[dict]:
    items = [
        e
        for e in schedule["entries"]
        if not e.get("published") and e["publishDate"] <= today
    ]
    items.sort(key=lambda e: (e["publishDate"], e.get("order", 0)))
    return items


# ── 1. scheduled-columns → columns 이동 + robots meta 교체 ────────────────────
def publish_pages(root: Path, due: list[dict], today: str) -> list[str]:
    actions = []
    for e in due:
        src = root / "scheduled-columns" / f"{e['slug']}.html"
        dst = root / "columns" / f"{e['slug']}.html"
        if src.exists():
            page = src.read_text(encoding="utf-8")
            if '<meta name="robots" content="noindex,nofollow">' not in page:
                raise PublishError(f"{src} 에 noindex robots 메타가 없습니다.")
            page = page.replace(
                '<meta name="robots" content="noindex,nofollow">',
                '<meta name="robots" content="index, follow">',
                1,
            )
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(page, encoding="utf-8")
            src.unlink()
            actions.append(f"이동 columns/{e['slug']}.html (robots → index, follow)")
        elif dst.exists():
            page = dst.read_text(encoding="utf-8")
            if '<meta name="robots" content="noindex,nofollow">' in page:
                page = page.replace(
                    '<meta name="robots" content="noindex,nofollow">',
                    '<meta name="robots" content="index, follow">',
                    1,
                )
                dst.write_text(page, encoding="utf-8")
            actions.append(f"기존 파일 사용 columns/{e['slug']}.html")
        else:
            raise PublishError(
                f"공개 대상 파일이 없습니다: scheduled-columns/{e['slug']}.html"
            )
        e["published"] = True
        e["publishedAt"] = today
    return actions


# ── 2. index.html : 칼럼 목록 + ItemList JSON-LD ─────────────────────────────
def index_card(e: dict) -> str:
    return (
        f'        <a class="insight-item" href="columns/{e["slug"]}.html">\n'
        f'          <div class="insight-meta"><span>{fmt_card_date(e["publishDate"])}</span><span class="cat">{html.escape(e["category"])}</span></div>\n'
        f'          <div class="insight-main">\n'
        f'            <h3 class="serif">{html.escape(e["title"])}</h3>\n'
        f'            <p>{html.escape(e["summary"])}</p>\n'
        f'          </div>\n'
        f'          <span class="insight-arrow" aria-hidden="true">↗</span>\n'
        f'        </a>\n'
    )


JSONLD_BLOCK_RE = re.compile(
    r'("@id":\s*"https://0joongho\.kr/#columns",\s*"name":\s*"[^"]*",\s*"itemListElement":\s*\[)(.*?)(\n\s*\])',
    re.S,
)
ITEM_RE = re.compile(
    r'\{\s*"@type":\s*"ListItem",\s*"position":\s*(\d+),\s*"url":\s*"([^"]+)",\s*"name":\s*"(.*?)"\s*\}'
)


def jstr(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def update_index(root: Path, schedule: dict) -> None:
    path = root / "index.html"
    text = path.read_text(encoding="utf-8")

    if text.count(INDEX_START) != 1 or text.count(INDEX_END) != 1:
        raise PublishError("index.html 에 SCHEDULED_COLUMNS_START/END 마커가 정확히 1쌍 있어야 합니다.")

    pub = published_entries(schedule)
    # (a) 칼럼 목록 카드
    block = "\n".join(index_card(e).rstrip("\n") for e in pub)
    if block:
        inner = "\n" + block + "\n        "
    else:
        inner = "\n        "
    new_block = f"{INDEX_START}{inner}{INDEX_END}"
    text = re.sub(
        re.escape(INDEX_START) + r".*?" + re.escape(INDEX_END),
        lambda _m: new_block,
        text,
        count=1,
        flags=re.S,
    )

    # (b) ItemList JSON-LD
    m = JSONLD_BLOCK_RE.search(text)
    if not m:
        raise PublishError("index.html 에서 칼럼 ItemList JSON-LD 블록을 찾지 못했습니다.")
    body = m.group(2)
    existing = []
    for im in ITEM_RE.finditer(body):
        existing.append({"url": im.group(2), "name": im.group(3)})
    if not existing:
        raise PublishError("index.html ItemList 에서 기존 항목을 읽지 못했습니다.")
    slugs = all_slugs(schedule)
    # 정적 항목 판별: 예약 칼럼 URL(10편 slug)이 아닌 것
    static_items = []
    for it in existing:
        mm = re.match(r"^https://0joongho\.kr/columns/([^/]+)\.html$", it["url"])
        if mm and mm.group(1) in slugs:
            continue
        static_items.append(it)
    new_items = [
        {"url": f"{SITE}/columns/{e['slug']}.html", "name": e["title"]} for e in pub
    ] + static_items
    lines = []
    for pos, it in enumerate(new_items, 1):
        lines.append(
            f'        {{ "@type": "ListItem", "position": {pos}, "url": {jstr(it["url"])}, "name": {jstr(it["name"])} }}'
        )
    # 쉼표: 마지막 항목 제외
    body_lines = [ln + ("," if i < len(lines) - 1 else "") for i, ln in enumerate(lines)]
    new_inner = "\n" + "\n".join(body_lines)
    text = text[: m.start(2)] + new_inner + text[m.end(2):]

    path.write_text(text, encoding="utf-8")


# ── 3. sitemap.xml ────────────────────────────────────────────────────────────
def update_sitemap(root: Path, schedule: dict) -> None:
    path = root / "sitemap.xml"
    text = path.read_text(encoding="utf-8")
    pub = published_entries(schedule)
    for e in sorted(pub, key=lambda x: (x["publishDate"], x.get("order", 0))):
        loc = f"{SITE}/columns/{e['slug']}.html"
        if loc in text:
            continue
        entry = (
            "  <url>\n"
            f"    <loc>{loc}</loc>\n"
            f"    <lastmod>{e['publishDate']}</lastmod>\n"
            "    <changefreq>monthly</changefreq>\n"
            "    <priority>0.8</priority>\n"
            "  </url>\n"
        )
        if "</urlset>" not in text:
            raise PublishError("sitemap.xml 에 </urlset> 이 없습니다.")
        text = text.replace("</urlset>", entry + "</urlset>", 1)

    if pub:
        latest = max(e["publishDate"] for e in pub)
        home_re = re.compile(r"(<loc>https://0joongho\.kr/</loc>\s*<lastmod>)(\d{4}-\d{2}-\d{2})(</lastmod>)")
        hm = home_re.search(text)
        if hm and hm.group(2) < latest:
            text = text[: hm.start(2)] + latest + text[hm.end(2):]
    path.write_text(text, encoding="utf-8")


# ── 4. llms.txt ───────────────────────────────────────────────────────────────
def update_llms(root: Path, schedule: dict) -> None:
    path = root / "llms.txt"
    text = path.read_text(encoding="utf-8")
    if LLMS_HEADING not in text:
        raise PublishError("llms.txt 에 칼럼 섹션 제목이 없습니다.")

    head_idx = text.index(LLMS_HEADING) + len(LLMS_HEADING)
    nxt = text.find("\n## ", head_idx)
    sec_end = nxt if nxt != -1 else len(text)
    section = text[head_idx:sec_end]

    slugs = all_slugs(schedule)
    # 예약 칼럼 줄은 모두 제거한 뒤 공개된 것만 최신순으로 다시 넣는다.
    kept_lines = []
    for line in section.split("\n"):
        mm = re.search(r"\(https://0joongho\.kr/columns/([^/)]+)\.html\)", line)
        if line.startswith("- [") and mm and mm.group(1) in slugs:
            continue
        kept_lines.append(line)
    section = "\n".join(kept_lines)

    pub = published_entries(schedule)
    if pub:
        new_lines = "\n".join(
            f"- [{e['title']}]({SITE}/columns/{e['slug']}.html): {e['llmsSummary']}" for e in pub
        )
        # 제목 줄 바로 다음(기존 첫 항목 앞)에 삽입
        if section.startswith("\n"):
            section = "\n" + new_lines + "\n" + section[1:].lstrip("\n")
        else:
            section = "\n" + new_lines + "\n" + section
        if not section.endswith("\n") and nxt != -1:
            section += "\n"
    text = text[:head_idx] + section + text[sec_end:]
    path.write_text(text, encoding="utf-8")


# ── 검증 ──────────────────────────────────────────────────────────────────────
def validate(root: Path, schedule: dict) -> dict:
    checks = {"pages": 0, "index_cards": 0, "jsonld_items": 0, "sitemap_urls": 0, "llms_lines": 0}
    pub = published_entries(schedule)
    pub_slugs = {e["slug"] for e in pub}
    slugs = all_slugs(schedule)

    # pages
    for e in schedule["entries"]:
        slug = e["slug"]
        dst = root / "columns" / f"{slug}.html"
        src = root / "scheduled-columns" / f"{slug}.html"
        if e.get("published"):
            if not dst.exists():
                raise PublishError(f"검증 실패: {dst} 없음")
            page = dst.read_text(encoding="utf-8")
            if '<meta name="robots" content="index, follow">' not in page:
                raise PublishError(f"검증 실패: {dst} robots 메타")
            for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
                json.loads(m.group(1))
            checks["pages"] += 1
        else:
            if not src.exists():
                raise PublishError(f"검증 실패: {src} 없음")
            page = src.read_text(encoding="utf-8")
            if '<meta name="robots" content="noindex,nofollow">' not in page:
                raise PublishError(f"검증 실패: {src} robots 메타")
            if dst.exists():
                raise PublishError(f"검증 실패: 미공개 칼럼이 columns/ 에 있음: {dst}")

    # index.html
    idx = (root / "index.html").read_text(encoding="utf-8")
    block = idx[idx.index(INDEX_START) + len(INDEX_START): idx.index(INDEX_END)]
    for e in pub:
        if f'href="columns/{e["slug"]}.html"' not in block:
            raise PublishError(f"검증 실패: index.html 카드 없음 {e['slug']}")
    for slug in slugs - pub_slugs:
        if slug in idx:
            raise PublishError(f"검증 실패: index.html 에 미공개 칼럼 언급 {slug}")
    checks["index_cards"] = block.count('class="insight-item"')
    # JSON-LD blocks in index.html
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', idx, re.S):
        json.loads(m.group(1))
    jl = JSONLD_BLOCK_RE.search(idx)
    if not jl:
        raise PublishError("검증 실패: index.html ItemList 없음")
    items = ITEM_RE.findall(jl.group(2))
    positions = [int(p) for p, _u, _n in items]
    if positions != list(range(1, len(positions) + 1)):
        raise PublishError(f"검증 실패: ItemList position 순번 오류 {positions}")
    urls = [u for _p, u, _n in items]
    for e in pub:
        if f"{SITE}/columns/{e['slug']}.html" not in urls:
            raise PublishError(f"검증 실패: ItemList 누락 {e['slug']}")
    for slug in slugs - pub_slugs:
        if any(slug in u for u in urls):
            raise PublishError(f"검증 실패: ItemList 에 미공개 칼럼 {slug}")
    checks["jsonld_items"] = len(items)

    # sitemap
    sm = (root / "sitemap.xml").read_text(encoding="utf-8")
    tree = ET.fromstring(sm)
    ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = [el.text for el in tree.findall("s:url/s:loc", ns)]
    for e in pub:
        if f"{SITE}/columns/{e['slug']}.html" not in locs:
            raise PublishError(f"검증 실패: sitemap 누락 {e['slug']}")
    for slug in slugs - pub_slugs:
        if any(slug in (l or "") for l in locs):
            raise PublishError(f"검증 실패: sitemap 에 미공개 칼럼 {slug}")
    checks["sitemap_urls"] = len(locs)

    # llms
    llms = (root / "llms.txt").read_text(encoding="utf-8")
    for e in pub:
        if f"({SITE}/columns/{e['slug']}.html)" not in llms:
            raise PublishError(f"검증 실패: llms.txt 누락 {e['slug']}")
    for slug in slugs - pub_slugs:
        if slug in llms:
            raise PublishError(f"검증 실패: llms.txt 에 미공개 칼럼 {slug}")
    checks["llms_lines"] = sum(
        1 for l in llms.split("\n") if l.startswith("- [") and any(f"/columns/{s}.html)" in l for s in pub_slugs)
    )
    return checks


def apply_publish(root: Path, today: str) -> tuple[dict, list[str], list[dict]]:
    schedule = read_schedule(root)
    due = due_entries(schedule, today)
    if not due:
        return schedule, [], []
    actions = publish_pages(root, due, today)
    update_index(root, schedule)
    update_sitemap(root, schedule)
    update_llms(root, schedule)
    write_schedule(root, schedule)
    return schedule, actions, due


def run(root: Path, today: str, dry_run: bool, verbose: bool) -> int:
    if dry_run:
        with tempfile.TemporaryDirectory(prefix="publish-scheduled-") as tmp:
            copy_root = Path(tmp) / "repo"
            shutil.copytree(root, copy_root, ignore=shutil.ignore_patterns(".git"))
            schedule, actions, due = apply_publish(copy_root, today)
            if not due:
                log(f"[dry-run] {today}: 공개 대상 없음 (no-op)")
                return 0
            log(f"[dry-run] {today}: {len(due)}편 공개 시뮬레이션 (실제 저장소는 변경하지 않음)")
            for a in actions:
                log("  - " + a)
            checks = validate(copy_root, schedule)
            log(
                "[dry-run] 검증 통과 — "
                f"공개 페이지 {checks['pages']} / index 카드 {checks['index_cards']} / "
                f"ItemList {checks['jsonld_items']} / sitemap URL {checks['sitemap_urls']} / "
                f"llms 칼럼 줄 {checks['llms_lines']}"
            )
            if verbose:
                print("---- index.html SCHEDULED block ----")
                idx = (copy_root / "index.html").read_text(encoding="utf-8")
                print(idx[idx.index(INDEX_START): idx.index(INDEX_END) + len(INDEX_END)])
                print("---- sitemap tail ----")
                sm = (copy_root / "sitemap.xml").read_text(encoding="utf-8")
                print(sm[-1600:])
            return 0

    schedule, actions, due = apply_publish(root, today)
    if not due:
        log(f"[{today}] 공개 대상 없음 — 변경 사항 없음 (no-op)")
        return 0
    log(f"[{today}] {len(due)}편 공개 완료")
    for a in actions:
        log("  - " + a)
    checks = validate(root, schedule)
    log(
        "[검증 통과] "
        f"공개 페이지 {checks['pages']} / index 카드 {checks['index_cards']} / "
        f"ItemList {checks['jsonld_items']} / sitemap URL {checks['sitemap_urls']} / "
        f"llms 칼럼 줄 {checks['llms_lines']}"
    )
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="0joongho.kr 예약 칼럼 자동 공개")
    ap.add_argument("--dry-run", action="store_true", help="저장소를 바꾸지 않고 시뮬레이션")
    ap.add_argument("--date", default="", help="기준일 YYYY-MM-DD (Asia/Seoul). 기본: 오늘")
    ap.add_argument("--root", default="", help="저장소 루트 경로. 기본: 이 스크립트의 상위 폴더")
    ap.add_argument("--verbose", action="store_true", help="dry-run 시 생성 결과 일부 출력")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve() if args.root else Path(__file__).resolve().parent.parent
    today = args.date.strip() or today_kst()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", today):
        print(f"날짜 형식이 잘못되었습니다: {today} (YYYY-MM-DD)", file=sys.stderr)
        return 2
    try:
        datetime.strptime(today, "%Y-%m-%d")
    except ValueError:
        print(f"존재하지 않는 날짜입니다: {today}", file=sys.stderr)
        return 2

    try:
        return run(root, today, args.dry_run, args.verbose)
    except PublishError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
