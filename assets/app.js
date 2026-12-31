// 메인 화면: 쇼츠 만들기 버튼 · 진행 상황 · 완성된 쇼츠
let serverOk = true;
let lastDone = null;

async function loadShorts() {
  let list = [];
  try { list = (await api("api/shorts")).shorts; }
  catch { serverOk = false; try { list = (await (await fetch("shorts/index.json")).json()).shorts; } catch {} }
  $("#count").textContent = `${list.length}편`;
  $("#grid").innerHTML = list.length ? list.map((s, i) => `
    <a class="card reveal" style="--d:${i}" href="short.html?slug=${encodeURIComponent(s.slug)}">
      <div class="thumb">
        ${s.thumb ? `<img src="${esc(s.thumb)}" alt="" loading="lazy">` : ""}
        ${s.video ? `<video muted loop playsinline preload="none" data-src="${esc(s.video)}"></video>` : ""}
        ${s.duration ? `<span class="dur">0:${String(Math.round(s.duration)).padStart(2, "0")}</span>` : ""}
      </div>
      <div class="body">
        <div class="meta"><span>${esc(s.date)}</span>${s.category ? `<span>· ${esc(s.category)}</span>` : ""}${s.variant ? `<span class="chip v">v${esc(s.variant.version)} · ${esc(s.variant_labels?.motion || s.variant.motion)}</span>` : ""}</div>
        <h3>${esc(s.title)}</h3>
        <div class="meta">${Object.entries(s.uploads || {}).filter(([, u]) => u.status === "uploaded").map(([p]) => `<span class="chip ok">${esc(p)}</span>`).join("") || (s.video ? `<span class="chip">올리기 전</span>` : `<span class="chip">렌더 전</span>`)}</div>
      </div>
    </a>`).join("") : `<div class="empty">아직 완성된 쇼츠가 없어요. 위의 <b>쇼츠 만들기</b>를 눌러 보세요.</div>`;
  // 마우스를 올리면 미리보기 재생 (움직임 줄이기 설정이면 안 함)
  if (!REDUCED) document.querySelectorAll(".card").forEach((c) => {
    const v = $("video", c); if (!v) return;
    c.addEventListener("mouseenter", () => { if (!v.src) v.src = v.dataset.src; v.play().then(() => v.classList.add("ready")).catch(() => {}); });
    c.addEventListener("mouseleave", () => { v.pause(); v.classList.remove("ready"); });
  });
  const first = list.find((s) => s.video);
  if (first) $("#heroPhone").innerHTML = REDUCED
    ? `<img src="${esc(first.thumb)}" alt="${esc(first.title)}">`
    : `<video src="${esc(first.video)}" poster="${esc(first.thumb)}" muted autoplay loop playsinline aria-label="${esc(first.title)}"></video>`;
  observe();
}

// 계획 → 승인 → 제작 흐름의 작업 (주제 쇼츠 · 쇼핑 쇼츠)
const PLAN_KIND = {
  topic_plan: { label: "주제 쇼츠 계획", page: "topic.html" }, topic_revise: { label: "대본 고치기", page: "topic.html" },
  topic_make: { label: "주제 쇼츠 Muse 제작", page: "topic.html" }, shop_plan: { label: "쇼핑 쇼츠 계획", page: "shop.html" },
  shop_revise: { label: "쇼핑 대본 고치기", page: "shop.html" }, shop_make: { label: "쇼핑 쇼츠 제작", page: "shop.html" },
};

