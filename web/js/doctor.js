// 의사 화면: 대기열 + 검토 + 처방 연결 + 안내문 발송
const main = document.getElementById("main");
let current = qs("s");

async function loadQueue() {
  const list = await API.get("/api/sessions").catch(() => []);
  document.getElementById("queue").innerHTML = list.length ? list.map((s) => `
    <div class="queue-item ${s.id === current ? "active" : ""}" data-id="${s.id}">
      <div style="flex:1"><b>${esc(s.patient)}</b> <span class="muted">${esc(s.visit_type || "")}</span>
        <div class="muted">${esc((s.conditions || []).join(", "))}</div>
        ${s.change ? `<div style="color:var(--red)">⚠ ${esc(s.change).slice(0, 30)}</div>` : ""}</div>
      <div style="text-align:right">
        <span class="chip ${s.status === "emergency" ? "red" : s.status === "approved" ? "green" : s.status === "held" ? "amber" : "gray"}">${STATUS_KO[s.status] || s.status}</span>
        ${s.scope ? `<div><span class="chip">${s.scope.final}</span></div>` : ""}
      </div>
    </div>`).join("") : `<div class="muted">대기 환자 없음</div>`;
  document.querySelectorAll(".queue-item").forEach((el) => (el.onclick = () => open(el.dataset.id)));
}

async function open(id) {
  current = id;
  history.replaceState(null, "", `?s=${id}`);
  loadQueue();
  const { session: s } = await API.get(`/api/sessions/${id}`);
  if (s.status === "interviewing") {
    main.innerHTML = `<div class="card">아직 문진 중입니다 (${s.utterances.length}개 답변). 잠시 뒤 다시 열어 주세요.</div>`;
    return;
  }
  if (s.status === "approved") return showApproved(s);
  const data = {
    patient: s.patient, prior_visit: (s.patient.prior_visits || [])[0], draft: s.draft,
    utterances: s.utterances, scope: s.scope, hold: s.hold, flags: s.flags,
    duration_sec: s.draft.duration_sec,
  };
  const wrap = document.createElement("div");
  main.innerHTML = "";
  main.appendChild(wrap);
  if (s.status === "held") wrap.insertAdjacentHTML("beforebegin", `<div class="banner amber">이 문진은 보류 처리되었습니다. 다시 검토할 수 있습니다.</div>`);
  renderReview(wrap, data, {
    mode: "individual",
    approveLabel: "승인하고 처방 연결",
    onHold: async (snap) => {
      await API.post(`/api/sessions/${id}/review`, { action: "hold", items: snap.items, elapsed_sec: snap.elapsed_ms / 1000 });
      open(id);
    },
    onApprove: (snap) => prescribe(s, snap),
  });
}

