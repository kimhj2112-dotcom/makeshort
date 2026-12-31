// 계획 → 덩어리 미리보기 · 예상 크레딧 → (대본 고치기) → 동의하고 만들기
// 🛒 쇼핑 쇼츠(shop.html)와 📝 주제 쇼츠(topic.html)가 같이 쓴다 — <body data-flow="shop|topic">
const FLOW = document.body.dataset.flow || "shop";
const PAGE = FLOW === "topic" ? "topic.html" : "shop.html";
let current = new URLSearchParams(location.search).get("id") || "";
let shownStatus = "";
const voicePick = $("#voicePick") && VoicePick($("#voicePick"), { chars: () => 220, unit: "쇼츠 1편" }); // 쇼핑 쇼츠 화면에만 있다
let dirty = false; // 대본을 고치는 중이면 다시 그리지 않는다

const won = (n) => (n || n === 0) ? `${Math.round(n).toLocaleString("ko-KR")}원` : "–";
const usd = (n) => (n || n === 0) ? `$${Number(n).toFixed(2)}` : "–";
const ROLE = { hook: "훅", problem: "문제", demo: "시연", proof: "증거", detail: "디테일", price: "가격", compare: "비교", cta: "엔딩·CTA", ending: "엔딩",
  context: "배경", point: "핵심", twist: "반전", example: "예시" };
const planName = (plan, job) => FLOW === "topic" ? (plan?.topic?.name || plan?.script?.title || job?.topic) : (plan?.product?.name || job?.topic);

async function loadList() {
  let plans = [];
  try { plans = (await api(`api/${FLOW}/list`)).plans; } catch { $("#plans").innerHTML = `<div class="empty">서버에 연결하지 못했어요 (start.bat 실행)</div>`; return; }
  $("#plans").innerHTML = plans.slice(0, 8).map(({ job: j, product, estimate: e, result }) => {
    const st = j.stale ? "stale" : j.status === "done" ? "done" : j.status === "failed" ? "failed" : "";
    const what = product || j.topic || (FLOW === "topic" ? "주제 자동 선정" : "인기 상품 자동");
    const sub = j.status === "awaiting_approval" && e ? `승인 기다림 · Muse ${e.muse_seconds}초 · 약 ${usd(e.usd)}` : (LABEL[j.status] || j.status) + (j.stale ? " (에이전트 멈춤)" : "");
    return `<a class="job ${st}" href="${PAGE}?id=${encodeURIComponent(j.id)}" style="text-decoration:none;color:inherit${j.id === current ? ";border-color:var(--accent)" : ""}">
      <span class="pulse"></span>
      <div><div class="t">${esc(what)}</div><div class="s">${esc(sub)} · ${esc((j.log || []).slice(-1)[0] || "")}</div></div>
      <span class="chip">${result ? "영상 완성" : esc(j.created?.slice(5, 16).replace("T", " ") || "")}</span></a>`;
  }).join("") || `<div class="empty">아직 계획이 없어요. ${FLOW === "topic" ? `<a href="./">첫 화면</a>에서 「계획 세우기」를 눌러 보세요.` : "위 버튼을 눌러 보세요."}</div>`;
}

