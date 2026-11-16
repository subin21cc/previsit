// 공통 도우미
const API = {
  async get(url) {
    const r = await fetch(url);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
    return r.json();
  },
};

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function qs(name) {
  return new URLSearchParams(location.search).get(name);
}

function h(html) {
  const t = document.createElement("template");
  t.innerHTML = html.trim();
  return t.content.firstElementChild;
}

const SCOPE_KO = { A: "반복 처방 검토", B: "참고 자료 검토", C: "처방 지원 보류" };
const STATUS_KO = { interviewing: "문진 중", emergency: "응급 호출", ready: "검토 대기", approved: "승인됨", held: "보류됨" };

function labelChip(label) {
  const cls = {
    "전사 근거 연결됨": "", "기록과 일치": "green", "자동 연결 가능": "green",
    "진술·기록 불일치": "red", "진술 불일치": "red", "정보 미확인": "amber",
    "답하지 않음": "amber", "확인 필요": "amber",
  }[label] ?? "gray";
  const icon = { "기록과 일치": "✓ ", "자동 연결 가능": "✓ ", "확인 필요": "⚠ ", "진술·기록 불일치": "⚠ ", "진술 불일치": "⚠ ", "정보 미확인": "? " }[label] ?? "";
  return `<span class="chip ${cls}">${icon}${esc(label)}</span>`;
}

async function statusBar(el) {
  try {
    const s = await API.get("/api/status");
    const llm = s.llm.on ? `<span class="chip green">LLM 모드</span>` : `<span class="chip gray">규칙 모드(오프라인)</span>`;
    const err = s.llm.last_error ? `<span class="chip red" title="${esc(s.llm.last_error)}">LLM 오류 → 규칙 모드로 처리</span>` : "";
    el.innerHTML = `${llm}${err}<span class="chip gray">음성: ${esc(s.stt.engine)}</span>`;
    return s;
  } catch (e) {
    el.innerHTML = `<span class="chip red">서버 연결 안 됨</span>`;
  }
}
