// 환자 키오스크: 질문을 크게 보여 주고(읽어 주고), 말·버튼·글자로 답을 받는다.
const app = document.getElementById("app");
let S = null;          // 세션
let Q = null;          // 현재 질문
let listening = false;
let rec = null;
let ttsOn = true;
let status = null;

const SR = window.SpeechRecognition || window.webkitSpeechRecognition;

async function init() {
  status = await API.get("/api/status").catch(() => null);
  const pid = qs("patient");
  if (!pid) return pickPatient();
  const r = await API.post("/api/sessions", { patient_id: pid, scenario_id: qs("scenario") });
  S = r.session; Q = r.question;
  render();
  if (qs("auto") && qs("scenario")) autoPlay(qs("scenario"));
}

async function pickPatient() {
  const ps = await API.get("/api/patients");
  app.innerHTML = `
    <div class="k-head"><b style="color:var(--blue)">PreVisit 대기 중 문진</b><a href="index.html">처음으로</a></div>
    <div class="k-q" style="margin-top:30px">접수하신 분을 골라 주세요</div>
    <div class="k-sub">실제 의원에서는 접수 번호로 자동 연결됩니다. (데모용 가상 환자)</div>
    <div class="k-opts">${ps.slice(0, 12).map((p) => `<button class="k-opt" data-id="${p.id}">${esc(p.name)} (${p.age})<div class="small muted">${esc(p.visit_type)} ${esc((p.conditions || []).join(", "))}</div></button>`).join("")}</div>`;
  app.querySelectorAll("[data-id]").forEach((b) => (b.onclick = () => (location.search = `?patient=${b.dataset.id}`)));
}

function speak(text) {
  if (!ttsOn || !window.speechSynthesis) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.lang = "ko-KR"; u.rate = 0.9;
  speechSynthesis.speak(u);
}

function render(echo) {
  if (S.status === "emergency") return renderEmergency();
  if (!Q) return renderDone();
  const p = Q.progress;
  const pct = p.total ? Math.round(((p.index - 1) / p.total) * 100) : 0;
  app.innerHTML = `
    <div class="k-head"><b style="color:var(--blue)">PreVisit 대기 중 문진</b>
      <span>${p.total ? `${p.index} / ${p.total}` : "시작"}</span></div>
    <div class="k-progress"><div style="width:${pct}%"></div></div>
    ${echo ? `<div class="k-echo">${esc(echo)}</div>` : ""}
    <div class="k-q">${esc(Q.text)}</div>
    <div class="k-sub">${esc(Q.sub || "말로 하거나, 아래에서 골라 주세요")}</div>
    <div class="k-opts">${Q.options.map((o, i) => `<button class="k-opt ${o.label === "잘 모르겠어요" ? "unknown" : ""}" data-i="${i}">${esc(o.label)}</button>`).join("")}</div>
    <button class="k-mic ${listening ? "on" : ""}" id="mic" title="말하기">🎙</button>
    <div class="k-heard" id="heard">${SR && status?.stt?.engine !== "off" ? (listening ? "듣고 있어요…" : "버튼을 누르고 말씀하세요") : "글자로 입력하거나 버튼을 골라 주세요"}</div>
    <div class="k-text"><input id="txt" placeholder="직접 입력 (보호자·직원 도움용)"><button class="primary" id="send">보내기</button></div>
    <div class="k-bottom">
      <button id="again">다시 말하기</button>
      <button id="skip">넘어갈게요</button>
      <button class="danger" id="staff">직원 부르기</button>
    </div>
    <div class="small muted" style="text-align:center;margin-top:10px">
      <label><input type="checkbox" id="tts" ${ttsOn ? "checked" : ""} style="width:auto"> 질문 읽어 주기</label>
    </div>`;
  app.querySelectorAll("[data-i]").forEach((b) => (b.onclick = () => {
    const o = Q.options[+b.dataset.i];
    b.classList.add("sel"); b.textContent = "✓ " + o.label;
    if (o.speak) return startListening();
    setTimeout(() => answer(o.value, "button"), 250);
  }));
  document.getElementById("mic").onclick = () => (listening ? stopListening() : startListening());
  document.getElementById("again").onclick = () => { stopListening(); startListening(); };
  document.getElementById("skip").onclick = () => answer("넘어갈게요", "button");
  document.getElementById("staff").onclick = callStaff;
  document.getElementById("send").onclick = () => { const v = document.getElementById("txt").value.trim(); if (v) answer(v, "text"); };
  document.getElementById("txt").onkeydown = (e) => { if (e.key === "Enter" && !e.isComposing) document.getElementById("send").click(); };
  document.getElementById("tts").onchange = (e) => (ttsOn = e.target.checked);
  speak(Q.text);
}

