# 0joongho.kr v3.8 — GitHub 자동 연동 가이드 (5분 세팅)

네이버 블로그 「케이스파일: 판결로 읽는 의료」(`yj_casefiles`)에 새 글을 올리면,
GitHub Actions가 하루 두 번(한국시간 **09:00 / 18:00**) RSS를 읽어
`index.html`의 「블로그 연재」 목록과 `llms.txt` 목록을 자동으로 갱신합니다.
GitHub에 푸시되면 Netlify가 연결된 사이트를 자동으로 다시 배포합니다.

```
네이버 블로그 새 글 ──▶ RSS (rss.blog.naver.com/yj_casefiles.xml)
                              │
                    GitHub Actions (매일 09:00·18:00 KST)
                              │  scripts/sync_blog.py 실행
                              ▼
              index.html · llms.txt  (마커 안쪽만 갱신)
                              │  변경 있을 때만 커밋·푸시
                              ▼
                       Netlify 자동 재배포
```

---

## 1. 5분 세팅 — GitHub 저장소 만들기 → 파일 올리기 → Netlify 연결

### STEP 1. GitHub 저장소 만들기 (약 1분)

1. <https://github.com/new> 접속 (로그인).
2. **Repository name** 에 원하는 이름 입력 (예: `0joongho-kr`).
   - 공개(**Public**)·비공개(**Private**) 모두 가능합니다. (Netlify 연결에는 둘 다 됩니다.)
3. 나머지는 기본값 그대로 두고 **Create repository** 클릭.
   - README, .gitignore, license 는 **추가하지 마세요** (이미 들어 있는 파일과 충돌 방지).

### STEP 2. v3.8 파일 올리기 (약 1분)

1. `0joongho-kr-site-v3.8.zip` 압축을 풉니다.
2. GitHub 저장소 화면에서 **Add file → Upload files** 를 클릭합니다.
3. 압축을 푼 폴더 **안의 내용물 전부**를 드래그해 끌어다 놓습니다.
   - 꼭 함께 올라가야 하는 것: `index.html`, `llms.txt`, `robots.txt`, `sitemap.xml`,
     `_headers`, `netlify.toml`, `README-AUTO-SYNC.md`,
     `images/`(4장), `columns/`(6편), `scripts/sync_blog.py`,
     `.github/workflows/sync-blog.yml`
   - 폴더 구조(`images/`, `columns/`, `scripts/`, `.github/`)는 그대로 유지해야 합니다.
4. 아래 **Commit changes** 를 눌러 저장합니다.
   - 커밋 메시지는 예: `0joongho.kr v3.8 업로드`.

> **`.github` 폴더가 안 보일 때(웹 업로드에서 숨김 폴더가 빠지는 경우)**
> 1) 파일 이름을 정확히 `.github/workflows/sync-blog.yml` 로 해서
>    **Add file → Create new file** 로 새 파일을 만들고,  
>    압축을 푼 `sync-blog.yml` 내용을 그대로 붙여넣고 커밋하면 됩니다.
> 2) 또는 **GitHub Desktop** 앱에 저장소를 추가한 뒤 폴더를 통째로 복사해 커밋해도 됩니다.
>
> 저장소 첫 화면에 `.github/workflows/sync-blog.yml` 이 보이면 성공입니다.

### STEP 3. Actions에 쓰기 권한 주기 (약 30초)

1. 저장소 상단 **Settings → Actions → General** 로 이동.
2. 아래쪽 **Workflow permissions** 에서
   **Read and write permissions** 를 선택하고 **Save**.
   - 이 워크플로는 `contents: write` 권한으로 `chore: sync naver blog cases` 커밋을 푸시합니다.
   - 여기서 권한이 읽기 전용이면 푸시 단계에서 실패합니다.

### STEP 4. 첫 수동 실행으로 확인 (약 30초)

1. 저장소 상단 **Actions** 탭 → 왼쪽에서 **Sync Naver blog cases** 클릭.
2. **Run workflow** 버튼 → 초록색 **Run workflow** 클릭.
3. 1분 안에 실행이 끝나면 **Commits** 에서
   `chore: sync naver blog cases` 커밋이 생겼는지 확인합니다.
   - 바로는 바뀐 것이 없을 수 있습니다(방금 업로드한 파일에 이미 최신 9건이 들어 있으므로
     "변경 사항 없음"으로 정상 종료됩니다).

### STEP 5. Netlify 연결 (`Link site to Git`) (약 1분)

**아직 Netlify 사이트가 없을 때**