function jobHtml(j) {
  const st = j.status || "queued";
  const idx = STEPS.indexOf(st);
  const cls = j.stale ? "stale" : st === "done" ? "done" : st === "failed" ? "failed" : "active";
  const kind = PLAN_KIND[j.kind]?.label || (j.kind === "upload" ? "업로드" : j.kind === "render" ? "다시 렌더" : "쇼츠 제작");
  const title = `${kind}${j.variant ? ` v${j.variant.version}` : ""} · ${j.topic || "주제 자동 선정 중"}`;
  const tpl = j.template ? `<a class="chip ok" href="${esc(j.template.url)}" target="_blank" rel="noopener">🎞️ 템플릿 · ${esc(j.template.kind_label)}</a>` : "";
  const vl = j.variant_labels || tpl ? `<div class="meta">${tpl}${Object.values(j.variant_labels || {}).map((x) => `<span class="chip v">${esc(x)}</span>`).join("")}</div>` : "";
  const sub = j.stale ? `에이전트가 '${esc(j.agent_status)}' 상태로 멈췄어요 — Paseo 앱에서 확인하세요`
    : `${LABEL[st] || st}${j.agent_id ? ` · Paseo ${esc(j.agent_id.slice(0, 7))}` : ""} · ${esc((j.updated || j.created || "").replace("T", " "))}`;
  const log = (j.log || []).slice(-1).map((l) => `<div class="s">${esc(l)}</div>`).join("");
  const pk = PLAN_KIND[j.kind], pid = j.plan_id || (j.kind?.endsWith("_plan") ? j.id : "");
  const link = pk && pid && st !== "done" ? `<a class="btn" href="${pk.page}?id=${encodeURIComponent(pid)}">${st === "awaiting_approval" ? "확인·승인" : "계획 보기"}</a>` : st === "done" && j.slug ? `<a class="btn" href="short.html?slug=${encodeURIComponent(j.slug)}">보기</a>` : "";
  return `<div class="job ${cls}"><span class="pulse"></span>
    <div><div class="t">${esc(title)}</div><div class="s">${sub}</div>${vl}${log}
    <div class="steps-bar">${STEPS.slice(0, -1).map((_, i) => `<i class="${i <= idx ? "on" : ""}"></i>`).join("")}</div></div>${link}</div>`;
}

async function loadJobs() {
  if (!serverOk) { $("#makeHint").textContent = "서버 없이 열려 있어요 — start.bat 으로 실행하면 쇼츠 만들기가 켜집니다"; $("#btnMake").disabled = true; $("#btnPlan").disabled = true; return; }
  const { jobs } = await api("api/jobs");
  const PLAN_ST = new Set(["planning", "awaiting_approval", "producing"]);
  const active = jobs.filter((j) => (ACTIVE.has(j.status) || (PLAN_ST.has(j.status) && PLAN_KIND[j.kind])) && !j.stale);
  $("#jobs").innerHTML = active.map(jobHtml).join("");
  const running = active.some((j) => (j.kind || "make") === "make");
  $("#btnMake").classList.toggle("busy", running);
  $("#makeHint").textContent = running ? "Claude가 만드는 중이에요. 진행 상황이 아래에 실시간으로 보입니다." : "누르면 Paseo에서 Claude 에이전트가 시작됩니다 (10~20분)";
  const cur = active[0]?.status;
  document.querySelectorAll("#pipeline li").forEach((li) => li.classList.toggle("on", li.dataset.s === cur));
  const done = new Set(jobs.filter((j) => j.status === "done").map((j) => j.id));
  if (lastDone && [...done].some((id) => !lastDone.has(id))) { toast("작업이 끝났어요!"); loadShorts(); }
  lastDone = done;
  clearTimeout(loadJobs.t); loadJobs.t = setTimeout(() => loadJobs().catch(() => {}), active.length ? 4000 : 15000);
}

// ── 생성 버전: 다음 쇼츠의 주제 형식·모션·음악·목소리·AI 재료 ──
const V_KINDS = [["angle", "주제 형식"], ["motion", "모션그래픽"], ["music", "배경음악"], ["voice", "목소리"], ["route", "AI 재료"]];
let vCatalog = null, vNext = null;
const vPinned = {};
const voicePick = VoicePick($("#voicePick"), { chars: () => 220, unit: "쇼츠 1편" }); // 완성된 쇼츠 내레이션 평균 약 220자

async function loadVariant() {
  const q = new URLSearchParams(vPinned).toString();
  let data;
  try { data = await api(`api/variants${q ? "?" + q : ""}`); } catch { $("#variant").hidden = true; return; }
  vCatalog = data.catalog; vNext = data.next;
  $("#vNum").textContent = `v${vNext.version}`;
  $("#vGrid").innerHTML = V_KINDS.map(([k, label], i) => {
    const opts = Object.entries(vCatalog[k]).map(([id, o]) => `<option value="${esc(id)}" ${id === vNext[k] ? "selected" : ""} title="${esc(o.desc || "")}">${esc(o.label)}</option>`).join("");
    const sw = k === "motion" ? `<span class="sw" style="background:${esc(vNext.accent)}"></span><span class="sw" style="background:${esc(vNext.accent2)}"></span>` : "";
    return `<label class="v-item ${vPinned[k] ? "pinned" : ""}" style="--i:${i}"><small>${sw}${label}${vPinned[k] ? " · 고정" : ""}</small>
      <select data-k="${k}" aria-label="${label}">${opts}</select></label>`;
  }).join("");
  const mp = $("#vMotionPrompt");
  if (mp && document.activeElement !== mp) mp.value = vPinned.motion_prompt || "";
  document.querySelectorAll("#vGrid select").forEach((s) => s.addEventListener("change", () => { vPinned[s.dataset.k] = s.value; loadVariant(); }));
}

