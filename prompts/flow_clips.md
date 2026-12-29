## 2단계 — 구글 Flow 로 장면 만들기 (https://labs.google/fx/tools/flow)
사용자가 Muse Video 2 대신 **구글 Flow** 를 골랐다. 단가는 makelong 과 같다 (`tools/shop_animatic.py` 의 `FLOW` — Veo 3.1 Lite 4/6/8초 클립당 10 크레딧 · Omni 1.2 Flash 720p 초당 3 크레딧 · 모든 계정 하루 50 크레딧 무료).
화면의 메뉴 이름(모드 · 모델 · 화질)은 바뀔 수 있다 — 스크린샷과 글을 읽고 가장 가까운 것을 고르고, 고른 이름을 job note 에 그대로 적는다.

### 승인 범위 (꼭 지킨다)
- `flow_mode: free` 면 **오늘 무료 몫(하루 50 크레딧) 안에서만** 만든다. 생성 버튼 · 설정에 보이는 크레딧이 무료 몫을 넘거나, 무료 몫이 아닌 크레딧(구독 · 충전분)에서 빠진다고 보이면 그 장면은 만들지 않고 모션그래픽으로 둔다.
- `flow_mode: budget` 이면 누적 크레딧이 승인한 `max_credits` 를 넘지 않게 한다. 장면을 만들기 전마다 화면의 크레딧 표시를 읽고, 넘게 되면 **그 장면부터는 만들지 않는다.**
- **충전 · 구매 · 구독 · 요금제 업그레이드 · 결제 수단 입력 · 「AI 크레딧 더 받기」는 절대 누르지 않는다.** 그런 창이 뜨면 닫는다. 공개 · 게시 · 공유 · 갤러리 올리기도 누르지 않는다.
- 설정에서 **프롬프트당 결과 수를 1개**로 맞춘다 (2개면 크레딧도 2배). 실패한 장면을 같은 설정으로 다시 만들어 크레딧을 두 번 쓰지 않는다 (한 장면 최대 1회 재시도, 그것도 승인 안에서만).
- 실존 인물의 얼굴 · 회사 로고를 재현하지 않는다.
- 만든 장면 · 쓴 크레딧은 `plan.json` 의 `spent` 에 바로바로 적는다: `{"engine": "flow", "shots": [{"id": 1, "seconds": 6, "credits": 10, "model": "Veo 3.1 Lite", "free": true, "file": "clips/scene1.mp4"}], "total_seconds": 6, "total_credits": 10}`.

<!--ego-->
### 브라우저 — ego 브라우저 (윈도우)
- 위에서 연 ego 작업 공간에서 Flow 를 연다. 로그인 화면이면 `task.handOff()` 하고 notes 에 "구글 Flow 로그인 필요" 를 남긴 뒤 Flow 장면 없이(전부 모션그래픽) 3단계로.
- 파일 올리기는 `waitForFileChooser` → `setFiles([절대경로])` 또는 `input[type=file]` 에 `setInputFiles`. 결과는 Flow 의 ⬇ 다운로드(720p) → `%USERPROFILE%\Downloads` 의 가장 최근 파일을 옮긴다.
<!--/ego-->
<!--chrome-->
### 브라우저 — Claude in Chrome (리눅스)
- 위에서 불러온 크롬 도구로 **새 탭 하나**를 열어 Flow 를 쓴다. 사용자가 열어 둔 탭은 건드리지 않는다.
- 로그인 화면이면 그 탭을 남겨 두고 notes 에 "구글 Flow 로그인 필요 — 크롬의 Flow 탭에서 로그인" 을 남긴 뒤 Flow 장면 없이(전부 모션그래픽) 3단계로. 비밀번호를 추측하지 않는다. 사이트 권한을 묻는 상태면 우회하지 않는다.
- 파일 올리기는 `find` 로 `input[type=file]` 의 ref 를 찾아 `file_upload` 에 **절대 경로**. 결과는 Flow 의 ⬇ 다운로드(720p) → `~/Downloads` 의 가장 최근 파일을 옮긴다. 다운로드가 안 되면 `<video>` 의 src 를 `javascript_tool` 로 읽어 `curl -L -o`.
<!--/chrome-->

### 순서
1. Flow 를 열고 프로젝트 「makeshort {{PLAN_ID}}」 를 만든다(있으면 그것). 화면 비율은 **세로 9:16**, 화질 720p, 결과 수 1개.
   시작할 때 화면의 남은 크레딧을 읽어 `spent.credits_left_before` 에 적는다. `--note "구글 Flow 시작 · 남은 크레딧 N"`.
2. `storyboard.shots` 중 `muse: true` 인 장면(영상 모델로 만들기로 한 장면)을 `priority` 순서(같으면 시작 시간 순)로:
   - 모델 — 승인의 `flow_model`:
     - `veo31`: **Veo 3.1 Lite** 만 (텍스트로 영상). 길이는 장면 길이(end-start) 이상인 가장 짧은 값(4/6/8초). 8초를 넘는 장면은 8초 클립을 이어서 여러 개 만든다.
     - `veo31_then_omni`: Veo 3.1 Lite 로 먼저. 「크레딧 부족」·「한도에 도달」 같은 표시로 막히면 결제 창은 닫고 그 장면부터 **Omni 1.2 Flash**(720p · 초당 3 · 10초까지)로 이어 만든다. 바꾼 장면 번호를 note 에 남긴다.
     - `omni12_flash`: 처음부터 Omni 1.2 Flash. 길이는 장면 길이를 올림한 초(10초까지, 넘으면 나눠서).
   - 참조 이미지: {{FLOW_REF}}
   - 프롬프트: 장면의 `muse_prompt` 를 영어로 다듬어 넣고 끝에 `Vertical 9:16 short-form video. No text, no captions, no watermark, no logos.` 를 붙인다. 배경음악은 넣지 말라고 적는다 (음악은 4단계에서 따로).
   - **만들기 전에** 크레딧 표시를 읽고 위 승인 범위를 확인한다. 넘으면 이 장면은 건너뛴다.
   - 다 만들어지면 한 번 재생해 본다: 글자 · 워터마크 · 로고가 크게 나오거나, 실존 인물처럼 보이거나, 이상한 손 · 얼굴이면 쓰지 않는다 (승인 안에서 1회만 다시).
   - 내려받아 `shorts/<slug>/clips/scene<장면 번호>.mp4` 로 저장 (클립이 여러 개면 `ffmpeg -f concat` 으로 하나로). `spent` 기록. `--note "장면 <n> · <모델> · <크레딧> 크레딧"`.
3. 다 만든 뒤 남은 크레딧을 다시 읽어 `spent.credits_left_after` 에 적고, 내가 연 Flow 탭만 닫는다. `--status visuals`.
4. 3단계부터는 「Muse 클립」 을 「Flow 클립」 으로 읽는다 (같은 `clips/sceneN.mp4` 자리). `short.json` 의 `variant.route` 는 `google_flow`, 마지막 답변에는 Flow 로 만든 장면 수 · 초 · 모델 · 쓴 크레딧(무료 몫/그 밖) · 남은 크레딧을 적는다.