function table(head, rows) {
  return `<table><thead><tr>${head.map((h) => `<th>${h}</th>`).join("")}</tr></thead><tbody>${rows.map((r) => `<tr>${r.map((c) => `<td>${c}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

// ── 🎬 영상 제작 — 무료 크레딧 앱 아이콘 (tools/apps.py · makelong 「영상 만들 앱 고르기」와 같은 앱 · 단가) ──
let APPS = null;      // /api/apps — 앱 목록 · 하루 무료 몫 · 최근 잔액 (myfolder 직접 확인 값 포함)
let pickedApp = null; // 고른 카드
const APP_FALLBACK = { apps: {  // 서버가 예전 버전일 때
  story: { icon: "🖼️", name: "실사 이미지 그대로", kind: "none", unit: "", daily_free: null, topic_only: true, note: "크레딧을 쓰지 않아요" },
  flow: { icon: "🎬", name: "구글 Flow", kind: "video", unit: "크레딧", daily_free: 50, note: "하루 무료 50 · 클립당 10" },
  dreamina: { icon: "🎞️", name: "Dreamina", kind: "video", unit: "크레딧", daily_free: 120, note: "하루 무료 120 · 한 편 약 40(추정)" },
  leonardo: { icon: "🎨", name: "Leonardo AI", kind: "image", unit: "토큰", daily_free: 150, note: "하루 무료 150 토큰 · 이미지" },
  muse: { icon: "🎥", name: "Muse Video 2", kind: "video", unit: "초", daily_free: null, note: "무료 분량은 화면에서만" } }, balances: {} };
const appInfo = () => APPS || APP_FALLBACK;

function appCards(plan, e, fl, free) {
  const { apps, balances } = appInfo();
  const ids = Object.keys(apps).filter((id) => !(apps[id].topic_only && FLOW !== "topic"));
  const est = e.apps || {};
  const usable = (id) => id !== "story" || storyCount(plan) > 0;
  if (!pickedApp || !ids.includes(pickedApp) || !usable(pickedApp))
    pickedApp = (FLOW === "topic" && storyCount(plan)) ? "story" : ["flow", "dreamina", "leonardo", "muse"].find((id) => est[id]?.free_today) || "flow";
  const cards = ids.map((id) => {
    const c = apps[id], x = est[id] || {}, bal = balances?.[id];
    const u = x.units;
    const cost = c.kind === "none" ? "크레딧 0" : u == null ? "단가는 화면에서" : `이 계획 ≈ <b>${u}</b> ${c.unit}`;
    const daily = c.kind === "none" ? `이미지 ${storyCount(plan)}장` : c.daily_free ? `하루 무료 ${c.daily_free} ${c.unit}` : x.daily_free != null ? `무료 ${x.daily_free}초 (화면)` : "무료 분량 모름";
    let badge = x.free_today ? "🆓 오늘 무료로 다 돼요" : x.days ? `🆓 무료로 ${x.days}일` : "무료 확인 필요";
    let cls = x.free_today ? "v" : "";
    if (bal && typeof u === "number" && c.kind !== "none" && bal.value < u) { badge = `남은 ${bal.value} — 모자라면 그 장면은 이미지로`; cls = ""; }
    if (!usable(id)) badge = "실사 이미지가 아직 없어요";
    return `<button type="button" class="app-card ${pickedApp === id ? "on" : ""}" data-app="${esc(id)}" aria-pressed="${pickedApp === id}" ${usable(id) ? "" : "disabled"}>
      <span class="app-ic" aria-hidden="true">${c.icon}</span><b>${esc(c.name)}</b>
      <small>${daily}</small><small>${cost}</small><span class="chip ${cls}">${badge}</span>
      ${bal ? `<small class="hint">남은 ${bal.value} · ${esc(String(bal.at).slice(5, 16).replace("T", " "))} · ${esc(bal.from)}</small>` : ""}</button>`;
  }).join("");
  const FLOW_MODEL = { veo31: "Veo 3.1 Lite", veo31_then_omni: "Veo 3.1 Lite → Omni 1.2 Flash", omni12_flash: "Omni 1.2 Flash" };
  const flowCredits = (m) => !fl ? null : m === "veo31" ? fl.veo_credits : fl.omni_credits;
  const c = apps[pickedApp];
  const btns = {
    story: `<button class="btn-make" id="okStory">🖼️ 실사 이미지 그대로 만들기 (무료)</button>`,
    flow: fl ? `<select id="flowModel">${Object.entries(FLOW_MODEL).map(([k, v]) => `<option value="${k}">${v} (${flowCredits(k)} 크레딧)</option>`).join("")}</select>
      <button class="btn-make" id="okFlowFree">🆓 하루 무료 몫(${fl.daily_free})만</button>
      <button class="btn" id="okFlow">💳 최대 <span id="flowMax">${fl.veo_credits}</span> 크레딧까지</button>` : `<span class="hint">미리보기를 다시 만들면 Flow 크레딧이 계산돼요</span>`,
    dreamina: `<button class="btn-make" id="okDream">🆓 하루 무료 크레딧(${apps.dreamina?.daily_free ?? 120})만으로 만들기</button>`,
    leonardo: `<button class="btn-make" id="okLeo">🆓 하루 무료 토큰(150)만으로 이미지 만들기</button>`,
    muse: `<button class="btn-make" id="okFree" ${free && e.free_cover_seconds > 0 ? "" : "disabled title='무료 분량을 확인하지 못했어요'"}>🆓 무료 분량만</button>
      <button class="btn" id="okBudget">💳 최대 ${usd(e.usd)}까지</button>`,
  }[pickedApp] || "";
  const how = {
    story: "계획 때 만든 실사 이미지를 미리보기와 같은 카메라 움직임으로 보여 주고 설명 자막 · 효과만 얹어요.",
    flow: "실사 이미지를 시작 프레임으로 움직이는 영상을 만들어요. 「무료 몫만」은 매일 들어오는 무료 크레딧 안에서만 — 넘는 장면은 이미지 그대로.",
    dreamina: "실사 이미지를 시작 이미지로 영상을 만들어요. 오늘 남은 무료 크레딧 안에서만 — 모자라면 그 장면부터 이미지 그대로. Dreamina 에 한 번 로그인해 두세요.",
    leonardo: "이미지가 없는 장면만 세로 이미지로 만들어요 (무료 계정은 결과물이 공개돼요). app.leonardo.ai 에 한 번 로그인해 두세요.",
    muse: "「무료 분량만」은 크레딧이 차감되는 장면을 만들지 않아요. 💳 는 예상 금액을 넘으면 멈춰요.",
  }[pickedApp] || "";
  return `<div class="app-cards" role="group" aria-label="영상 만들 앱">${cards}</div>
    <div class="app-pick"><b>${c.icon} ${esc(c.name)}</b> <span class="hint">${esc(c.note || "")}</span>
      <p class="hint">${how} 구매 · 충전 · 구독은 하지 않아요.${FLOW === "topic" ? " 대본은 아래 표에서 먼저 고칠 수 있어요." : ""}</p>
      <div class="upload-row">${btns}<button class="btn" id="cancel">취소</button></div></div>`;
}

function renderEstimate(job, plan) {
  const e = plan.estimate || {}, s = e.screen || {}, a = plan.approval || job.approval;
  const free = "free_cover_seconds" in e;
  const lines = [
    ["Muse 장면", `${e.muse_clips ?? "–"}개 · <b>${e.muse_seconds ?? "–"}초</b> (나머지는 무료 모션그래픽)`],
    ["예상 가격", `<b>${usd(e.usd)}</b> ≈ ${won(e.krw)} <span class="hint">(공식 API 초당 $0.08 · 1달러 ${e.krw_per_usd || "–"}원 기준)</span>`],
    ["예상 크레딧", e.credits != null ? `<b>${e.credits}</b> 크레딧 <span class="hint">(muse.ai 화면: ${esc(s.credits_note || `초당 ${s.credits_per_second}`)})</span>` : `<span class="hint">muse.ai 화면에서 크레딧 단가를 읽지 못했어요</span>`],
    ["남은 크레딧", s.credits_left != null ? `${s.credits_left}` : "–"],
    ["무료로 만들 수 있는 분량", free ? `<b>${e.free_cover_seconds}초</b> (장면 ${esc((e.free_shot_ids || []).join(", ") || "없음")}) · 무료 한도 ${e.free_seconds}초${s.reset ? ` · ${esc(s.reset)} 다시 참` : ""}<br><span class="hint">${esc(s.free_note || "")}</span>`
      : `<span class="hint">무료 한도를 확인하지 못했어요${s.login_needed ? " — muse.ai 로그인 필요" : ""}. 메타가 무료 한도를 공개하지 않아 화면에서만 알 수 있어요.</span>`],
    ...(free ? [["무료를 넘는 부분", `${e.paid_seconds}초 · 약 ${usd(e.paid_usd)} ≈ ${won(e.paid_krw)}`]] : []),
  ];
  const fl = e.flow;
  const flowRow = (cr, k, freeToday) => `<b>${cr} 크레딧</b>${freeToday ? " 🆓 하루 무료 몫(50) 안" : ""} · 구독 단가 Plus ${won(k.plan.Plus)} / Pro ${won(k.plan.Pro)} / Ultra ${won(k.plan.Ultra)} · 충전 ${usd(k.topup_usd)} ≈ ${won(k.topup)}`;
  if (fl) lines.push(
    ["비교: 구글 Flow Veo 3.1 Lite", flowRow(fl.veo_credits, fl.veo_krw, fl.veo_free_today) + `<br><span class="hint">8초까지 클립당 10 크레딧(Ultra 5) · 720p · 무료 몫만 쓰면 ${fl.veo_days_free}일</span>`],
    ["비교: 구글 Flow Omni 1.2 Flash", flowRow(fl.omni_credits, fl.omni_krw, fl.omni_free_today) + `<br><span class="hint">720p 초당 3 크레딧 · 10초까지 · 구독 단가 = 월 요금 ÷ 월 크레딧 · 충전은 Pro·Ultra 만 · ${esc(fl.source)}</span>`],
  );
  else lines.push(["비교: 구글 Flow", `<span class="hint">미리보기를 다시 만들면 Flow 가격이 같이 나와요</span>`]);
  let action = "";
  const FLOW_MODEL = { veo31: "Veo 3.1 Lite", veo31_then_omni: "Veo 3.1 Lite → Omni 1.2 Flash", omni12_flash: "Omni 1.2 Flash" };
  const flowCredits = (m) => !fl ? null : m === "veo31" ? fl.veo_credits : fl.omni_credits;
  const flowWon = (m) => !fl ? null : m === "veo31" ? fl.veo_krw : fl.omni_krw;
  if (a) action = `<div class="linkbox">✅ ${esc(a.at?.replace("T", " ") || "")} 승인 — ${a.engine === "story" ? `실사 스토리 이미지 그대로 (${a.images || 0}장 · 무료)` : a.engine === "dreamina" ? `Dreamina 하루 무료 크레딧만 (${a.daily_free || 120})` : a.engine === "leonardo" ? `Leonardo AI 무료 토큰만 (하루 ${a.daily_free || 150})` : a.engine === "flow"
    ? `구글 Flow ${esc(FLOW_MODEL[a.model] || a.model)} · ${a.mode === "free" ? "하루 무료 몫만" : `최대 ${a.max_credits} 크레딧`}`
    : a.mode === "free" ? "Muse 무료 분량만" : `Muse 예상 ${usd(a.usd)}(${a.max_seconds}초)까지`}${plan.spent ? (plan.spent.engine === "leonardo" ? ` · 쓴 것: 이미지 ${(plan.spent.shots || []).length}장 / ${plan.spent.total_tokens ?? 0} 토큰` : ` · 쓴 것: ${plan.spent.total_seconds ?? 0}초 / ${plan.spent.total_credits ?? 0} 크레딧`) : ""}</div>`;
  else if (job.status === "awaiting_approval") action = appCards(plan, e, fl, free);
  $("#estimate").innerHTML = (action && !a ? `<h3>🎬 영상 제작 — 무료 크레딧 앱 고르기</h3>${action}<details class="est-more"><summary>예상 크레딧 · 가격 자세히</summary>` : `<h3>예상 크레딧 · 가격</h3>`)
    + `<div class="kv">${lines.map(([k, v]) => `<span class="hint">${k}</span><span>${v}</span>`).join("")}</div>` + (action && !a ? `</details>` : action);
  $("#estimate").querySelectorAll(".app-card").forEach((el) => el.addEventListener("click", () => { pickedApp = el.dataset.app; renderEstimate(job, plan); }));
  const go = async (mode, btn, engine = "muse") => {
    if (dirty && !confirm("고친 대본을 아직 적용하지 않았어요. 고치기 전 대본으로 만들까요?")) return;
    const model = engine === "flow" ? $("#flowModel").value : undefined;
    const msg = engine === "dreamina" ? `Dreamina 하루 무료 크레딧(${appInfo().apps.dreamina.daily_free}) 안에서 장면 영상을 만들까요?` : engine === "story" ? "실사 스토리 이미지 그대로(크레딧 없이) 영상을 만들까요?" : engine === "leonardo" ? "Leonardo AI 무료 토큰(하루 150) 안에서 장면 이미지를 만들까요?"
      : engine === "flow"
      ? (mode === "free" ? `구글 Flow ${FLOW_MODEL[model]}로 오늘 무료 몫(${fl.daily_free} 크레딧)만큼 만들까요?`
        : `구글 Flow ${FLOW_MODEL[model]}로 최대 ${flowCredits(model)} 크레딧(충전 단가 약 ${won(flowWon(model).topup)})까지 만들까요?`)
      : mode === "free" ? "무료 분량만 Muse Video 2로 만들까요?" : `Muse Video 2로 최대 ${e.muse_seconds}초 (약 ${usd(e.usd)} ≈ ${won(e.krw)})까지 만들까요?`;
    if (!confirm(msg)) return;
    btn.disabled = true;
    try { await post(`api/${FLOW}/approve`, { id: current, mode, engine, model }); dirty = false; toast("제작을 시작했어요"); load(); }
    catch (err) { toast(err.message); btn.disabled = false; }
  };
  $("#okFree")?.addEventListener("click", (ev) => go("free", ev.currentTarget));
  $("#okBudget")?.addEventListener("click", (ev) => go("budget", ev.currentTarget));
  $("#okLeo")?.addEventListener("click", (ev) => go("free", ev.currentTarget, "leonardo"));
  $("#okStory")?.addEventListener("click", (ev) => go("free", ev.currentTarget, "story"));
  $("#okDream")?.addEventListener("click", (ev) => go("free", ev.currentTarget, "dreamina"));
  $("#okFlowFree")?.addEventListener("click", (ev) => go("free", ev.currentTarget, "flow"));
  $("#okFlow")?.addEventListener("click", (ev) => go("budget", ev.currentTarget, "flow"));
  $("#flowModel")?.addEventListener("change", (ev) => { $("#flowMax").textContent = flowCredits(ev.target.value); });
  $("#cancel")?.addEventListener("click", async () => { if (!confirm("이 계획을 취소할까요?")) return; await post(`api/${FLOW}/cancel`, { id: current }).catch((e) => toast(e.message)); load(); });
}

// ── 실사 스토리 이미지 (주제 쇼츠: 계획 때 대본에 맞춰 만든 실사 이미지) ──
const storyCount = (plan) => (plan.storyboard?.shots || []).filter((s) => s.story_image).length;
function storyCell(job, s) {
  if (FLOW !== "topic") return null;
  if (!s.story_image) return `<span class="hint">이미지 없음</span>`;
  const src = `${FLOW}/${encodeURIComponent(job.id)}/${s.story_image.split("/").map(encodeURIComponent).join("/")}`;
  return `<a href="${esc(src)}" target="_blank" rel="noopener"><img class="story-thumb" src="${esc(src)}" alt="${esc(s.story_beat || s.visual || "")}" loading="lazy"></a>`
    + `${s.story_beat ? `<br><span class="hint">${esc(s.story_beat)}</span>` : ""}${s.image_source ? `<br><span class="chip">${esc(s.image_source)}</span>` : ""}`;
}

// ── 30초 계획 표: 승인 전이면 대본을 바로 고칠 수 있다 ──
function charHint(s) {
  const dur = Math.max(0.5, (s.end ?? 0) - (s.start ?? 0)), n = (s.narration || "").replace(/\s/g, "").length, want = Math.round(dur * 7);
  const off = n > want * 1.25 ? "over" : n < want * 0.7 ? "under" : "";
  return `<span class="hint cc ${off}">${n}자 / 약 ${want}자 (${dur}초)</span>`;
}

function renderShots(job, plan) {
  const shots = plan.storyboard?.shots || [];
  const editable = job.status === "awaiting_approval" && !(plan.approval || job.approval);
  const freeIds = plan.estimate?.free_shot_ids || [];
  const make = (s) => s.muse === false ? (FLOW === "topic" && s.story_image ? "실사 이미지" : "모션그래픽") : `Muse · ${s.muse_seconds || s.end - s.start}초${freeIds.includes(s.id) ? " 🆓" : ""}`;
  const story = FLOW === "topic" ? ["실사 스토리"] : [];
  const storyOf = (s) => FLOW === "topic" ? [storyCell(job, s)] : [];
  if (!editable) {
    $("#shots").innerHTML = table(["초", "역할", ...story, "만들기", "화면 글자 · 내레이션", "Muse 프롬프트"],
      shots.map((s) => [`${s.start}–${s.end}${s.ref_seconds ? `<br><span class="hint">원본 ${esc(s.ref_seconds)}</span>` : ""}`, esc(ROLE[s.role] || s.role || ""),
        ...storyOf(s), make(s), `<b>${esc(s.onscreen || "")}</b><br>${esc(s.narration || "")}`, `<span class="hint">${esc(s.muse_prompt || "")}</span>`]));
    $("#edit").hidden = true;
    return;
  }
  const title = plan.script?.title || "";
  $("#shots").innerHTML = `<label class="ed-title"><span class="hint">제목</span><input id="edTitle" maxlength="60" value="${esc(title)}"></label>` +
    table(["초", "역할", ...story, "Muse", "화면 글자 · 내레이션", "Muse 프롬프트 (영어)"],
      shots.map((s) => [`${s.start}–${s.end}${s.ref_seconds ? `<br><span class="hint">원본 ${esc(s.ref_seconds)}</span>` : ""}`, esc(ROLE[s.role] || s.role || ""), ...storyOf(s),
        `<label class="ed-muse"><input type="checkbox" data-id="${esc(s.id)}" data-k="muse" ${s.muse === false ? "" : "checked"}> ${s.muse === false ? "" : freeIds.includes(s.id) ? "🆓" : ""}</label>`,
        `<input class="ed" data-id="${esc(s.id)}" data-k="onscreen" maxlength="40" value="${esc(s.onscreen || "")}" aria-label="화면 글자">
         <textarea class="ed" data-id="${esc(s.id)}" data-k="narration" rows="3" maxlength="400" aria-label="내레이션">${esc(s.narration || "")}</textarea>${charHint(s)}`,
        `<textarea class="ed small" data-id="${esc(s.id)}" data-k="muse_prompt" rows="4" maxlength="1200" aria-label="Muse 프롬프트" ${s.muse === false ? "disabled" : ""}>${esc(s.muse_prompt || "")}</textarea>`]));
  $("#edit").hidden = false;
  $("#btnApply").disabled = true;
  const mark = () => { dirty = true; $("#btnApply").disabled = false; };
  $("#shots").querySelectorAll("input,textarea").forEach((el) => el.addEventListener("input", (ev) => {
    mark();
    const t = ev.target;
    if (t.dataset.k === "narration") {
      const s = shots.find((x) => String(x.id) === t.dataset.id);
      t.parentElement.querySelector(".cc").outerHTML = charHint({ ...s, narration: t.value });
    }
    if (t.dataset.k === "muse") $(`textarea[data-id="${t.dataset.id}"][data-k="muse_prompt"]`).disabled = !t.checked;
  }));
}

function collectEdits() {
  const by = {};
  $("#shots").querySelectorAll("[data-id]").forEach((el) => {
    const o = by[el.dataset.id] ||= { id: isNaN(+el.dataset.id) ? el.dataset.id : +el.dataset.id };
    o[el.dataset.k] = el.type === "checkbox" ? el.checked : el.value;
  });
  return { id: current, title: $("#edTitle")?.value || "", shots: Object.values(by) };
}

$("#btnApply")?.addEventListener("click", async (ev) => {
  const b = ev.currentTarget; b.disabled = true; b.textContent = "⏳ 미리보기 다시 만드는 중…";
  try {
    const r = await post(`api/${FLOW}/script`, collectEdits());
    dirty = false;
    toast(r.changed ? `${r.changed}곳 고침 — 덩어리 미리보기와 예상 크레딧을 다시 계산했어요` : "바뀐 곳이 없어요");
    await load(true);
  } catch (err) { toast(err.message); b.disabled = false; }
  finally { b.textContent = "✏️ 고친 대본으로 다시 진행"; }
});

$("#btnRevise")?.addEventListener("click", async (ev) => {
  const fb = $("#feedback").value.trim();
  if (!fb) { $("#feedback").focus(); return toast("어떻게 고칠지 적어 주세요"); }
  if (dirty && !confirm("직접 고친 대본을 아직 적용하지 않았어요. 버리고 Claude에게 맡길까요?")) return;
  const b = ev.currentTarget; b.disabled = true;
  try {
    await post(`api/${FLOW}/revise`, { id: current, feedback: fb });
    dirty = false; $("#feedback").value = "";
    toast("Claude가 대본을 고치고 미리보기를 다시 만들어요 (5~10분)");
    load(true);
  } catch (err) { toast(err.message); } finally { b.disabled = false; }
});

function renderTopic(plan) {
  const t = plan.topic || {}, sc = plan.script || {}, v = plan.variant || {};
  $("#product").innerHTML = `<h3>고른 주제</h3><div class="kv">
    <span class="hint">주제</span><span><b>${esc(t.name || "")}</b>${t.from ? ` <span class="chip">${esc(t.from)}</span>` : ""}</span>
    <span class="hint">제목 · 훅</span><span>${esc(sc.title || "–")}<br><span class="hint">${esc(sc.hook || "")}</span></span>
    <span class="hint">고른 이유</span><span>${esc(t.why || "")}</span>
    <span class="hint">다른 후보</span><span>${(t.candidates || []).map((c) => esc(c.name)).join(" · ") || "–"}</span>
    <span class="hint">실사 스토리</span><span>${plan.story?.logline ? `${esc(plan.story.logline)}<br><span class="hint">이미지 ${storyCount(plan)}장${plan.story.engine ? ` · ${esc(plan.story.engine)}` : ""}</span>` : `<span class="hint">${storyCount(plan) ? `이미지 ${storyCount(plan)}장` : "아직 없어요 (예전 계획이면 Claude에게 다시 써 달라고 하면 만들어요)"}</span>`}</span>
    <span class="hint">생성 버전</span><span>${v.version ? `v${esc(v.version)} · ${["angle", "motion", "music", "voice"].map((k) => esc(v[k] || "")).join(" · ")}` : "–"}${v.motion_prompt ? `<br><span class="hint">🎨 ${esc(v.motion_prompt)}</span>` : ""}</span></div>`;
  const src = (sc.sources || []).map((s) => `<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.title || s.url)}</a>`).join("<br>");
  const rev = (plan.revisions || []).map((r) => `${esc(r.at?.slice(5, 16).replace("T", " ") || "")} ${esc(r.request || "")} → ${esc(r.changed || "")}`).join("<br>");
  $("#structure").innerHTML = `<div class="kv">
    <span class="hint">출처</span><span>${src || "–"}</span>
    <span class="hint">사실 확인</span><span>${esc(plan.factcheck || "–")}</span>
    ${plan.template?.url ? `<span class="hint">템플릿</span><span><a href="${esc(plan.template.url)}" target="_blank" rel="noopener">${esc(plan.template.summary || plan.template.url)}</a></span>` : ""}
    ${plan.user_edited ? `<span class="hint">직접 고침</span><span>${plan.user_edited.count}번 · ${esc(plan.user_edited.at?.replace("T", " ") || "")}</span>` : ""}
    ${rev ? `<span class="hint">Claude 수정</span><span>${rev}</span>` : ""}
    ${(plan.notes || []).length ? `<span class="hint">메모</span><span>${plan.notes.map(esc).join("<br>")}</span>` : ""}</div>`;
}

function renderShop(plan) {
  const p = plan.product || {};
  $("#product").innerHTML = `<h3>고른 상품</h3><div class="kv">
    <span class="hint">상품</span><span>${p.url ? `<a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.name)}</a>` : esc(p.name || "")} · ${esc(p.source || "")}</span>
    <span class="hint">가격 · 리뷰</span><span>${esc(p.price || "–")} · ${esc(p.reviews || "–")}</span>
    <span class="hint">고른 이유</span><span>${esc(p.why || "")}</span>
    <span class="hint">다른 후보</span><span>${(plan.candidates || []).map((c) => esc(c.name)).join(" · ") || "–"}</span></div>`;
  const ra = plan.reference_analysis || {};
  const refs = (plan.references || []).map((r) => `<a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(r.title || r.url)}</a> ${r.views ? `<span class="hint">${esc(r.views)}</span>` : ""}${r.main ? " <span class='chip v'>기준</span>" : ""}`).join("<br>");
  const obj = (o) => o && typeof o === "object" ? Object.entries(o).map(([k, v]) => `<b>${esc(k)}</b> ${esc(typeof v === "object" ? JSON.stringify(v) : v)}`).join(" · ") : esc(o || "–");
  $("#structure").innerHTML = `<div class="kv">
    <span class="hint">참고 영상</span><span>${refs || "–"}</span>
    <span class="hint">흐름</span><span>${esc(ra.structure || "–")}</span>
    <span class="hint">🪝 훅</span><span>${obj(ra.hook)}</span>
    <span class="hint">🏁 엔딩</span><span>${obj(ra.ending)}</span>
    <span class="hint">리듬</span><span>${obj(ra.rhythm)}</span></div>`;
  $("#seconds").innerHTML = (ra.seconds || []).length ? table(["초", "역할", "화면", "카메라", "자막", "말", "소리"],
    ra.seconds.map((x) => [x.t + (x.cut ? " ✂️" : ""), esc(ROLE[x.role] || x.role || ""), esc(x.shot || ""), esc(x.camera || ""), esc(x.caption || ""), esc(x.narration || ""), esc(x.audio || "")])) : `<span class="hint">${ra.missing ? "기준 영상을 열지 못해 일반 구조로 계획했어요" : "아직 없어요"}</span>`;
}

function render(job, plan, animatic) {
  $("#detail").hidden = false;
  const res = plan?.result;
  $("#dHead").innerHTML = `<div class="meta"><span class="chip">${esc(LABEL[job.status] || job.status)}</span>${job.stale ? `<span class="chip">에이전트 멈춤</span>` : ""}<span>${esc(job.id)}</span></div>
    <h2>${esc(planName(plan, job) || "계획 세우는 중…")}</h2>
    ${res ? `<a class="btn" href="short.html?slug=${encodeURIComponent(res.slug)}">🎬 완성된 쇼츠 보기</a>` : ""}
    <div class="hint">${(job.log || []).slice(-4).map(esc).join("<br>")}</div>`;
  if (animatic) {
    // 대본을 고치거나 Claude가 다시 쓰면 새 미리보기로 바꾼다
    const key = `${job.id}:${plan?.user_edited?.count || 0}:${(plan?.revisions || []).length}`;
    const v = $("#anim video");
    if (!v || v.dataset.key !== key) $("#anim").innerHTML = `<video data-key="${esc(key)}" src="${FLOW}/${encodeURIComponent(job.id)}/animatic.mp4?v=${encodeURIComponent(key)}" controls loop playsinline muted></video>`;
  }
  if (!plan) { ["#estimate", "#product", "#structure", "#seconds", "#shots"].forEach((s) => $(s) && ($(s).innerHTML = `<span class="hint">에이전트가 ${FLOW === "topic" ? "주제·대본을 만드는" : "분석하는"} 중이에요…</span>`)); return; }
  renderEstimate(job, plan);
  (FLOW === "topic" ? renderTopic : renderShop)(plan);
  renderShots(job, plan);
}

async function load(force = false) {
  loadList();
  if (!APPS) APPS = await api("api/apps").catch(() => null);
  if (!current || (dirty && !force)) return;
  try {
    const d = await api(`api/${FLOW}?id=${encodeURIComponent(current)}`);
    render(d.job, d.plan, d.animatic);
    shownStatus = d.job.status;
  } catch (e) { $("#detail").hidden = false; $("#dHead").innerHTML = `<div class="empty">${esc(e.message)}</div>`; }
}

$("#btnPlan")?.addEventListener("click", async (e) => {
  ripple(e);
  const b = e.currentTarget; b.disabled = true;
  try {
    const job = await post("api/shop/plan", { product: $("#productHint").value, ref_url: $("#refUrl").value, source: document.querySelector("input[name=source]:checked").value, eleven: voicePick?.value() });
    current = job.id; history.replaceState(null, "", `shop.html?id=${encodeURIComponent(job.id)}`);
    toast("계획 에이전트를 시작했어요 (10~20분)");
    load();
  } catch (err) {
    if (err.status === 409 && confirm("이미 진행 중인 계획이 있어요. 하나 더 시작할까요?")) {
      try { const job = await post("api/shop/plan", { product: $("#productHint").value, ref_url: $("#refUrl").value, source: document.querySelector("input[name=source]:checked").value, eleven: voicePick?.value(), force: true }); current = job.id; load(); } catch (e2) { toast(e2.message); }
    } else toast(err.message);
  } finally { b.disabled = false; }
});

load();
// 승인 화면을 보는 중에는 버튼이 다시 그려지지 않게 — 진행 중일 때만 새로고침
setInterval(() => { if (!current || !["awaiting_approval", "done", "failed"].includes(shownStatus)) load(); else loadList(); }, 8000);
