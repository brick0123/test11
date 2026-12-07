# Reddit 포커 수집기
Python 3.12 + Playwright Chromium으로 공개 페이지를 실제 로딩합니다. Hot/Top/New/Rising 각 50개 상한, 최근 24시간 검사, ID 중복 제거, 광고/고정 제외, 상위 5개 상세 페이지 및 댓글 수집을 수행합니다. 확인할 수 없는 값은 null입니다. 보안 차단/CAPTCHA를 우회하지 않습니다.

## 실행
```
pip install -r requirements.txt
python -m playwright install --with-deps chromium
python -m pytest -q
python -m src.collector
```
Actions → Reddit poker collector → Run workflow. 매일 UTC 23:50(KST 다음날 08:50)에 실행됩니다. GitHub 예약 실행은 지연될 수 있어 09:00 완료를 보장하지 않습니다. 실행 시간 제한 20분, 커뮤니티별 독립 처리, 일시적 오류만 최대 1회 재시도합니다.

## 결과와 진단
`data/latest.json`은 이번 실행의 실제 최근 게시물과 최근 댓글이 검증된 오래된 게시물을 분리합니다. `data/health.json`은 URL/방식/HTTP 상태/오류/제목/갱신 시각/재시도/최신성 정보를 담습니다. 실패 HTML/스크린샷과 로그는 Actions Artifact에서 7일 보관합니다. 결과 파일은 gitignore로 제외합니다. 데이터가 없으면 빈 배열이며 이전 데이터를 최신인 것처럼 재사용하지 않습니다. 수집 요건을 충족하지 못하면 업로드 후 workflow가 실패합니다.

공개 접근 순서: 공식 페이지 → 공식 RSS → 공식 JSON → old.reddit.com → Redlisten → OAuth 사용 가능 여부. Redlisten 공개 미리보기의 newest_posts와 top_threads_this_week를 파싱합니다. 제공자의 updated와 개별 게시물 작성 시각을 따로 검사하고, 주간 Top을 일간 Top으로 바꾸지 않습니다. 미리보기에는 본문·댓글·작성자·미디어·고정/광고 여부가 없을 수 있어 null 또는 미검증으로 표시합니다. 원문 접근에 실패하면 전체 성공으로 처리하지 않습니다. RSS 단독으로 점수·댓글이 없으면 전체 성공이 아닙니다. 오래된 게시물의 신규 논의는 실제 댓글 작성 시각으로만 인정합니다.

## API 인증
공개 경로가 차단되면 Reddit의 API 사용 승인 및 OAuth 앱이 필요합니다. 승인된 임시 토큰은 Actions Secret `REDDIT_ACCESS_TOKEN`으로 입력합니다. 현재 OAuth는 hot 목록 진단용이며 자동 갱신 및 전체 정렬/댓글 API 수집은 승인 후 구현해야 합니다. 비밀번호·토큰을 코드나 로그에 넣지 않습니다.

## ChatGPT 전달
결과 공개는 기본적으로 하지 않습니다. Artifact 다운로드는 GitHub 인증이 필요합니다. GitHub API로 최신 실행의 artifact를 찾아 ZIP을 내려받고 health와 collected_at을 검증해야 합니다. 인증 없는 ChatGPT 예약 작업은 Artifact를 직접 읽을 수 없습니다. Raw/Pages 게시에는 사용자 동의가 필요하며 현재 비활성입니다. GitHub Actions 성공과 ChatGPT 최신 JSON 접근 성공은 별도로 검증해야 합니다. 로컬 Codex 예약은 컴퓨터가 꺼져도 동작하는 클라우드 자동화의 대체가 아닙니다.

인증된 클라이언트에서는 `python scripts/fetch_latest.py --output /path/to/new-directory`로 최신 실행 Artifact를 내려받고 2시간 이내·파일 간 시각 일치·수집 성공을 검사할 수 있습니다. 실패 실행을 건너뛰어 과거 성공 데이터로 브리핑하지 않습니다. `BRIEFING_PROMPT.txt`는 클라우드 ChatGPT 작업에 전달할 프롬프트이며, 예약 등록 및 실제 ChatGPT 접근 검증은 별도입니다.