1. <https://app.netlify.com> 로그인 → **Add new site → Import an existing project**.
2. **Deploy with GitHub** → 저장소 접근 허용 → 방금 만든 저장소 선택.
3. 설정 화면에서:
   - **Build command**: 비워 둠
   - **Publish directory**: `.` (저장소 루트)
   - (`netlify.toml`에 `publish = "."` 가 들어 있어 자동으로 채워지거나 그대로 배포됩니다.)
4. **Deploy site** 클릭 → 주소가 열리면 완료.

**이미 Netlify 사이트(수동 업로드 배포)가 있을 때**

1. 해당 사이트 → **Site configuration → Build & deploy → Continuous deployment**.
2. **Link site to Git** (또는 **Link repository**) → GitHub → 저장소 선택 → 브랜치 `main`.
3. **Build command** 비움, **Publish directory** `.` 확인 후 저장.
4. **Deploys → Trigger deploy → Deploy site** 로 한 번 배포하면 이후부터는
   GitHub 푸시 때마다 자동 재배포됩니다.

이제부터는 네이버 블로그에 새 글을 올리면 **다음 09:00 또는 18:00(KST)** 에
`index.html`·`llms.txt`가 갱신되고 Netlify가 자동 재배포합니다.

---

## 2. 동작 규칙 (무엇이 올라오고, 무엇이 빠지나)

### 2-1. 선별 기준 (제외가 포함보다 우선)

| 구분 | 기준 |
|---|---|
| **제외 (최우선)** | 카테고리가 `공지` · 또는 제목에 `[공지]`, `[안내]`, `[후기]` 포함 |
| **포함** | 카테고리가 `의료형사`, `의료법·행정`, `의료민사`, `병원자문`, `칼럼` 중 하나 **또는** |
| | 제목에 `[의료판례`, `[칼럼`, `[실무` 포함 **또는** |
| | 제목에 사건번호 패턴 포함 (`2025도16747`, `2022다219427`, `2022구합…`, `2020헌마…`, `2019가합…`, `2018노…` 등) |

- `logNo`(포스트 번호) 기준으로 **중복 제거**합니다.
- 발행일(`pubDate`) **최신순** 정렬, 같은 시각이면 **회차 번호 역순**입니다.
- 요약(`description`)은 HTML 태그 제거·엔티티 해석 후 **1~2문장(약 90~110자)** 으로 다듬습니다.
- 제목은 RSS 원문 그대로 사용합니다. (원문 오타도 그대로 들어옵니다.)

### 2-2. 자동 갱신되는 위치 (마커 안쪽만)

| 파일 | 마커 | 생성 내용 |
|---|---|---|
| `index.html` | `<!-- BLOG_CASES_START -->` … `<!-- BLOG_CASES_END -->` | 기존 `.insight-item` 카드와 같은 클래스·스타일의 목록 (새 창 `target="_blank" rel="noopener"`) |
| `llms.txt` | `<!-- BLOG_CASES_START -->` … `<!-- BLOG_CASES_END -->` | `- [YYYY-MM-DD | 카테고리] 제목 — URL` 목록 |

- **마커 주석 두 개는 지우지 마세요.** 마커가 없으면 스크립트가 아무것도 쓰지 않고 오류로 종료합니다.
- `index.html`의 기존 CSS·디자인·다른 섹션(칼럼, FAQ, 약력, 연락처 등)은 건드리지 않습니다.

### 2-3. 안전장치

- **변경이 있을 때만 파일 쓰기**: 2회차 실행 시 변경 0건이면 `index.html`·`llms.txt`를 쓰지 않습니다(mtime 유지, 불필요한 커밋 없음).
- **네트워크 오류 · XML 파싱 오류 · 반영 항목 0건**이면 기존 파일을 절대 덮어쓰지 않고 non-zero exit로 종료합니다.
- 워크플로는 `git diff --quiet` 로 변경 여부를 확인한 뒤 변경이 있을 때만
  `chore: sync naver blog cases` 로 커밋·푸시합니다.

---

## 3. 수동 실행 · 로컬 테스트

GitHub Actions 탭에서 **Sync Naver blog cases → Run workflow** 로 언제든 수동 실행할 수 있습니다.

PC에서 직접 돌려볼 때 (Python 3.8 이상, 추가 설치 없음):

```bash
# 실제 네이버 RSS로 동기화
python3 scripts/sync_blog.py

# 파일을 쓰지 않고 변경 여부만 확인
python3 scripts/sync_blog.py --dry-run

# 오프라인 테스트 — 받아 둔 RSS XML 파일 사용
python3 scripts/sync_blog.py --rss-file rss_yj.xml
```

- 종료 코드: `0` 성공(변경 없음 포함) · `1` RSS/파싱/마커 오류 · `2` 반영 대상 0건.
- `--dry-run` 은 RSS는 실제로 받아 오고 파일만 쓰지 않습니다.

---