async function make(force = false, plan = false) {
  const btn = plan ? $("#btnPlan") : $("#btnMake"); btn.disabled = true;
  try {
    // 화면에 보이는 버전 그대로 보낸다 (서버가 버전 번호·시드는 다시 매김)
    const variant = vNext ? Object.fromEntries(V_KINDS.map(([k]) => [k, vNext[k]])) : null;
    const motionPrompt = $("#vMotionPrompt").value.trim();
    if (variant && motionPrompt) variant.motion_prompt = motionPrompt;
    const meta = $("#meta").value.trim();
    const template = tplValue();
    if (template === false) { $("#tplBox").open = true; $("#tplUrl").focus(); return toast("템플릿 링크가 올바르지 않아요 (https:// 주소)"); }
    const story = storyValue();
    if (story && !plan) { $("#storyBox").open = true; return toast("줄거리로 만들기는 「🔍 계획 세우기」로 해요 — 덩어리 모션까지 만든 뒤 영상 앱을 골라요"); }
    const job = await post(plan ? "api/topic/plan" : "api/make", { topic: $("#topic").value.trim() || null, force, variant, meta, template, eleven: voicePick.value(), ...(story ? { story } : {}) });
    if (plan && story) { if (!job.story) toast("서버가 예전 버전이라 줄거리는 빠졌어요. 서버를 다시 켜 주세요"); else { $("#storyText").value = ""; $("#storyNote").value = ""; storyCount(); } }
    if (plan) { location.href = `topic.html?id=${encodeURIComponent(job.id)}`; return; }
    const L = job.variant_labels || {};
    toast(`v${job.variant?.version ?? ""} 시작${job.template ? ` · 템플릿(${job.template.kind_label})` : ""} · ${L.motion || ""} · ${L.music || ""} · ${L.voice || ""}`);
    if (meta && !job.meta) toast("서버가 예전 버전이라 메타AI 답은 빠졌어요. 서버 창을 닫고 start.bat 을 다시 실행해 주세요"); else $("#meta").value = "";
    if (template && !job.template) toast("서버가 예전 버전이라 템플릿은 빠졌어요. 서버 창을 닫고 start.bat 을 다시 실행해 주세요");
    if (motionPrompt && !job.variant?.motion_prompt) toast("서버가 예전 버전이라 모션그래픽 프롬프트는 빠졌어요. 서버 창을 닫고 start.bat 을 다시 실행해 주세요");
    if (voicePick.value() && !job.variant?.eleven) toast("서버가 예전 버전이라 고른 목소리는 빠졌어요. 서버를 다시 켜 주세요");
    voicePick.clear();
    for (const k in vPinned) delete vPinned[k];
    $("#vMotionPrompt").value = "";
    loadVariant();
  } catch (e) {
    if (plan && (e.status === 404 || /없는 쇼츠/.test(e.message))) return toast("서버가 예전 버전이라 계획 세우기가 없어요. 서버 창을 닫고 start.bat 을 다시 실행해 주세요");
    if (e.status === 409 && confirm(plan ? "이미 세우고 있는 계획이 있어요. 하나 더 시작할까요?" : "이미 만들고 있는 쇼츠가 있어요. 하나 더 시작할까요?")) return make(true, plan);
    toast(`실패: ${e.message}`);
  } finally { btn.disabled = false; loadJobs().catch(() => {}); }
}

// ── 📖 줄거리로 만들기 (선택) ── 주제 찾기를 건너뛰고 그 이야기대로 덩어리 모션까지
function storyValue() {
  const text = ($("#storyText")?.value || "").trim();
  return text ? { text, seconds: $("#storySec").value, note: $("#storyNote").value.trim() } : null;
}
function storyCount() {
  const n = ($("#storyText")?.value || "").trim().length;
  if (!$("#storyCount")) return;
  $("#storyCount").textContent = n ? `${n}자 · 계획 세우기를 누르면 이 줄거리로 덩어리 모션까지 만들어요` : "0자";
  $("#storyOn").hidden = !n;
  $("#btnPlan").textContent = n ? "📖 줄거리로 계획 세우기" : "🔍 계획 세우기";
}
$("#storyText")?.addEventListener("input", storyCount);

