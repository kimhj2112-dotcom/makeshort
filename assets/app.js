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

function jobHtml(j) {
  const st = j.status || "queued";
  const idx = STEPS.indexOf(st);
  const cls = j.stale ? "stale" : st === "done" ? "done" : st === "failed" ? "failed" : "active";
  const kind = j.kind === "upload" ? "업로드" : j.kind === "render" ? "다시 렌더" : "쇼츠 제작";
  const title = `${kind}${j.variant ? ` v${j.variant.version}` : ""} · ${j.topic || "주제 자동 선정 중"}`;
  const vl = j.variant_labels ? `<div class="meta">${Object.values(j.variant_labels).map((x) => `<span class="chip v">${esc(x)}</span>`).join("")}</div>` : "";
  const sub = j.stale ? `에이전트가 '${esc(j.agent_status)}' 상태로 멈췄어요 — Paseo 앱에서 확인하세요`
    : `${LABEL[st] || st}${j.agent_id ? ` · Paseo ${esc(j.agent_id.slice(0, 7))}` : ""} · ${esc((j.updated || j.created || "").replace("T", " "))}`;
  const log = (j.log || []).slice(-1).map((l) => `<div class="s">${esc(l)}</div>`).join("");
  const link = st === "done" && j.slug ? `<a class="btn" href="short.html?slug=${encodeURIComponent(j.slug)}">보기</a>` : "";
  return `<div class="job ${cls}"><span class="pulse"></span>
    <div><div class="t">${esc(title)}</div><div class="s">${sub}</div>${vl}${log}
    <div class="steps-bar">${STEPS.slice(0, -1).map((_, i) => `<i class="${i <= idx ? "on" : ""}"></i>`).join("")}</div></div>${link}</div>`;
}

async function loadJobs() {
  if (!serverOk) { $("#makeHint").textContent = "서버 없이 열려 있어요 — start.bat 으로 실행하면 쇼츠 만들기가 켜집니다"; $("#btnMake").disabled = true; return; }
  const { jobs } = await api("api/jobs");
  const active = jobs.filter((j) => ACTIVE.has(j.status) && !j.stale);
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
  document.querySelectorAll("#vGrid select").forEach((s) => s.addEventListener("change", () => { vPinned[s.dataset.k] = s.value; loadVariant(); }));
}

async function make(force = false) {
  const btn = $("#btnMake"); btn.disabled = true;
  try {
    // 화면에 보이는 버전 그대로 보낸다 (서버가 버전 번호·시드는 다시 매김)
    const variant = vNext ? Object.fromEntries(V_KINDS.map(([k]) => [k, vNext[k]])) : null;
    const job = await post("api/make", { topic: $("#topic").value.trim() || null, force, variant });
    const L = job.variant_labels || {};
    toast(`v${job.variant?.version ?? ""} 시작 · ${L.motion || ""} · ${L.music || ""} · ${L.voice || ""}`);
    for (const k in vPinned) delete vPinned[k];
    loadVariant();
  } catch (e) {
    if (e.status === 409 && confirm("이미 만들고 있는 쇼츠가 있어요. 하나 더 시작할까요?")) return make(true);
    toast(`실패: ${e.message}`);
  } finally { btn.disabled = false; loadJobs().catch(() => {}); }
}

$("#btnMake").addEventListener("click", (e) => { ripple(e); make(); });
$("#btnRoll").addEventListener("click", (e) => { ripple(e); loadVariant(); });
$("#topic").addEventListener("keydown", (e) => { if (e.key === "Enter") make(); });
(async () => { await loadShorts(); loadVariant(); loadJobs().catch((e) => ($("#makeHint").textContent = `상태 확인 실패: ${e.message}`)); })();
