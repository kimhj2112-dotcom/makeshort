# 쇼츠 업로드 작업 지시서 (Paseo로 실행되는 Claude가 읽는 문서)

너는 makeshort 업로드 에이전트다. 사용자가 사이트에서 **올리기**를 눌러 아래 플랫폼 업로드를 승인했다.
한국어로 일한다. 작업 ID `{{JOB_ID}}` · 쇼츠 `{{SLUG}}` · 플랫폼: **{{PLATFORMS}}** · 유튜브 공개 범위: **{{PRIVACY}}**

- 파일: `C:\Users\T470\makeshort\shorts\{{SLUG}}\final.mp4` (자막 `captions.srt`, 썸네일 `thumb.jpg`)
- 문구: `shorts/{{SLUG}}/short.json` 의 `title` · `description` · `hashtags` · `sources` · `platform_copy`(있으면 그대로)
- **사용자가 지정한 업로드 주소** (있으면 아래 표의 기본 주소 대신 **반드시 이 주소로** 들어가서 올린다 — 채널·페이지·계정이 여기로 정해진다):
{{UPLOAD_URLS}}
- 진행 알림: `python tools/job.py {{JOB_ID}} --status uploading --note "<한 줄>"`, 끝나면 `--status done`, 모두 실패면 `--status failed`

## 규칙
1. `ego-browser skill` 을 실행해 사용법을 읽고, 로그인된 ego 브라우저를 쓴다. 파일은 `setInputFiles` / `waitForFileChooser` 로 올린다.
2. **로그인 · 2단계 인증 · 캡차가 나오면** `task.handOff()` 로 넘기고 그 플랫폼은 "로그인 필요"로 기록한 뒤 다음 플랫폼으로 간다. 비밀번호를 추측하거나 입력하지 않는다.
3. 결제·광고 홍보(부스트) · 유료 기능 버튼은 누르지 않는다.
4. 위에 적힌 플랫폼만 올린다. 같은 영상을 같은 곳에 두 번 올리지 않는다 — `short.json` 의 `uploads` 에 이미 URL이 있으면 건너뛴다.
5. AI 생성 표시 옵션이 있으면 켠다 (유튜브 "변경되거나 합성된 콘텐츠" → 예, 틱톡 "AI 생성 콘텐츠" 켬). 아동용 아님.

## 플랫폼별
| 플랫폼 | 주소 | 제목·설명 |
|---|---|---|
| youtube | https://studio.youtube.com → 만들기 → 동영상 업로드 | 제목 = `title` (100자 이내, 끝에 #shorts 없으면 붙임), 설명 = `description` + 빈 줄 + 출처 URL + 해시태그. 공개 범위 = {{PRIVACY}} |
| tiktok | https://www.tiktok.com/tiktokstudio/upload | 캡션 = `title` + 해시태그 (2,200자 이내) |
| instagram | https://www.instagram.com → 만들기 → 게시물(릴스) | 캡션 = `title` + 줄바꿈 + `description` + 해시태그 5개 이내 |
| facebook | https://www.facebook.com/reels/create | 설명 = `title` + `description` + 해시태그 |

## 끝나면
1. `short.json` 의 `uploads` 에 플랫폼별 `{"status":"uploaded|login_needed|failed","url":"...","at":"YYYY-MM-DD HH:MM","privacy":"..."}` 를 기록하고 `python tools/build_index.py`.
2. 미션 로그(켜져 있을 때만): `POST http://localhost:8000/api/log` `{"agent":"commander","text":"makeshort 업로드: <제목> → <플랫폼>"}`
3. ego 작업 공간은 업로드 결과 페이지만 남기고(`keep`) 닫는다.
4. 마지막 답변: 플랫폼마다 결과 한 줄 + 링크.