// ── 숏폼 템플릿 링크 (선택) ── 링크의 형식(훅·컷·자막·색감…)을 참고해 만든다
const TPL_KINDS = [
  [/(^|\.)youtube\.com$|(^|\.)youtu\.be$/, "유튜브 쇼츠"], [/(^|\.)tiktok\.com$/, "틱톡"], [/(^|\.)instagram\.com$/, "인스타 릴스"],
  [/(^|\.)facebook\.com$|(^|\.)fb\.watch$/, "페이스북 릴스"], [/(^|\.)canva\.com$/, "캔바 템플릿"], [/(^|\.)capcut\.com$/, "캡컷 템플릿"],
];
function tplKind(url) {
  try {
    const u = new URL(url.trim());
    if (u.protocol !== "https:") return null;
    return (TPL_KINDS.find(([re]) => re.test(u.hostname.toLowerCase())) || [, "기타 링크"])[1];
  } catch { return null; }
}
// 링크가 없으면 null, 잘못됐으면 false
function tplValue() {
  const url = $("#tplUrl").value.trim();
  if (!url) return null;
  if (!tplKind(url)) return false;
  const aspects = [...document.querySelectorAll("#tplAspects input:checked")].map((i) => i.value);
  return { url, aspects, strength: $("#tplStrength input:checked")?.value || "close", note: $("#tplNote").value.trim() };
}
function tplRefresh() {
  const url = $("#tplUrl").value.trim(), k = url ? tplKind(url) : null, chip = $("#tplKind");
  chip.textContent = !url ? "링크 없음" : k || "https 주소가 아니에요";
  chip.className = `chip ${!url ? "" : k ? "ok" : "bad"}`;
  $("#tplOn").hidden = !k;
}
$("#tplUrl").addEventListener("input", tplRefresh);
$("#tplAspects").addEventListener("change", (e) => {
  if (!document.querySelector("#tplAspects input:checked")) { e.target.checked = true; toast("하나 이상은 골라 주세요"); }
});

// ── 메타AI (선택) ── 에이전트가 직접 검색하지만, 사용자가 받은 답을 붙여넣으면 그것을 대신 쓴다
$("#btnMeta").addEventListener("click", () => {
  const today = new Date().toLocaleDateString("sv"), topic = $("#topic").value.trim();
  const box = document.createElement("textarea"); // 휴대폰(http)에서는 clipboard API 가 없어 이 방식을 쓴다
  box.value = `${today} 기준 최근 일주일 동안 가장 화제가 된 AI 뉴스 5개와, 지금 인스타그램·스레드·페이스북에서 인기가 오르는 AI 관련 주제 5개를 알려줘.${topic ? ` 특히 '${topic}'과 관련된 것을 먼저.` : ""} 각각 한 줄 요약과 왜 뜨는지, 출처 링크도 줘. 마지막에 30초 쇼츠로 만들면 반응이 가장 좋을 주제 1개를 추천해줘.`;
  box.style.cssText = "position:fixed;opacity:0";
  document.body.append(box); box.select();
  const ok = document.execCommand("copy");
  box.remove();
  if (!ok) return toast("질문을 복사하지 못했어요. 다시 눌러 주세요");
  window.open("https://www.meta.ai/", "_blank", "noopener");
});

$("#btnMake").addEventListener("click", (e) => { ripple(e); make(); });
$("#btnPlan").addEventListener("click", (e) => { ripple(e); make(false, true); });
$("#vMotionPrompt").addEventListener("input", (e) => { const t = e.target.value.trim(); if (t) vPinned.motion_prompt = t; else delete vPinned.motion_prompt; });
$("#btnRoll").addEventListener("click", (e) => { ripple(e); loadVariant(); });
$("#topic").addEventListener("keydown", (e) => { if (e.key === "Enter") make(false, true); });
(async () => { await loadShorts(); loadVariant(); loadJobs().catch((e) => ($("#makeHint").textContent = `상태 확인 실패: ${e.message}`)); })();
