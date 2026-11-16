// 사용자 실험 진행: 참가자 선택 → 블록마다 (설명 → 연습 → 케이스 4개 → 설문) → 끝
const app = document.getElementById("app");
let PLAN = null, PID = null;
const backup = [];

function send(event) {
  const ev = { ...event, client_t: new Date().toISOString() };
  backup.push(ev);
  try { localStorage.setItem(`previsit-exp-${PID}`, JSON.stringify(backup)); } catch (_) {}
  return API.post("/api/experiment/log", { participant: PID, event: ev }).catch(() => {
    document.getElementById("prog").textContent = "⚠ 서버 저장 실패 — 마지막에 결과 파일을 꼭 받아 주세요";
  });
}

function start() {
  const pre = qs("p");
  app.innerHTML = `<div class="card" style="max-width:720px;margin:0 auto">
    <h2>실험 안내</h2>
    <p>여러분은 <b>동네 의원의 의사</b> 역할입니다. 환자가 대기실 키오스크에서 말한 내용을 AI가 정리해 <b>진료 기록 초안</b>을 만들었습니다.</p>
    <ul>
      <li>초안에는 <b>틀린 부분이 섞여 있을 수 있습니다.</b> 틀린 곳을 찾으면 <b>수정</b>을 눌러 고치고, 다 봤으면 <b>승인</b>하세요.</li>
      <li>각 문장 옆 <b>📄 전사문</b>을 누르면 환자가 실제로 한 말을, 약 옆 <b>기록 보기</b>를 누르면 지난번 처방 원본을 볼 수 있습니다.</li>
      <li>실제 진료처럼, 너무 오래 붙잡고 있지 말고 평소 속도로 검토해 주세요. 시간이 기록됩니다.</li>
      <li>화면 두 가지를 차례로 씁니다. 화면마다 연습 1개 + 실제 4개, 끝나면 짧은 설문이 있습니다. (전체 약 20~25분)</li>
      <li>모든 환자·기록은 <b>가상</b>입니다. 이름·연락처 같은 개인정보는 받지 않고, 클릭과 수정 기록만 저장합니다.</li>
    </ul>
    <label>참가자 번호 (연구자가 알려 준 번호)</label>
    <select id="pid" style="margin:6px 0 14px">${["P1", "P2", "P3", "P4", "P5", "P6", "DEMO"].map((p) => `<option ${p === pre ? "selected" : ""}>${p}</option>`).join("")}</select>
    <label class="row"><input type="checkbox" id="agree" style="width:auto"> 위 내용을 이해했고 실험에 참여합니다.</label>
    <div style="text-align:right;margin-top:14px"><button class="primary" id="go">시작</button></div>
  </div>`;
  document.getElementById("go").onclick = async () => {
    if (!document.getElementById("agree").checked) return alert("참여 동의에 체크해 주세요.");
    PID = document.getElementById("pid").value;
    PLAN = await API.get(`/api/experiment/plan/${PID}`);
    send({ type: "session_start", ua: navigator.userAgent, w: innerWidth, h: innerHeight });
    runBlock(0);
  };
}

function runBlock(bi) {
  if (bi >= PLAN.blocks.length) return finish();
  const b = PLAN.blocks[bi];
  document.getElementById("prog").textContent = `${PID} · 화면 ${bi + 1} 안내`;
  const desc = b.mode === "individual"
    ? "<b>‘확인 필요’ 표시가 붙은 항목을 모두 열어 봐야</b> 승인 버튼이 풀립니다."
    : "항목을 열지 않아도 <b>바로 일괄 승인</b>할 수 있습니다. 필요하면 항목을 열어 고칠 수 있습니다.";
  app.innerHTML = `<div class="card" style="max-width:720px;margin:0 auto">
    <h2>화면 ${bi + 1} / ${PLAN.blocks.length}: ${esc(b.mode_ko)}</h2>
    <p>${desc}</p>
    <p>먼저 <b>연습 케이스 1개</b>로 화면을 익힌 뒤, 실제 케이스 ${b.cases.length}개를 검토합니다.</p>
    <div style="text-align:right"><button class="primary" id="go">연습 시작</button></div></div>`;
  document.getElementById("go").onclick = () => runCase(bi, -1);
}

function runCase(bi, ci) {
  const b = PLAN.blocks[bi];
  const practice = ci < 0;
  const c = practice ? b.practice : b.cases[ci];
  document.getElementById("prog").textContent = `${PID} · 화면 ${bi + 1} · ${practice ? "연습" : `${ci + 1} / ${b.cases.length}`}`;
  app.innerHTML = practice ? `<div class="banner amber">연습 케이스입니다. 버튼을 자유롭게 눌러 보세요. (기록은 점수에 들어가지 않습니다)</div><div id="rv"></div>` : `<div id="rv"></div>`;
  window.scrollTo(0, 0);
  const meta = { case_id: c.case_id, mode: b.mode, block: bi + 1, practice };
  send({ type: "case_start", ...meta });
  const end = (action) => (snap) => {
    send({ type: "case_end", action, ...meta, ...snap });
    if (practice) return runCase(bi, 0);
    if (ci + 1 < b.cases.length) return runCase(bi, ci + 1);
    likert(bi);
  };
  renderReview(document.getElementById("rv"), c, {
    mode: b.mode,
    log: (e) => send({ ...e, ...meta }),
    onApprove: end("approve"),
    onHold: end("hold"),
  });
}

function likert(bi) {
  const b = PLAN.blocks[bi];
  app.innerHTML = `<div class="card" style="max-width:720px;margin:0 auto">
    <h2>설문: ${esc(b.mode_ko)} 화면</h2>
    <p class="muted">1 = 전혀 아니다 · 7 = 매우 그렇다</p>
    ${PLAN.likert.map((q) => `<div style="margin:14px 0"><div>${esc(q.text)}</div>
      <div class="likert">${[1, 2, 3, 4, 5, 6, 7].map((v) => `<label><input type="radio" name="${q.id}" value="${v}"><span>${v}</span></label>`).join("")}</div></div>`).join("")}
    <label>이 화면에서 좋았던 점·불편했던 점 (자유롭게)</label>
    <textarea id="free" rows="3"></textarea>
    <div style="text-align:right;margin-top:14px"><button class="primary" id="go">다음</button></div></div>`;
  document.getElementById("go").onclick = () => {
    const ans = {};
    for (const q of PLAN.likert) {
      const v = document.querySelector(`input[name="${q.id}"]:checked`);
      if (!v) return alert("모든 문항에 답해 주세요.");
      ans[q.id] = +v.value;
    }
    send({ type: "likert", block: bi + 1, mode: b.mode, answers: ans, comment: document.getElementById("free").value });
    runBlock(bi + 1);
  };
}

function finish() {
  send({ type: "session_end" });
  document.getElementById("prog").textContent = `${PID} · 완료`;
  app.innerHTML = `<div class="card" style="max-width:720px;margin:0 auto;text-align:center">
    <div style="font-size:56px">🙏</div><h2>실험이 끝났습니다. 참여해 주셔서 고맙습니다.</h2>
    <p>결과는 자동으로 저장되었습니다. 혹시 모를 상황에 대비해 아래 버튼으로 기록 파일을 받아 연구자에게 보내 주시면 더 안전합니다.</p>
    <button id="dl">기록 파일 받기 (${PID}.json)</button></div>`;
  document.getElementById("dl").onclick = () => {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify({ participant: PID, events: backup }, null, 1)], { type: "application/json" }));
    a.download = `previsit-${PID}.json`;
    a.click();
  };
}

start();
