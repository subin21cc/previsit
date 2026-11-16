// 의사 검토 화면(실제 진료용·실험용 공통)
// renderReview(root, data, {mode: "individual"|"batch", log(evt), onApprove(state), onHold(state), approveLabel})
function renderReview(root, data, opts) {
  const mode = opts.mode || "individual";
  const log = opts.log || (() => {});
  const st = { items: {}, transcript_opens: 0, record_opens: 0, started: Date.now() };
  const d = data.draft;
  const all = [...d.items, ...d.meds, ...(d.rx ? [d.rx] : [])];
  all.forEach((it) => (st.items[it.id] = { state: null, opened: !it.needs_check, edit_text: "", edit_kind: "", reason: "" }));
  const uttMap = Object.fromEntries((data.utterances || []).map((u) => [u.id, u]));
  const p = data.patient;
  const mins = Math.max(1, Math.round((data.duration_sec || d.duration_sec || 0) / 60));

  function quotes(ids) {
    return ids.map((id) => uttMap[id]).filter(Boolean).map((u) =>
      `<div class="quote">“${esc(u.text)}”<div class="meta">${u.source === "voice" ? "환자 음성" : u.source === "button" ? "버튼 선택" : "입력"} · ${esc((u.t || "").slice(11, 16))} · 질문: ${esc(u.question || "")}</div></div>`).join("");
  }

  function itemHtml(it) {
    const s = st.items[it.id];
    const locked = it.needs_check && !s.opened;
    const shownText = it.kind === "med" ? `${esc(it.drug)} <b>${esc(it.dose)}</b> · ${esc(it.freq)}${it.days ? ` · ${it.days}일` : ""}` : esc(it.text);
    const editedText = s.state === "수정" ? `<div class="new-text">→ ${esc(s.edit_text)} <span class="chip gray">${esc(s.edit_kind)}${s.reason ? " · " + esc(s.reason) : ""}</span></div>` : "";
    const holdTag = s.state === "보류" ? `<span class="chip red">보류</span>` : s.state === "확인" ? `<span class="chip green">확인함</span>` : "";
    return `<div class="item ${it.needs_check ? "check" : ""} ${s.opened && it.needs_check ? "opened" : ""}" data-id="${it.id}">
      <div class="it-row">
        <div class="it-text ${s.state === "수정" ? "edited" : ""}">${shownText}</div>
        ${labelChip(it.label)} ${holdTag}
      </div>
      ${editedText}
      ${it.kind === "med" ? `<div class="small muted">환자 진술: ${esc(it.statement)} <button class="linkbtn" data-rec="1">기록 보기</button></div>` : ""}
      ${it.kind === "rx_decision" && it.reasons?.length ? `<div class="small muted">이유: ${it.reasons.map(esc).join(" · ")}</div>` : ""}
      ${locked
        ? `<div class="actions"><button data-open="1">⚠ 확인 필요 · 열기</button></div>`
        : `<div class="q-area" hidden>${quotes(it.evidence || [])}</div>
           <div class="actions">
             ${(it.evidence || []).length ? `<button data-tr="1">📄 전사문</button>` : ""}
             <button data-act="확인" class="${s.state === "확인" ? "on" : ""}">확인</button>
             <button data-act="수정" class="${s.state === "수정" ? "on" : ""}">수정</button>
             <button data-act="보류" class="${s.state === "보류" ? "on hold" : ""}">보류</button>
           </div>`}
    </div>`;
  }

  function pending() {
    return all.filter((it) => it.needs_check && !st.items[it.id].opened).length;
  }

  function draw() {
    const holdChip = data.hold?.on ? `<span class="chip red">처방 연결 보류</span>` : "";
    const scopeChip = `<span class="chip">${esc(data.scope.final)} · ${esc(SCOPE_KO[data.scope.final])}</span>`;
    root.innerHTML = `
      <div class="d-head">
        <h2>${esc(p.name)} (${p.age}) ${esc((p.conditions || []).join("·"))} ${esc(p.visit_type)}</h2>
        <span class="chip green">✓ 문진 ${mins}분 완료</span>${scopeChip}${holdChip}
        ${data.flags?.guardian ? `<span class="chip amber">보호자 대답 포함</span>` : ""}
      </div>
      ${data.flags?.emergency ? `<div class="banner">🚨 응급 신호로 문진 중단: ${esc(data.flags.emergency_reason)} — 처방 지원 없음</div>` : ""}
      ${d.change ? `<div class="banner">⚠ 달라진 점 &nbsp; ${esc(d.change)}</div>` : ""}
      <div class="grid2">
        <div class="card">
          <h3>현병력 초안 <span class="muted small">· AI 작성 (${d.engine === "llm" ? "LLM" : "규칙"})</span></h3>
          ${d.items.map(itemHtml).join("")}
          ${d.not_asked?.length ? `<div class="small muted">묻지 못한 항목: ${d.not_asked.map(esc).join(", ")}</div>` : ""}
        </div>
        <div>
          <div class="card" style="margin-bottom:16px">
            <h3>이전 처방과 대조 <span class="muted small">${data.prior_visit ? esc(data.prior_visit.date) : "기록 없음"}</span></h3>
            ${d.meds.length ? d.meds.map(itemHtml).join("") : `<div class="muted">이전 처방이 없어 대조하지 않습니다.</div>`}
            ${d.rx ? itemHtml(d.rx) : ""}
          </div>
          ${d.patient_questions?.length ? `<div class="card" style="margin-bottom:16px"><h3>환자가 묻고 싶은 것</h3>
            ${d.patient_questions.map((q) => `<div class="item">${esc(q.text)} <span class="chip amber">의사 답변 필요</span></div>`).join("")}</div>` : ""}
          <div class="card small muted">범위 판단: ${(data.scope.reasons || []).map(esc).join(" · ")}
            ${data.hold?.reasons?.length ? `<br>보류 이유: ${data.hold.reasons.map(esc).join(" · ")}` : ""}</div>
        </div>
      </div>
      <div class="bottombar">
        <div class="msg" id="msg"></div>
        <button class="danger" id="b-hold">보류</button>
        <button class="primary" id="b-ok"></button>
      </div>`;
    bind();
    updateBar();
  }

  function updateBar() {
    const n = pending();
    const ok = root.querySelector("#b-ok");
    const msg = root.querySelector("#msg");
    const totalCheck = all.filter((it) => it.needs_check).length;
    if (mode === "individual") {
      ok.disabled = n > 0;
      ok.textContent = n > 0 ? "🔒 승인" : (opts.approveLabel || "승인");
      msg.textContent = n > 0 ? `🔒 확인 필요 ${n}건을 열어야 승인할 수 있어요` : "확인 필요 항목을 모두 열었어요";
    } else {
      ok.disabled = false;
      ok.textContent = opts.approveLabel || "일괄 승인";
      msg.textContent = `확인 필요 ${totalCheck}건 · 필요하면 항목을 열어 고칠 수 있어요`;
    }
  }

  function bind() {
    root.querySelectorAll(".item[data-id]").forEach((el) => {
      const id = el.dataset.id;
      const it = all.find((x) => x.id === id);
      el.querySelector("[data-open]")?.addEventListener("click", () => {
        st.items[id].opened = true;
        log({ type: "item_open", item_id: id });
        draw();
        const again = root.querySelector(`.item[data-id="${id}"] .q-area`);
        if (again && (it.evidence || []).length) { again.hidden = false; st.transcript_opens++; log({ type: "transcript_open", item_id: id, auto: true }); }
      });
      el.querySelector("[data-tr]")?.addEventListener("click", () => {
        const q = el.querySelector(".q-area");
        q.hidden = !q.hidden;
        if (!q.hidden) { st.transcript_opens++; log({ type: "transcript_open", item_id: id }); }
      });
      el.querySelector("[data-rec]")?.addEventListener("click", () => {
        st.record_opens++;
        log({ type: "record_open", item_id: id });
        showRecord();
      });
      el.querySelectorAll("[data-act]").forEach((b) => b.addEventListener("click", () => act(it, b.dataset.act, el)));
    });
    root.querySelector("#b-hold").onclick = () => opts.onHold?.(snapshot());
    root.querySelector("#b-ok").onclick = () => opts.onApprove?.(snapshot());
  }

  function act(it, a, el) {
    const s = st.items[it.id];
    if (a === "수정") {
      if (el.querySelector(".editbox")) return;
      const cur = s.edit_text || (it.kind === "med" ? `${it.drug} ${it.dose} ${it.freq}` : it.text);
      const box = h(`<div class="editbox">
        <textarea rows="2">${esc(cur)}</textarea>
        <div class="row">
          <select data-k style="width:auto"><option value="초안 교정">초안 교정 (AI가 잘못 적음)</option><option value="진료 판단">진료 판단 (내용을 바꾸기로 함)</option></select>
          <select data-r style="width:auto"><option value="">이유</option><option>기간</option><option>용량·수치</option><option>좌우·부위</option><option>빠진 내용</option><option>부정·의미 반대</option><option>약 변경</option><option>불필요</option><option>기타</option></select>
          <button class="primary" data-save>저장</button><button data-cancel>취소</button>
        </div></div>`);
      el.appendChild(box);
      box.querySelector("[data-cancel]").onclick = () => box.remove();
      box.querySelector("[data-save]").onclick = () => {
        s.state = "수정";
        s.edit_text = box.querySelector("textarea").value.trim();
        s.edit_kind = box.querySelector("[data-k]").value;
        s.reason = box.querySelector("[data-r]").value;
        s.opened = true;
        log({ type: "item_edit", item_id: it.id, text: s.edit_text, edit_kind: s.edit_kind, reason: s.reason });
        draw();
      };
      return;
    }
    s.state = s.state === a ? null : a;
    s.opened = true;
    log({ type: a === "보류" ? "item_hold" : "item_confirm", item_id: it.id, on: s.state === a });
    draw();
  }

  function showRecord() {
    const pv = data.prior_visit;
    const m = h(`<div class="modal-bg"><div class="modal">
      <h3>이전 진료 기록 (원본)</h3>
      ${pv ? `<div class="muted">${esc(pv.date)} · ${esc(pv.diagnosis)} · ${esc(pv.note || "")}</div>
        <table style="margin-top:10px"><thead><tr><th>약</th><th>용량</th><th>복용</th><th>일수</th></tr></thead>
        <tbody>${pv.prescriptions.map((r) => `<tr><td>${esc(r.drug)}</td><td>${esc(r.dose)}</td><td>${esc(r.freq)}</td><td>${r.days}</td></tr>`).join("")}</tbody></table>`
        : "기록 없음"}
      <div style="text-align:right;margin-top:14px"><button class="primary">닫기</button></div></div></div>`);
    m.querySelector("button").onclick = () => m.remove();
    document.body.appendChild(m);
  }

  function snapshot() {
    return {
      items: JSON.parse(JSON.stringify(st.items)),
      transcript_opens: st.transcript_opens,
      record_opens: st.record_opens,
      elapsed_ms: Date.now() - st.started,
      unopened_checks: pending(),
    };
  }

  draw();
  return { snapshot };
}