function prescribe(s, snap) {
  const pv = (s.patient.prior_visits || [])[0];
  const scopeA = s.scope.final === "A";
  const rows = scopeA && pv ? pv.prescriptions.map((r) => ({ ...r })) : [];
  const needRelease = (s.hold.on && scopeA) || (s.scope.final === "C");
  const m = h(`<div class="modal-bg"><div class="modal">
    <h3>처방 연결 · 환자 안내문</h3>
    <div class="muted small">${scopeA ? "A 범위: 이전 처방을 복사해 두었습니다. 바꿀 부분만 고치세요." : s.scope.final === "B" ? "B 범위: 처방은 직접 입력합니다(이전 기록은 참고용)." : "C 범위: 처방 지원 보류 범위입니다. 처방을 넣으려면 아래에서 범위 확대 사유를 남겨야 합니다."}</div>
    ${needRelease ? `<div class="banner amber" style="margin-top:10px">${s.hold.on ? "처방 연결 보류: " + esc(s.hold.reasons.join(", ")) : "처방 지원 보류(C) 범위"}
      <label class="row" style="margin-top:6px;font-weight:400"><input type="checkbox" id="rel" style="width:auto"> 의사 판단으로 보류를 풀고 진행</label>
      <input id="relr" placeholder="사유 (예: 진찰 후 용량 조정 결정)" style="margin-top:6px"></div>` : ""}
    <table class="rx-table" style="margin-top:10px"><thead><tr><th>약</th><th>용량</th><th>복용</th><th>일수</th><th></th></tr></thead><tbody id="rx"></tbody></table>
    <button id="add" style="margin-top:6px">+ 약 추가</button>
    <h4>환자에게 할 설명 (쉬운 말로 바꿔서 보냅니다)</h4>
    <textarea id="exp" rows="3" placeholder="예: 기상 시 어지러움은 혈압약과 관련 있을 수 있어 용량을 줄였습니다. 일어날 때 천천히 일어나세요."></textarea>
    <h4>다음 방문</h4><input id="nv" placeholder="예: 4주 뒤 (12월 14일)">
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button id="cancel">취소</button><button class="primary" id="go">승인하고 안내문 보내기</button></div>
    <div id="err" style="color:var(--red)"></div>
  </div></div>`);
  document.body.appendChild(m);
  const tb = m.querySelector("#rx");
  const drawRows = () => {
    tb.innerHTML = rows.map((r, i) => `<tr>
      ${["drug", "dose", "freq", "days"].map((k) => `<td><input data-i="${i}" data-k="${k}" value="${esc(r[k] ?? "")}"></td>`).join("")}
      <td><button data-del="${i}">✕</button></td></tr>`).join("");
    tb.querySelectorAll("input").forEach((inp) => (inp.oninput = () => {
      const r = rows[+inp.dataset.i];
      r[inp.dataset.k] = inp.dataset.k === "days" ? (parseInt(inp.value) || null) : inp.value;
    }));
    tb.querySelectorAll("[data-del]").forEach((b) => (b.onclick = () => { rows.splice(+b.dataset.del, 1); drawRows(); }));
  };
  drawRows();
  m.querySelector("#add").onclick = () => { rows.push({ drug: "", dose: "", freq: "", days: 28 }); drawRows(); };
  m.querySelector("#cancel").onclick = () => m.remove();
  m.querySelector("#go").onclick = async () => {
    const rel = m.querySelector("#rel")?.checked || false;
    try {
      await API.post(`/api/sessions/${s.id}/review`, {
        action: "approve", items: snap.items, prescription: rows.filter((r) => r.drug),
        explanation: m.querySelector("#exp").value, next_visit: m.querySelector("#nv").value,
        release_hold: rel, release_reason: m.querySelector("#relr")?.value || "", elapsed_sec: snap.elapsed_ms / 1000,
      });
      m.remove();
      open(s.id);
    } catch (e) {
      m.querySelector("#err").textContent = e.message;
    }
  };
}

function showApproved(s) {
  const g = s.guide;
  main.innerHTML = `<div class="card">
    <h2>${esc(s.patient.name)} — 승인 완료</h2>
    ${s.dur?.length ? `<div class="banner">💊 처방 점검: ${s.dur.map(esc).join(" / ")}</div>` : ""}
    <p>환자 안내문을 보냈습니다. ${g.values_match ? `<span class="chip green">✓ 약 이름·용량·횟수가 처방과 일치</span>` : `<span class="chip red">처방과 값이 다름</span>`}
      <span class="chip gray">설명 변환: ${g.engine === "llm" ? "LLM" : "규칙"}</span></p>
    ${g.note ? `<p class="small muted">${esc(g.note)}</p>` : ""}
    <p><a href="guide.html?s=${s.id}" target="_blank">환자 휴대폰 화면으로 안내문 보기 →</a></p>
    <h3>검토 기록</h3>
    <table><thead><tr><th>항목</th><th>처리</th><th>수정 내용</th></tr></thead><tbody>
    ${Object.entries(s.review.items || {}).filter(([, v]) => v.state).map(([k, v]) => `<tr><td>${esc(k)}</td><td>${esc(v.state)}</td><td>${esc(v.edit_text || "")} ${v.edit_kind ? `<span class="chip gray">${esc(v.edit_kind)}${v.reason ? " · " + esc(v.reason) : ""}</span>` : ""}</td></tr>`).join("") || `<tr><td colspan="3" class="muted">수정·보류한 항목 없음</td></tr>`}
    </tbody></table>
    ${s.review.release_hold ? `<p class="small">보류 해제 사유: ${esc(s.review.release_reason)}</p>` : ""}
  </div>`;
}

statusBar(document.getElementById("st"));
loadQueue();
setInterval(loadQueue, 5000);
if (current) open(current);
