## 2단계 — {{APP_NAME}} 무료 크레딧으로 장면 영상 만들기 ({{APP_URL}})
사용자가 「영상 제작」 아이콘에서 **{{APP_NAME}}** 을 골랐다. 모델: {{APP_MODEL}} · 클립 {{APP_CLIP_MAX}}초까지 · 클립당 약 {{APP_CLIP}} {{APP_UNIT}} (추정 — 생성 버튼의 값을 읽는다) · 하루 무료 {{APP_DAILY}} {{APP_UNIT}} · 최근 잔액 {{APP_BALANCE}}.
화면의 메뉴 이름(이미지→영상 · 모델 · 길이 · 비율)은 바뀔 수 있다 — 스크린샷과 글을 읽고 가장 가까운 것을 고르고, 고른 이름을 job note 에 그대로 적는다.

### 승인 범위 (꼭 지킨다)
- **오늘 남은 무료 {{APP_UNIT}} 안에서만** 만든다. 생성 버튼에 보이는 값이 남은 무료 {{APP_UNIT}}보다 크면 그 장면부터는 만들지 않고 이미지(실사 스토리 이미지 · 없으면 모션그래픽) 그대로 둔다.
- **구매 · 충전 · 구독 · 요금제 업그레이드 · 체험판 시작 · 결제 수단 입력은 절대 누르지 않는다.** 「Upgrade」 · 「Get more credits」 · 「Subscribe」 창이 뜨면 닫는다.
- 결과 수는 **1개**. 워터마크 제거 · 고화질 다운로드처럼 돈이 드는 선택지는 고르지 않는다. 공개 · 게시 · 공유 · 커뮤니티 올리기는 누르지 않는다.
- 실존 인물의 얼굴 · 회사 로고를 재현하지 않는다. 실패한 장면은 한 번만 다시 (그것도 무료 몫 안에서).
- 만든 장면 · 쓴 값은 `plan.json` 의 `spent` 에 바로바로: `{"engine": "{{APP_ID}}", "shots": [{"id": 1, "seconds": 5, "credits": 40, "model": "<화면 이름>", "free": true, "file": "clips/scene1.mp4"}], "total_seconds": 5, "total_credits": 40}`.

<!--ego-->
### 브라우저 — ego 브라우저 (윈도우)
- 위에서 연 ego 작업 공간에서 {{APP_URL}} 을 연다. 로그인 화면이면 `task.handOff()` 하고 notes 에 "{{APP_NAME}} 로그인 필요" 를 남긴 뒤 이 앱 장면 없이 3단계로.
- 파일 올리기는 `waitForFileChooser` → `setFiles([절대경로])`. 결과는 ⬇ 다운로드 → `%USERPROFILE%\Downloads` 의 가장 최근 파일을 옮긴다.
<!--/ego-->
<!--chrome-->
### 브라우저 — Claude in Chrome (리눅스)
- 위에서 불러온 크롬 도구로 **새 탭 하나**를 열어 {{APP_URL}} 을 쓴다. 사용자가 열어 둔 탭은 건드리지 않는다. 끝나면 내가 연 탭만 닫는다.
- 로그인 화면이면 그 탭을 남겨 두고 notes 에 "{{APP_NAME}} 로그인 필요 — 크롬의 탭에서 로그인" 을 남긴 뒤 이 앱 장면 없이 3단계로. 비밀번호를 추측하지 않는다. 사이트 권한 · CAPTCHA · 로봇 확인은 우회하지 않는다.
- 파일 올리기는 `find` 로 `input[type=file]` 의 ref 를 찾아 `file_upload` 에 **절대 경로**. 결과는 ⬇ 다운로드 → `~/Downloads` 의 가장 최근 파일. 안 되면 `<video>` 의 src 를 `javascript_tool` 로 읽어 `curl -L -o`.
<!--/chrome-->

### 순서
1. 앱을 열고 남은 {{APP_UNIT}}를 읽는다 → `python tools/apps.py balance {{APP_ID}} <남은 값>` · `--note "{{APP_NAME}} 시작 · 남은 {{APP_UNIT}} <N>"` (「남은」 다음에 숫자를 꼭 적는다). 0 이면 만들지 않고 3단계로.
2. `storyboard.shots` 중 `muse: true` 인 장면을 `priority` 순서(같으면 시작 시간 순)로:
   - 참조: {{APP_REF}}
   - 프롬프트(영어): 장면의 `muse_prompt` 를 다듬고 끝에 `Vertical 9:16 short-form video. No text, no captions, no watermark, no logos. No background music.` 를 붙인다.
   - 비율 **9:16 세로**, 길이는 장면 길이에 가장 가까운 값({{APP_CLIP_MAX}}초까지 — 더 길면 클립 하나만 만들고 note).
   - **만들기 전에** 생성 버튼의 {{APP_UNIT}} 값과 남은 값을 읽는다. 처음 장면의 값이 {{APP_CLIP}} 와 다르면 note 에 `클립당 <값> {{APP_UNIT}} (화면)` 을 남긴다. 남은 값보다 크면 이 장면부터 멈춘다.
   - 다 만들어지면 한 번 재생해 본다: 글자 · 워터마크 · 로고가 크게 나오거나, 실존 인물처럼 보이거나, 이상한 손 · 얼굴이면 쓰지 않는다.
   - 내려받아 `shorts/<slug>/clips/scene<k>.mp4` (k = 장면 순서, 1부터). `spent` 기록. `--note "장면 <n> · {{APP_NAME}} · <쓴 값> {{APP_UNIT}} · 남은 {{APP_UNIT}} <M>"`.
3. 다 만든 뒤 남은 값을 다시 읽어 `python tools/apps.py balance {{APP_ID}} <남은 값>` · `spent.credits_left_after` 에 적고, 내가 연 탭만 닫는다. `--status visuals`.
4. 3단계부터는 「Muse 클립」을 「{{APP_NAME}} 클립」으로 읽는다 (같은 `clips/sceneN.mp4` 자리). `short.json` 의 `variant.route` 는 `{{APP_ID}}`, 마지막 답변에는 만든 장면 수 · 쓴 값 · 남은 값을 적는다.