function startListening() {
  if (!SR) {
    document.getElementById("heard").textContent = "이 브라우저는 음성 인식을 지원하지 않아요. 버튼이나 글자로 답해 주세요.";
    return;
  }
  speechSynthesis?.cancel();
  rec = new SR();
  rec.lang = "ko-KR"; rec.interimResults = true; rec.continuous = false;
  let finalText = "";
  rec.onresult = (e) => {
    let t = "";
    for (const r of e.results) { t += r[0].transcript; if (r.isFinal) finalText = t; }
    document.getElementById("heard").textContent = "“" + t + "”";
  };
  rec.onerror = (e) => { document.getElementById("heard").textContent = "잘 못 들었어요. 다시 말하거나 버튼을 눌러 주세요. (" + e.error + ")"; };
  rec.onend = () => {
    listening = false;
    document.getElementById("mic")?.classList.remove("on");
    if (finalText.trim()) answer(finalText.trim(), "voice");
  };
  listening = true;
  document.getElementById("mic").classList.add("on");
  document.getElementById("heard").textContent = "듣고 있어요…";
  rec.start();
}

function stopListening() {
  if (rec) try { rec.stop(); } catch (_) {}
  listening = false;
}

let busy = false;
async function answer(text, source) {
  if (busy) return;
  busy = true;
  try {
    const r = await API.post(`/api/sessions/${S.id}/utterance`, { text, source });
    S = r.session; Q = r.question;
    let echo = "";
    if (r.event === "correction") echo = "고친 내용으로 바꿔 적었어요. 이어서 여쭤볼게요.";
    render(echo);
  } catch (e) {
    alert("오류: " + e.message);
  } finally {
    busy = false;
  }
}

function renderDone() {
  speak("다 됐어요. 진료실에서 선생님이 내용을 보고 진료하실 거예요.");
  app.innerHTML = `<div class="k-full">
    <div style="font-size:72px">✅</div>
    <h1>다 됐어요. 고맙습니다.</h1>
    <p>말씀하신 내용은 <b>선생님이 확인한 뒤에만</b> 기록에 남아요.<br>이름이 불리면 진료실로 들어가세요.</p>
    <div class="row" style="justify-content:center;margin-top:20px">
      <button id="fix">고칠 말이 있어요</button>
      <a href="kiosk.html"><button class="primary">처음 화면</button></a>
    </div></div>`;
  document.getElementById("fix").onclick = () => {
    const t = prompt("고칠 내용을 말씀해 주세요. (예: 아, 아니다. 3일 전이 아니라 그저께부터요)");
    if (t) answer(t.match(/아니/) ? t : "아, 아니다. " + t, "text");
  };
}

let ackTimer = null;
function renderEmergency() {
  speak("지금 바로 직원을 불렀어요. 그 자리에 앉아서 기다려 주세요.");
  app.innerHTML = `<div class="k-full red">
    <div style="font-size:72px">🚨</div>
    <h1>지금 바로 직원을 불렀어요</h1>
    <p>그 자리에 앉아서 기다려 주세요.<br>문진은 여기서 멈춥니다.</p>
    <p class="small muted">감지된 내용: ${esc(S.flags.emergency_reason)}</p>
    <div id="ack" class="k-echo" style="font-size:22px">직원에게 알림을 보냈어요…</div>
  </div>`;
  watchAck(S.alerts[S.alerts.length - 1]);
}

async function callStaff() {
  stopListening();
  const a = await API.post(`/api/sessions/${S.id}/call-staff`, { reason: "환자가 직원 호출 버튼을 누름" });
  const box = h(`<div class="k-full"><div style="font-size:64px">🔔</div><h1>직원을 불렀어요</h1>
    <div id="ack" class="k-echo" style="font-size:22px">직원에게 알림을 보냈어요…</div>
    <button id="back" style="font-size:20px;margin-top:16px">문진 계속하기</button></div>`);
  document.body.appendChild(box);
  box.querySelector("#back").onclick = () => { clearInterval(ackTimer); box.remove(); };
  watchAck(a.id);
}

function watchAck(aid) {
  clearInterval(ackTimer);
  const start = Date.now();
  const timeout = (status?.staff_ack_timeout || 30) * 1000;
  ackTimer = setInterval(async () => {
    const el = document.getElementById("ack");
    if (!el) return clearInterval(ackTimer);
    const all = await API.get("/api/alerts").catch(() => []);
    const a = all.find((x) => x.id === aid);
    if (a && a.acked_at) {
      el.textContent = "✓ 직원이 확인했어요. 곧 와요.";
      clearInterval(ackTimer);
    } else if (Date.now() - start > timeout) {
      el.innerHTML = "직원이 아직 확인하지 못했어요.<br><b>접수 창구에 바로 말씀해 주세요.</b> 많이 위급하면 <b>119</b>에 전화하세요.";
    }
  }, 2000);
}

// 시나리오 자동 재생 (발표 데모용)
async function autoPlay(sid) {
  const sc = await API.get(`/api/scenarios/${sid}`);
  const corr = Object.fromEntries((sc.corrections || []).map((c) => [c.after_slot, c.text]));
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  ttsOn = false;
  const say = async (text) => {
    const t = document.getElementById("txt");
    if (!t) return;
    t.value = "";
    for (const ch of text) { t.value += ch; await wait(25); }
    await wait(500);
    await answer(text, "scenario");
    await wait(900);
  };
  await wait(800);
  await say(sc.opening);
  let guard = 0;
  while (Q && S.status !== "emergency" && guard++ < 30) {
    const slot = Q.slot;
    await say(sc.answers?.[slot] || "글쎄요, 잘 모르겠어요.");
    if (corr[slot]) { await say(corr[slot]); delete corr[slot]; }
  }
}

init();
