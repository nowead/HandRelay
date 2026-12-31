const $ = id => document.getElementById(id);
let state = null, refused = null, logName = "sim", recordsKey = "";

async function post(path, body) {
  refused = null;
  try {
    const r = await fetch(path, { method: "POST", body: JSON.stringify(body || {}) });
    if (!r.ok) refused = (await r.json()).error;
  } catch (e) { refused = "콘솔 서버에 닿지 않습니다."; }
  if (state) draw(state);
  else if (refused) { text("alert", refused); $("alert").hidden = false; }
}
const text = (id, value) => { if ($(id).textContent !== value) $(id).textContent = value; };
const dot = (id, kind) => { $(id).className = "dot " + kind; };
const signed = v => { const t = Math.abs(v).toFixed(3); return (t === "0.000" ? "" : v < 0 ? "−" : "+") + t; };
const ago = since => { const s = Math.max(0, Math.floor(Date.now() / 1000 - since)); return s < 60 ? s + "초" : Math.floor(s / 60) + "분 " + s % 60 + "초"; };

function stopText(p) {
  const cause = { hand_lost: "손 놓침", hand_jumped: "손 튐" }[p.reason] || "정지 요청";
  const at = Number.isFinite(p.requested) ? p.requested.toFixed(2) + "초" : "시각 오류";
  const prefix = cause + " " + at + " · ";
  if (p.stopped === null) {
    const detail = p.diagnostic?.message;
    return prefix + "정지 미확인" + (detail ? "\n" + detail : "");
  }
  return prefix + (p.stopped - p.last_input).toFixed(2) + "초 걸림";
}

let comparisonKey = "";
function drawComparison(result) {
  const key = JSON.stringify(result);
  if (key === comparisonKey) return;
  comparisonKey = key;
  $("comparison").hidden = !result;
  if (!result) return;

  const frame = result.first_input_difference, diff = result.first_event_difference;
  text("inputStatus", frame ? "손 입력 " + frame + "번째부터 차이" : "손 입력 일치");
  $("inputStatus").classList.toggle("different", !!frame);
  text("eventStatus", diff ? "이벤트 " + diff.index + "번째 차이" : "이벤트 순서·사유 일치");
  $("eventStatus").classList.toggle("different", !!diff);
  const at = e => e ? [e.type, e.reason, e.t.toFixed(3) + "초"].filter(Boolean).join(" ") : "기록 끝";
  $("eventDetail").hidden = !diff;
  if (diff) {
    const note = result.extra_stop_after_input ? " · 마지막 입력 이후 유실 정지 1건 추가" : "";
    text("eventDetail", "원본 " + at(diff.source) + " → 재시험 " + at(diff.replay) + note);
  }

  text("comparisonHint", frame
    ? "CSV에 기록된 손 입력값이나 순서가 달라 정지 시간을 비교하지 않습니다."
    : "첫 이벤트 차이 전까지 양쪽에서 확인한 정지 " + result.paired_stops + "건을 비교합니다. 마지막 유효 입력부터 실제 정지까지 걸린 시간입니다.");

  function row(label, m) {
    const tr = document.createElement("tr");
    const median = m.paired_median_ms === null ? "비교 불가" : Math.round(m.paired_median_ms) + " ms";
    [label, m.name, m.frames + "개", m.events + "개", m.opens + "회", m.confirmed + " / " + m.stops + "건", median]
      .forEach(value => tr.insertCell().textContent = value);
    return tr;
  }
  $("comparisonRows").replaceChildren(row("원본", result.source), row("재시험", result.replay));
  const issues = $("stopIssues");
  issues.replaceChildren();
  for (const [label, trial] of [["원본", result.source], ["재시험", result.replay]]) {
    for (const detail of trial.unconfirmed || []) {
      const li = document.createElement("li");
      li.textContent = label + " 정지 " + detail.index + " 미확인 · " + detail.message;
      issues.append(li);
    }
  }
  issues.hidden = issues.childElementCount === 0;
}

// 바닥 좌표계에서 +X는 위, +Y는 왼쪽이다. 한 격자는 0.1 m다.
const project = ([x, y]) => [240 - y * 280, 235 - x * 280];
let trail = [], lastSim = null;
function updateWorkspace(s) {
  const start = s.programs.sim.since;
  if (start !== lastSim || !s.gripper) trail = [];
  lastSim = start;
  const point = (id, coords) => {
    const pos = coords ? project(coords) : null;
    const shown = pos && pos[0] >= 0 && pos[0] <= 480 && pos[1] >= 0 && pos[1] <= 226;
    $(id).setAttribute("visibility", shown ? "visible" : "hidden");
    if (shown) $(id).setAttribute("transform", "translate(" + pos.join(" ") + ")");
    return shown;
  };
  if (s.workcell) {
    const [x,y] = project(s.workcell.goal), r = s.workcell.goal_half * 280;
    for (const [key,val] of Object.entries({x:x-r, y:y-r, width:2*r, height:2*r})) $("goal").setAttribute(key,val);
    $("goal").setAttribute("visibility","visible");
  }
  const grip = point("grip", s.gripper), block = point("block", s.block);
  if (s.gripper) {
    const p = project(s.gripper), t = performance.now();
    trail.push({t, p});
    trail = trail.filter(sample => t - sample.t < 8000);
  }
  $("trail").setAttribute("points", trail.map(sample => sample.p.join(",")).join(" "));
  const offscreen = [s.gripper && !grip && "집게", s.block && !block && "블록"].filter(Boolean);
  text("plotHint", offscreen.length ? offscreen.join(" · ") + " 위치가 표시 범위 밖입니다" :
    !s.gripper && !s.block ? "위치 수신 대기" : "");
}

