#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""0joongho.kr — IndexNow(네이버 서치어드바이저) 색인 알림 핑 전송.

- Python 3 표준 라이브러리만 사용합니다. (pip install 불필요)
- sitemap.xml 의 모든 <loc> URL(또는 --urls 로 지정한 URL)을 모아
  네이버 서치어드바이저 IndexNow 엔드포인트
  https://searchadvisor.naver.com/indexnow 로 JSON POST 전송합니다.
- 네이버 엔드포인트가 네트워크 오류 · 비정상 응답으로 실패하면
  공식 글로벌 엔드포인트 https://api.indexnow.org/indexnow 로 한 번 더 시도합니다.
- HTTP 200(Success) 또는 202(Accepted)를 받으면 성공(exit 0)으로 봅니다.
  ※ IndexNow 는 "페이지가 바뀌었다"고 빨리 알리는 프로토콜이며 색인을 보장하지 않습니다.
- 전송 전에 저장소 루트의 키 파일({KEY}.txt) 내용이 KEY 와 같은지 확인합니다.

사용 예:
    python3 scripts/ping_indexnow.py                        # sitemap.xml 전체 URL
    python3 scripts/ping_indexnow.py --urls /opening        # 특정 URL 하나 (사이트 상대경로 가능)
    python3 scripts/ping_indexnow.py --urls /opening https://0joongho.kr/
    python3 scripts/ping_indexnow.py --urls /opening,/mso   # 쉼표로 여러 개
    python3 scripts/ping_indexnow.py --dry-run              # 전송 없이 payload 만 확인
    python3 scripts/ping_indexnow.py --endpoint global      # 글로벌 엔드포인트만 사용
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

SITE = "https://0joongho.kr"
HOST = "0joongho.kr"

# IndexNow 키 (32자 hex). 키를 바꿀 때는 저장소 루트의 {KEY}.txt 파일 이름·내용도 함께 바꾼다.
KEY = "410ff494376b754cb32611f6434492c7"
KEY_FILE_NAME = f"{KEY}.txt"
KEY_LOCATION = f"{SITE}/{KEY_FILE_NAME}"

NAVER_ENDPOINT = "https://searchadvisor.naver.com/indexnow"
GLOBAL_ENDPOINT = "https://api.indexnow.org/indexnow"

# 한 번의 POST 에 담을 수 있는 URL 수 (IndexNow 규격)
MAX_URLS_PER_REQUEST = 10000
SUCCESS_CODES = (200, 202)

USER_AGENT = "0joongho-kr-indexnow-ping/1.0 (+https://0joongho.kr)"
TIMEOUT_DEFAULT = 20.0


class PingError(Exception):
    """사용자에게 그대로 보여 줄 오류."""


def read_sitemap_urls(path: Path) -> list[str]:
    """sitemap.xml 에서 <loc> URL 을 나오는 순서대로(중복 제거) 읽는다."""
    try:
        root = ET.parse(path).getroot()
    except FileNotFoundError:
        raise PingError(f"sitemap.xml 이 없습니다: {path}")
    except (OSError, ET.ParseError) as exc:
        raise PingError(f"sitemap.xml 을 읽지 못했습니다: {path} ({exc})")

    urls: list[str] = []
    for el in root.iter():
        # 네임스페이스({...}loc)를 떼어 내고 태그 이름만 비교
        if el.tag.rsplit("}", 1)[-1] == "loc" and el.text and el.text.strip():
            urls.append(el.text.strip())
    return dedupe(urls)


def normalize_url(raw: str) -> str:
    """상대경로(/opening)를 사이트 주소로 펼치고, 이 사이트의 URL 인지 확인한다."""
    value = raw.strip()
    if not value:
        raise PingError("빈 URL 이 있습니다.")
    if value.startswith("/"):
        value = SITE + value
    elif "://" not in value:
        value = f"{SITE}/{value}"

    parts = urllib.parse.urlsplit(value)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise PingError(f"URL 형식이 아닙니다: {raw}")
    if parts.netloc.lower() not in (HOST, f"www.{HOST}"):
        raise PingError(f"{HOST} 의 URL 이 아닙니다: {value}")
    if parts.fragment:
        # #fragment 는 서버로 보내지 않는다 (RFC 3986)
        value = urllib.parse.urlunsplit(
            (parts.scheme, parts.netloc, parts.path, parts.query, "")
        )
    return value