## 4. 파일 구성 (v3.8)

```
0joongho-kr-site-v3.8/
├── index.html                     ← 칼럼 6편 + BLOG_CASES 마커 안쪽이 자동 갱신 (10회차 반영)
├── llms.txt                       ← 칼럼 6편 색인 + BLOG_CASES 마커 안쪽이 자동 갱신 (10회차 반영)
├── robots.txt                     ← v3.6 그대로
├── sitemap.xml                    ← 대표 URL 7개(홈+칼럼 6편), lastmod 2026-12-28
├── _headers                       ← v3.6 그대로 (수정하지 않음)
├── images/ (4장)                  ← v3.6 그대로
├── columns/ (6편)                 ← 기존 3편 + 신규 3편(수술실 CCTV·의무기록 수정·경찰 조서)
├── netlify.toml                   ← 새 파일: publish "." + 스크립트·설정 파일 noindex 헤더
├── README-AUTO-SYNC.md            ← 이 안내 문서
├── scripts/sync_blog.py           ← RSS → index.html·llms.txt 동기화 스크립트
└── .github/workflows/sync-blog.yml ← 매일 09:00/18:00 KST 스케줄 + 수동 실행
```

### `publish` 와 노출 관련 메모

- Netlify 프로젝트 설정의 **Publish directory 는 저장소 루트 `.`** 입니다(`netlify.toml`의 `[build] publish = "."`).
  빌드 명령(Build command)은 없습니다.
- 정적 배포라 `scripts/`, `.github/`, `README-AUTO-SYNC.md` 는 사이트 주소로 접근이 가능할 수 있으나
  **비밀번호·토큰 등 민감 정보는 들어 있지 않습니다.** `netlify.toml`에서 해당 경로에
  `X-Robots-Tag: noindex, nofollow` 헤더를 걸어 검색 색인만 막아 두었습니다.
- 기존 `_headers`(v3.6)는 무변경 원칙에 따라 손대지 않았습니다.
- 앞으로도 저장소에 비밀 키·토큰을 넣지 마세요. (필요하면 GitHub Secrets 사용)

---

## 5. 문제 해결

| 증상 | 확인할 것 |
|---|---|
| Actions 실행이 "push" 단계에서 실패 | Settings → Actions → General → Workflow permissions 가 **Read and write permissions** 인지 확인 |
| 스케줄이 정해진 시각보다 늦게 돈다 | GitHub Actions cron은 UTC 기준이며 부하에 따라 수 분 늦어질 수 있음 (09:00/18:00 KST = 00:00/09:00 UTC) |
| 새 글을 올렸는데 사이트가 그대로 | Actions에서 수동 **Run workflow** 실행 → 커밋 생성 확인 → Netlify **Deploys** 에서 재배포 확인 |
| Netlify가 푸시 후 재배포되지 않음 | Site configuration → Build & deploy → **Link site to Git** 연결 여부, 브랜치(예: `main`), **Auto publishing** 설정 확인 |
| Actions 로그에 `마커 ... 를 찾지 못했습니다` | `index.html`·`llms.txt`의 `<!-- BLOG_CASES_START -->` / `<!-- BLOG_CASES_END -->` 주석이 그대로 있는지 확인 |
| Actions 로그에 `반영 대상 0건` | 네이버 RSS 응답 확인 (`https://rss.blog.naver.com/yj_casefiles.xml`), 카테고리·제목 선별 기준(2-1) 확인 |

---

## 6. v3.7 → v3.8 변경 요약 (2026-12-28)

- **신규**: `columns/operating-room-cctv.html`, `columns/medical-record-modification.html`, `columns/police-statement-review.html` (Article+FAQPage+BreadcrumbList JSON-LD).
- **수정**: `index.html`(칼럼 카드 6편, ItemList 6편, sameAs 4개 URL, v3.8 주석), 기존 칼럼 3편(상호 링크·dateModified), `llms.txt`(칼럼 6편 색인·블로그 10회차), `sitemap.xml`(7개 URL).
- **자동 동기화**: `scripts/sync_blog.py` 실제 RSS 실행 — 블로그 목록 10건(1~10회차) 반영, 9회차 제목 공백 정리.

## 7. v3.6 → v3.7 변경 요약

- **무변경**: `robots.txt`, `sitemap.xml`, `_headers`, `images/*` 4장, `columns/*` 3편.
- **수정**: `index.html`, `llms.txt` — 의료판례(블로그) 목록에 `BLOG_CASES` 마커를 넣고
  실제 RSS 기준 **9건**(1~9회차)을 반영했습니다.
- **신규**: `scripts/sync_blog.py`, `.github/workflows/sync-blog.yml`,
  `netlify.toml`, `README-AUTO-SYNC.md`.