function filterRecords() {
  const query = $("filter").value.trim().toLowerCase();
  const rows = Array.from($("records").rows);
  let found = 0;
  for (const row of rows) {
    row.hidden = !row.cells[0].textContent.toLowerCase().includes(query);
    if (!row.hidden) found++;
  }
  text("count", (query ? found + " / " : "") + rows.length);
  $("empty").hidden = found > 0;
  text("empty", rows.length ? "이름이 일치하는 기록이 없습니다." : "실험을 기록하면 여기에서 결과를 확인할 수 있습니다.");
}
$("filter").addEventListener("input", filterRecords);

function draw(s) {
  state = s;
  updateWorkspace(s);
  const { sim, hand, record } = s.programs, cam = s.camera, ready = sim.status === "on", idle = !s.task;
  dot("simDot", { on: "on", starting: "wait", failed: "bad" }[sim.status] || "");
  text("simText", { on: () => sim.since ? "실행 중 · " + ago(sim.since) : "실행 중", starting: () => "켜지는 중", failed: () => "멈춤 (코드 " + sim.code + ")" }[sim.status]?.() || "꺼짐");

  text("simOn", sim.status === "off" ? "켜기" : "다시 켜기"); $("simOff").hidden = sim.status === "off";

  const active = s.hand_event === "resume", waiting = { "stop hand_lost": "손을 놓쳐 멈춤", "stop hand_jumped": "손 위치가 튀어 멈춤" }[s.hand_event] || "대기";
  dot("handDot", { on: active ? "on" : "wait", failed: "bad" }[hand.status] || "");
  text("handText", s.hand_changed ? "코드가 바뀜. 하던 일이 끝나면 다시 켬" : hand.status === "on" ? active ? "조종 중" : waiting + ". 영상 창에서 Space" : hand.status === "failed" ? "멈춤 (코드 " + hand.code + ")" : "꺼짐");
  $("handOn").hidden = hand.status === "on"; $("handOff").hidden = !s.hand_wanted;
  $("handOn").textContent = hand.status === "failed" ? "다시 켜기" : "켜기";

  dot("camDot", !cam.alive ? "" : cam.open ? "on" : cam.wanted ? "wait" : cam.error ? "bad" : "");
  text("camText", !cam.alive ? "추적기 연결 대기 · up.sh 확인" : cam.open ? (cam.hand ? "손 보임" : "손 안 보임") + " · " + Math.round(cam.fps) + " fps" : cam.wanted ? "여는 중" : cam.error || "꺼짐");
  $("cam").textContent = cam.wanted ? "끄기" : "켜기"; $("cam").disabled = !cam.alive && !cam.wanted;

  ["gx", "gy", "gz"].forEach((id, i) => text(id, s.gripper ? signed(s.gripper[i]) : "–"));
  dot("servoDot", !ready ? "" : s.servo && s.servo.code !== 0 ? "wait" : "on");
  text("servoText", !ready ? "Servo 준비 전" : s.servo && s.servo.code !== 0 ? "Servo: " + s.servo.message : "Servo 정상");

  text("fingers", s.fingers === null ? "" : "손가락 사이 " + (s.fingers * 100).toFixed(1) + " cm");
  dot("blockDot", s.in_goal ? "on" : "");
  text("blockText", s.block ? (s.in_goal ? "목표 구역 안 · " : "") + s.block.map(signed).join(", ") + " m" : "");
  $("pickBtn").disabled = !ready || !idle || s.hand_wanted;
  text("pickHint", ready && s.hand_wanted ? "잠김: 손 제어가 켜져 있습니다. 손 제어를 끄세요." : "블록을 처음 자리로 돌린 뒤, 정해진 순서로 집어 목표 구역에 놓습니다.");
  $("pickHint").classList.toggle("locked", ready && s.hand_wanted);

  const recLabel = record.status === "failed" ? "기록 실패 · 프로그램 로그에서 기록을 확인하세요."
    : !s.recording ? "" : record.status === "starting" ? "○ 기록 준비 중 " + s.recording
    : "● 기록 중 " + s.recording + " · " + ago(record.since);
  text("rec", recLabel);
  text("busy", s.task ? "진행 중: " + s.task : "");
  text("recBtn", s.recording ? "기록 끝" : "기록 시작");
  $("recName").disabled = !!s.recording; $("recBtn").disabled = !idle || !(ready || s.recording);

  const why = sim.status === "off" ? "잠김: 시뮬레이터를 켜면 쓸 수 있습니다." : !ready ? "잠김: 시뮬레이터가 준비되면 쓸 수 있습니다." : s.hand_wanted ? "잠김: 손 제어가 켜져 있습니다. 손 제어를 끄세요." : s.recording && idle ? "잠김: 기록하는 중입니다. 위의 '기록 끝'을 누르세요." : "";
  text("expHint", why || "처음 자세 → 기록 시작 → 이동 → 기록 끝을 한 번에 합니다. 속도의 부호가 방향입니다.");
  $("expHint").classList.toggle("locked", !!why);
  $("expBtn").disabled = !!why || !idle;
  document.querySelectorAll(".idle").forEach(b => b.disabled = !idle || (b.classList.contains("ready") && !ready));

  const dead = [["시뮬레이터", sim], ["손 입력", s.programs.bridge], ["손 제어", hand], ["기록", record]].filter(p => p[1].status === "failed").map(p => p[0]);
  const message = refused || s.error || (dead.length ? dead.join(", ") + " 프로그램이 멈췄습니다. 아래 로그를 확인하세요." + (hand.status === "failed" ? " hand_teleop.py 를 고쳐 저장하면 다시 켭니다." : "") : "");
  text("alert", message); $("alert").hidden = !message;

  drawComparison(s.comparison);
  const key = JSON.stringify(s.records);
  if (key !== recordsKey) {
    recordsKey = key;
    $("records").replaceChildren(...s.records.map(r => {
      const tr = document.createElement("tr");
      const duration = Number.isFinite(r.seconds) ? r.seconds.toFixed(1) + "초" : "미확인";
      [r.name, new Date(r.time * 1000).toLocaleString("ko", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit", hour12: false }), duration, r.commands + "개", (r.stops || []).map(stopText).join("\n"), r.change ? r.change.map(signed).join(", ") : "없음"]
        .forEach(v => tr.insertCell().textContent = v);
      const last = tr.insertCell();
      if (r.can_replay) {
        const b = document.createElement("button");
        b.textContent = "재시험"; b.className = "idle ready"; b.onclick = () => post("/api/replay", { name: r.name });
        last.append(b);
      } else if (r.stops?.length) {
        last.textContent = r.replay_issue;
      }
      return tr;
    }));
    filterRecords();
  }
  document.querySelectorAll("#records button").forEach(b => {
    b.disabled = !idle || !!why;
    b.title = why;
  });
}

async function readLog() {
  document.querySelectorAll("[data-log]").forEach(b => b.setAttribute("aria-pressed", b.dataset.log === logName));
  try {
    const raw = await (await fetch("/api/log?name=" + logName)).text(), el = $("log");
    const shown = raw.replace(/\b(1\d{9})\.\d{6,9}\b/g, (_, t) => new Date(t * 1000).toLocaleTimeString("en-GB")) || "(아직 없음)";
    if (el.textContent !== shown) { const end = el.scrollTop + el.clientHeight > el.scrollHeight - 30; el.textContent = shown; if (end) el.scrollTop = el.scrollHeight; }
  } catch (e) { text("log", "로그를 불러오지 못했습니다."); }
}

document.addEventListener("click", e => {
  const b = e.target.closest("button"); if (!b) return;
  if (b.dataset.post) post(b.dataset.post);
  if (b.dataset.log) { logName = b.dataset.log; $("log").textContent = ""; readLog(); }
});
$("cam").onclick = () => post(state.camera.wanted ? "/api/camera/stop" : "/api/camera/start");
$("recForm").onsubmit = e => {
  e.preventDefault();
  if (!state) return;
  if (state.recording) return post("/api/record/stop");
  const d = new Date(), p = n => String(n).padStart(2, "0");
  post("/api/record/start", { name: $("recName").value.trim() || `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}` });
};
$("expForm").onsubmit = e => { e.preventDefault(); post("/api/experiment", { axis: $("axis").value, frame: $("frame").value, speed: +$("speed").value, seconds: +$("seconds").value }); };

const events = new EventSource("/api/events");
function connected(on) {
  text("link", on ? "연결됨" : "연결 끊김");
  $("link").classList.toggle("live", on);
  if (!on) {
    state = null;
    updateWorkspace({programs: {sim: {}}});
    document.querySelectorAll("button:not(.stop):not([data-log])").forEach(b => b.disabled = true);
  }
}
connected(false);
text("link", "연결 중");
events.onmessage = e => {
  connected(true);
  draw(JSON.parse(e.data));
};
events.onerror = () => { connected(false); $("alert").textContent = "콘솔 서버와 연결이 끊겼습니다. up.sh 로 다시 켜면 이어집니다."; $("alert").hidden = false; };
$("logs").addEventListener("toggle", () => { if ($("logs").open) readLog(); });
setInterval(() => { if ($("logs").open) readLog(); }, 1000);