def dedupe(items: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def check_key_file() -> None:
    """저장소 루트의 키 파일이 KEY 와 같은 내용인지 확인한다."""
    path = ROOT / KEY_FILE_NAME
    if not path.is_file():
        raise PingError(
            f"키 파일이 없습니다: {KEY_FILE_NAME} — 저장소 루트에 {KEY} 한 줄로 두어야 합니다."
        )
    content = path.read_text(encoding="utf-8").strip()
    if content != KEY:
        raise PingError(f"키 파일 내용이 KEY 와 다릅니다: {KEY_FILE_NAME}")


def post_json(endpoint: str, payload: dict, timeout: float) -> tuple[int | None, str, str | None]:
    """JSON POST 전송. (HTTP 상태코드 또는 None, 응답 본문, 네트워크 오류 메시지) 를 돌려준다."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            body = res.read().decode("utf-8", "replace").strip()
            return res.status, body, None
    except urllib.error.HTTPError as exc:
        # 400/403/422/429/500 등 — 본문에 사유가 들어 있을 수 있어 함께 읽는다.
        try:
            body = exc.read().decode("utf-8", "replace").strip()
        except Exception:
            body = ""
        return exc.code, body, None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, "", str(exc)


def chunked(items: list[str], size: int) -> list[list[str]]:
    return [items[i : i + size] for i in range(0, len(items), size)]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="0joongho.kr IndexNow 핑 전송 (네이버 서치어드바이저 → 실패 시 글로벌)"
    )
    parser.add_argument(
        "--urls",
        nargs="+",
        metavar="URL",
        help="특정 URL 만 전송 (상대경로 /opening 또는 전체 URL, 쉼표 구분도 허용). "
        "생략하면 sitemap.xml 의 모든 <loc> URL 을 보낸다.",
    )
    parser.add_argument(
        "--sitemap",
        default="sitemap.xml",
        help="sitemap.xml 경로 (기본: 저장소 루트의 sitemap.xml)",
    )
    parser.add_argument(
        "--endpoint",
        choices=("naver", "global"),
        default="naver",
        help="보낼 엔드포인트. naver(기본)는 네이버 → 실패 시 글로벌 재시도, global 은 글로벌만.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=TIMEOUT_DEFAULT,
        help=f"요청 타임아웃 초 (기본 {TIMEOUT_DEFAULT:g})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="전송하지 않고 대상 URL 과 payload 만 출력",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    # 1) 키 파일 확인 + 대상 URL 준비
    try:
        check_key_file()
        if args.urls:
            raw: list[str] = []
            for item in args.urls:
                raw.extend(part for part in item.split(",") if part.strip())
            urls = dedupe([normalize_url(u) for u in raw])
        else:
            sitemap_path = Path(args.sitemap)
            if not sitemap_path.is_absolute():
                sitemap_path = ROOT / sitemap_path
            urls = dedupe([normalize_url(u) for u in read_sitemap_urls(sitemap_path)])
    except PingError as exc:
        print(f"[indexnow] {exc}", file=sys.stderr)
        return 2

    if not urls:
        print("[indexnow] 전송할 URL 이 없습니다.", file=sys.stderr)
        return 2

    print(f"[indexnow] 대상 URL {len(urls)}개")
    for i, url in enumerate(urls, 1):
        print(f"  {i:>2}. {url}")
    print(f"[indexnow] host={HOST}")
    print(f"[indexnow] key={KEY}")
    print(f"[indexnow] keyLocation={KEY_LOCATION}")

    chunks = chunked(urls, MAX_URLS_PER_REQUEST)

    if args.dry_run:
        for chunk in chunks:
            payload = {
                "host": HOST,
                "key": KEY,
                "keyLocation": KEY_LOCATION,
                "urlList": chunk,
            }
            print("[indexnow] --dry-run: 전송할 payload")
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        print("[indexnow] --dry-run 모드로 종료합니다. 전송하지 않았습니다.")
        return 0

    endpoints = [GLOBAL_ENDPOINT] if args.endpoint == "global" else [NAVER_ENDPOINT, GLOBAL_ENDPOINT]

    failures: list[str] = []
    ok_chunks = 0
    for ci, chunk in enumerate(chunks, 1):
        payload = {
            "host": HOST,
            "key": KEY,
            "keyLocation": KEY_LOCATION,
            "urlList": chunk,
        }
        chunk_ok = False
        for ei, endpoint in enumerate(endpoints):
            if ei > 0:
                print(f"[indexnow] 이전 엔드포인트 실패 — 다음 엔드포인트로 재시도: {endpoint}")
            print(f"[indexnow] POST {endpoint} (URL {len(chunk)}개)")
            status, body, error = post_json(endpoint, payload, args.timeout)
            if error is not None:
                print(f"[indexnow]   응답 없음: {error}")
                failures.append(f"{endpoint}: {error}")
                continue
            print(f"[indexnow]   HTTP {status}")
            print(f"[indexnow]   응답 본문: {body if body else '(빈 본문)'}")
            if status in SUCCESS_CODES:
                print(f"[indexnow]   성공 — {len(chunk)}개 URL 전송 완료 ({endpoint})")
                chunk_ok = True
                break
            failures.append(f"{endpoint}: HTTP {status} {body}".strip())
        if chunk_ok:
            ok_chunks += 1

    if ok_chunks == len(chunks):
        print(f"[indexnow] 완료: {len(urls)}개 URL 을 {ok_chunks}회 요청으로 전송했습니다.")
        return 0

    print(f"[indexnow] 실패: {len(chunks) - ok_chunks}/{len(chunks)} 요청이 전송되지 않았습니다.", file=sys.stderr)
    for line in failures:
        print(f"[indexnow]   - {line}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
