/* GUTS: frontend */
(() => {
"use strict";
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];

/* ---------------- Icons (inline SVG, no external deps) ---------------- */
const ICONS = {
  spark:'<path d="M10 3l2.5 6.5L19 12l-6.5 2.5L10 21l-2.5-6.5L1 12l6.5-2.5zM19 2v6M16 5h6"/>',
  volume:'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',
  "volume-off":'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="m22 9-6 6M16 9l6 6"/>',
  plus:'<path d="M12 5v14M5 12h14"/>',
  grid:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  mic:'<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v4"/>',
  send:'<path d="M5 12h14M13 6l6 6-6 6"/>',
  x:'<path d="M18 6 6 18M6 6l12 12"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  news:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 8h10M7 12h10M7 16h6"/>',
  camera:'<path d="M4 7h3l2-3h6l2 3h3v13H4z"/><circle cx="12" cy="13" r="4"/>',
  smile:'<circle cx="12" cy="12" r="9"/><path d="M8 14s1.5 2 4 2 4-2 4-2M9 9h.01M15 9h.01"/>',
  "vol-down":'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M16 12h5"/>',
  "vol-up":'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M16 12h5M18.5 9.5v5"/>',
  mute:'<path d="M11 5 6 9H3v6h3l5 4z"/><path d="m22 9-6 6M16 9l6 6"/>',
  play:'<path d="m7 4 13 8-13 8z"/>',
  prev:'<path d="M19 20 9 12l10-8zM5 19V5"/>',
  next:'<path d="m5 4 10 8-10 8zM19 5v14"/>',
  globe:'<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/>',
  code:'<path d="m8 6-6 6 6 6M16 6l6 6-6 6"/>',
  doc:'<path d="M14 3H6v18h12V7z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
  branch:'<circle cx="6" cy="5" r="2"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="7" r="2"/><path d="M6 7v10M18 9c0 5-6 4-12 8"/>',
  mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
  slides:'<rect x="3" y="4" width="18" height="12" rx="1.5"/><path d="M12 16v4M8 20h8"/>',
  image:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>',
  type:'<path d="M4 7V5h16v2M12 5v14M9 19h6"/>',
  lock:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
  moon:'<path d="M20 14A8 8 0 1 1 10 4a6 6 0 0 0 10 10z"/>',
  refresh:'<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7"/>',
  power:'<path d="M12 3v9M6.3 7a8 8 0 1 0 11.4 0"/>',
  cloud:'<path d="M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 9a4.5 4.5 0 0 0 1 9z"/>',
  pin:'<path d="M12 21s7-6.2 7-12a7 7 0 0 0-14 0c0 5.8 7 12 7 12z"/><circle cx="12" cy="9" r="2.5"/>',
  trash:'<path d="M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3"/>',
  float:'<rect x="2" y="4" width="20" height="16" rx="3"/><rect x="11" y="11" width="8" height="6" rx="1.5" fill="currentColor"/>',
  stop:'<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
  download:'<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
};
function paintIcons(root = document) {
  root.querySelectorAll("i[data-icon]:not([data-done])").forEach(el => {
    el.innerHTML = `<svg viewBox="0 0 24 24">${ICONS[el.dataset.icon] || ""}</svg>`;
    el.dataset.done = "1";
  });
}
function setIcon(el, name) { el.dataset.icon = name; delete el.dataset.done; paintIcons(el.parentNode); }
paintIcons();

// Decorative orbit. The signal represents state, never microphone amplitude.
$("#orbit").innerHTML = Array.from({length: 44}, (_, i) => {
  const angle = i * 180 / 44;
  const radius = 91 + 15 * Math.sin(angle * Math.PI / 30);
  return `<ellipse rx="${radius}" ry="67" transform="rotate(${angle})"/>`;
}).join("");

/* ---------------- Elements & state ---------------- */
if (!window.io) {
  $("#statusText").textContent = "Connection library unavailable";
  $("#heroSub").textContent = "Socket.IO failed to load. Reload when the client is available.";
  $$("button").forEach(b => b.disabled = true);
  $("#composer").addEventListener("submit", e => e.preventDefault());
  return;
}
const socket = io();
const stage = $("#stage"), chat = $("#chat"), input = $("#input");
const reactor = $("#reactor"), sendBtn = $("#sendBtn"), micBtn = $("#micBtn");
const voiceBtn = $("#voiceBtn");
let busy = false, voiceOn = false, typingRow = null;
let connection = "Connecting...", working = false, audio = false, audioAvailable = false;
let wakeState = "off", wakePhrase = "", wakeProblem = "", listening = false;
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let recog = null, cancelled = false;
let desktopMic = false, micMode = "off", canWake = false, hasModel = false;
let draftToken = "", draftText = "", localDraft = false;
let pending = false, floating = null, lastAnswer = "", approval = null;
const micActive = () => micMode !== "off";
const connected = () => connection === "";
const occupied = () => busy || working;


/* ---------------- Safe mini-markdown ---------------- */
const esc = s => (s || "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function inline(s) {
  return s
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<em>$2</em>")
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>');
}
function md(text) {
  const parts = esc(text).split(/```[\w-]*\n?([\s\S]*?)```/g);
  let html = "";
  parts.forEach((part, i) => {
    if (i % 2) { html += `<pre><code>${part.replace(/\n$/, "")}</code></pre>`; return; }
    let list = null;
    const close = () => { if (list) { html += `</${list}>`; list = null; } };
    let para = [];
    const flush = () => { if (para.length) { html += `<p>${inline(para.join("<br>"))}</p>`; para = []; } };
    part.split("\n").forEach(line => {
      const ul = line.match(/^\s*[-*•]\s+(.*)/), ol = line.match(/^\s*\d+[.)]\s+(.*)/), h = line.match(/^#{1,4}\s+(.*)/);
      if (ul || ol) {
        flush();
        const t = ul ? "ul" : "ol";
        if (list !== t) { close(); html += `<${t}>`; list = t; }
        html += `<li>${inline((ul || ol)[1])}</li>`;
      } else if (h) { flush(); close(); html += `<h3>${inline(h[1])}</h3>`; }
      else if (!line.trim()) { flush(); close(); }
      else { close(); para.push(line); }
    });
    flush(); close();
  });
  return html;
}

/* ---------------- Chat rendering ---------------- */
const AVATAR = `<span class="emblem avatar" role="img" aria-label="Guts"></span>`;
function startChat() { stage.classList.add("chatting"); }
function scrollDown() { chat.scrollTop = chat.scrollHeight; }

function addUser(text) {
  startChat();
  const row = document.createElement("div");
  row.className = "msg user";
  row.innerHTML = `<div class="body">${esc(text)}</div>`;
  chat.appendChild(row); scrollDown();
}

function addBot(r) {
  startChat();
  removeTyping(); endStream();
  const row = document.createElement("div");
  row.className = "msg bot";
  let html = r.reply ? md(r.reply) : "";
  const files = r.files || [], images = r.images || [];
  if (files.length || images.length) {
    html += `<div class="attach">` +
      images.map(n => `<a href="/outputs/${encodeURIComponent(n)}" target="_blank"><img src="/outputs/${encodeURIComponent(n)}" alt="Generated image"></a>`).join("") +
      files.filter(n => !/\.png$|\.jpe?g$/i.test(n) || !images.includes(n)).map(fileCard).join("") +
      `</div>`;
  }
  if (r.sources?.length) {
    const links = r.sources.map(source => {
      if (!/^https:\/\//i.test(source.url)) return "";
      return '<a href="' + esc(source.url) + '" target="_blank" rel="noopener noreferrer">' + esc(source.title) + '</a>';
    });
    html += '<div class="sources" aria-label="Search sources">' + links.join("") + '</div>';
  }
  if (r.feedback_id) html += '<div class="ratings"><button data-rate="1">Helpful</button><button data-rate="-1">Not helpful</button></div>';
  if (r.papers) html += "<ol>" + r.papers.map(p => "<li>" + esc(p.title) + "</li>").join("") + "</ol>";
  if (r.draft && !r.confirm && !micActive()) html += `<pre style="white-space:pre-wrap">${esc(r.draft)}</pre><button class="btn copy-draft">Copy draft</button>`;
  if (r.action === "prompt") html += '<button class="btn edit-prompt">Edit prompt</button>';
  if (r.confirm && !r.voice_review) {
    html += `<div class="confirm">
      <button class="btn danger" data-approve="1">Approve</button>
      <button class="btn ghost" data-approve="0">Cancel</button></div>`;
  }
  if (!micActive() && r.tools && r.tools.length) html += `<div class="meta">used: ${[...new Set(r.tools)].map(t => esc(t.replace(/_/g, " "))).join(", ")}</div>`;
  row.innerHTML = `${AVATAR}<div class="body">${html}</div>`;
  if (r.feedback_id) row.querySelectorAll("[data-rate]").forEach(b => b.addEventListener("click", () => {
    if (!connected()) return;
    socket.emit("rate_answer", { id:r.feedback_id, reward:Number(b.dataset.rate) }, ok => {
      b.parentNode.textContent = ok ? "Feedback saved" : "Rating unavailable";
    });
  }));
  if (r.draft && !r.confirm && !micActive()) {
    row.querySelector(".copy-draft").addEventListener("click", async () => {
      try { await navigator.clipboard.writeText(r.draft); toast("Draft", "Copied."); }
      catch { toast("Draft", "Select the draft and press Ctrl+C."); }
    });
  }
  if (r.action === "prompt") {
    row.querySelector(".edit-prompt").addEventListener("click", () => {
      if (input.value.trim() && input.value.trim() !== r.original) {
        toast("Draft", "Save or clear your draft first."); return;
      }
      input.value = r.reply.replace(/\s*\n\s*/g, " ");
      input.focus();
    });
  }
  if (r.confirm && !r.voice_review) {
    row.querySelectorAll("[data-approve]").forEach(b => b.addEventListener("click", () => {
      if (!connected() || occupied()) return;
      clearConfirmation();
      setBusy(true); showTyping();
      socket.emit("confirm_action", { id: r.confirm.id, approve: b.dataset.approve === "1", session: r.session });
    }));
  }
  chat.appendChild(row); scrollDown();
}

function fileCard(name) {
  const ext = (name.split(".").pop() || "").slice(0, 4);
  const url = `/outputs/${encodeURIComponent(name)}`;
  return `<a class="file-card" href="${url}?dl=1"><span class="ext">${esc(ext)}</span><span>${esc(name)}</span></a>`;
}

function showTyping() {
  if (typingRow) return;
  startChat();
  typingRow = document.createElement("div");
  typingRow.className = "msg bot";
  typingRow.innerHTML = `${AVATAR}<div class="body"><span class="typing"><span></span><span></span><span></span></span></div>`;
  chat.appendChild(typingRow); scrollDown();
}
function removeTyping() { if (typingRow) { typingRow.remove(); typingRow = null; } }

/* words appear while Guts is still thinking of the rest */
let streamRow = null, streamText = "", streamFrame = 0;
function onDelta(piece) {
  if (piece === null) { endStream(); return; }
  if (!streamRow) {
    removeTyping(); startChat();
    streamRow = document.createElement("div");
    streamRow.className = "msg bot streaming";
    streamRow.setAttribute("aria-hidden", "true");
    streamRow.innerHTML = `${AVATAR}<div class="body"></div>`;
    chat.appendChild(streamRow);
  }
  streamText += piece;
  if (!streamFrame) streamFrame = requestAnimationFrame(() => {
    streamFrame = 0;
    if (streamRow) { streamRow.querySelector(".body").innerHTML = md(streamText); scrollDown(); }
  });
}
function endStream() { if (streamRow) streamRow.remove(); streamRow = null; streamText = ""; }

/* live view of Guts working on the screen: every action is a knot on a thread */
const runs = {};
const RUN_LABEL = { started: "Working on your screen", done: "Finished", failed: "Couldn't finish",
                    ask: "Needs your answer", confirm: "Review", stopped: "Stopped" };
function onOperator(d) {
  let card = runs[d.run];
  if (!card) {
    if (d.state !== "started") return;
    removeTyping(); endStream(); startChat();
    card = runs[d.run] = document.createElement("div");
    card.className = "run";
    card.innerHTML = `<div class="run-head"><span class="run-dot"></span><b></b><span class="run-goal">${esc(d.goal)}</span></div><ol class="thread"></ol>`;
    chat.appendChild(card);
  }
  card.dataset.state = d.state;
  card.hidden = d.state !== "started";
  card.querySelector("b").textContent = RUN_LABEL[d.state] || d.state;
  setWorking(d.state === "started");
  scrollDown();
}
function onStep(d) {
  if (!pending) { lastAnswer = d.text; updateFloat(); }
  const card = runs[d.run];
  if (!card) return;
  const li = document.createElement("li");
  li.textContent = d.text;
  card.querySelector(".thread").appendChild(li);
  scrollDown();
}
function refresh() {
  const ready = connected();
  const active = ready && (audio || occupied() || micActive() || listening || pending);
  const wake = {
    starting: "Starting microphone...",
    waiting: "Paused during reply or task",
    transcribing: "Transcribing...",
    collecting: "Listening",
    unheard: "Please repeat that",
    listening: "Listening for a command",
    thinking: "Processing voice command",
    sleeping: wakePhrase ? `Wake word on - "${wakePhrase}"` : "Wake listener idle",
    error: "Wake listener stopped"
  }[wakeState] || "Wake word off";
  const label = connection || (working ? "Working on your screen" :
    listening ? "Browser mic listening" : audio ? "Voice output active" :
    busy ? "Thinking..." : pending ? "Awaiting confirmation" :
    !["off", "sleeping"].includes(wakeState) ? wake : "Ready");
  if ($("#statusText").textContent !== label) $("#statusText").textContent = label;
  $("#statusDot").className = ready ? "dot on" : "dot off";
  const wakeLabel = !ready ? "Commands unavailable" : micMode === "conversation" ?
    (audio ? "Conversation on - speaking" : "Conversation on - " + wake) :
    micActive() ? wake : wakeProblem || (desktopMic ? "Mic off - click to talk" : wake);
  if ($("#wakeInfo").textContent !== wakeLabel) $("#wakeInfo").textContent = wakeLabel;
  $("#wakeInfo").title = wakeProblem;
  $("#modelInfo").hidden = !ready;
  $("#heroSub").textContent = connection ? "Waiting for the local assistant to connect." :
    listening ? "Speak now to add to your draft. Review it before sending." :
    micMode === "conversation" ? ($("#patientMode").checked ? "Say Guts, go ahead when ready." : "Speak naturally. I\u2019ll wait for a pause.") :
    wakeState === "listening" ? "Listening for your next command." :
    wakeState === "sleeping" && wakePhrase ? `Say "${wakePhrase}" or type a command below.` :
    desktopMic ? "Click the mic to talk with me, or type a message." :
    SR ? "Type a command or use the browser microphone." : "Type a command to get started.";
  reactor.classList.toggle("listening", listening || wakeState === "listening");
  reactor.classList.toggle("busy", audio || occupied() || wakeState === "thinking");
  document.body.classList.toggle("working", working);
  document.body.classList.toggle("busy", occupied());
  document.body.classList.toggle("audio", audio);
  document.body.classList.toggle("stoppable", active);
  $("#stopBtn").disabled = $("#drawerStop").disabled = !active;
  $("#wakeBtn").disabled = !ready || !canWake || micActive() || occupied() || listening;
  $("#dictateBtn").disabled = !ready || !SR || micActive() || occupied() || listening;
  $("#refineBtn").disabled = !ready || occupied() || !hasModel || listening;
  sendBtn.disabled = !ready || occupied() || listening;
  $("#newChatBtn").disabled = !ready || occupied();
  for (const b of $$(".chip, [data-tool], #remForm button")) b.disabled = !ready || occupied() || listening;
  voiceBtn.disabled = !ready || !audioAvailable;
  voiceBtn.setAttribute("aria-pressed", String(voiceOn && audioAvailable));
  $("#replyMode").textContent = !ready ? "Chat audio" : !audioAvailable ? "Audio unavailable" :
    voiceOn ? "Chat audio on" : "Chat audio off";
  micBtn.disabled = !ready || (!micActive() && (!desktopMic && !SR || occupied()));
  micBtn.classList.toggle("on", listening || micActive());
  micBtn.setAttribute("aria-pressed", String(listening || micActive()));
  micBtn.title = micActive() ? "Stop conversation (Esc)" :
    listening ? "Finish dictation (Esc to discard)" :
    desktopMic ? "Start ongoing conversation with Google transcription (Alt+M)" :
    SR ? "Dictate once (Alt+M)" : "Microphone unavailable. Type a command.";
  micBtn.setAttribute("aria-label", micBtn.title);
  $("#micHint").hidden = !SR && !desktopMic;
  $("#voicePreset").disabled = !ready || audio || occupied();
  const canFinish = ready && draftToken && !occupied() && wakeState !== "transcribing";
  $("#patientMode").disabled = micActive();
  $("#voiceFinish").disabled = !canFinish;
  $("#voiceDiscard").disabled = !ready || !draftToken;
  updateFloat();
}
function setWorking(on) { working = on; refresh(); }
function setBusy(on) { busy = on; refresh(); }
function cancelMic() {
  if (!listening) return;
  cancelled = true;
  recog.abort();
}
function clearConfirmation() {
  approval = null;
  pending = false;
  $$(".confirm").forEach(panel => panel.remove());
}
function preview(d) {
  draftToken = d.id || "";
  draftText = d.text || "";
  localDraft = Boolean(d.local || d.missed);
  $("#voiceGuide").hidden = $("#reviewLocal").hidden = !localDraft;
  $("#voiceGuide").textContent = d.missed ? "Missed some words. Check transcript." : localDraft ? "Check offline transcript" : "";
  $("#voiceDraft").hidden = !draftToken;
  $("#voiceWords").textContent = draftText;
  $("#voiceWords").scrollTop = $("#voiceWords").scrollHeight;
  refresh();
}
function finishVoice(choice) {
  if (!connected() || !draftToken || (choice === "finish" && $("#voiceFinish").disabled)) return;
  const id = draftToken;
  $("#voiceFinish").disabled = true;
  socket.emit("voice_draft", {id, choice}, ok => {
    if (!ok && id === draftToken) refresh();
  });
}
$("#voiceFinish").addEventListener("click", () => finishVoice("finish"));
$("#voiceDiscard").addEventListener("click", () => finishVoice("discard"));
socket.on("voice_preview", preview);
function stopNow() {
  preview({});
  cancelMic();
  clearConfirmation();
  if (connected()) socket.emit("stop");
  refresh();
}

/* ---------------- Sending ---------------- */
function send(text) {
  text = (text || "").trim();
  if (!connected() || listening) return;
  if ((occupied() || audio || micActive() || pending) && /^(stop|ruko|ruk jao|cancel)( guts)?[.!]?$/i.test(text)) { input.value = ""; stopNow(); return; }
  if (!text || occupied()) return;
  clearConfirmation();
  addUser(text);
  if (input.value.trim() === text) input.value = "";
  setBusy(true); showTyping();
  socket.emit("send_command", { text });
}
function runTool(name, args) {
  if (!connected() || occupied()) return;
  closeDrawer();
  setBusy(true); showTyping();
  socket.emit("quick_tool", { name, args: args || {} });
}

$("#stopBtn").addEventListener("click", stopNow);
$("#drawerStop").addEventListener("click", () => { closeDrawer(); stopNow(); });
$("#wakeBtn").addEventListener("click", () => { closeDrawer(); socket.emit("start_voice", {mode:"wake", manualFinish:!!$("#patientMode").checked}); });
$("#refineBtn").addEventListener("click", () => {
  if (!input.value.trim()) { input.focus(); toast("Prompt", "Type an instruction to improve first."); return; }
  send("Improve prompt: " + input.value.trim());
});
$("#composer").addEventListener("submit", e => { e.preventDefault(); send(input.value); });
$$(".chip").forEach(c => c.addEventListener("click", () => send(c.dataset.cmd)));

/* ---------------- Socket events ---------------- */
function offline() {
  connection = "Disconnected";
  preview({});
  cancelMic();
  wakeState = micMode = "off";
  pending = false;
  busy = working = audio = false;
  removeTyping();
  endStream();
  $$(".confirm").forEach(panel => panel.remove());
  refresh();
}
socket.on("connect_error", offline);
socket.on("disconnect", offline);
socket.on("ready", s => { connection = ""; renderState(s); });
socket.on("audio_state", d => { audio = d.active; refresh(); });
socket.on("state", s => renderState(s));
socket.on("reply", r => {
  clearConfirmation();
  approval = r.voice_review ? null : r.confirm || null;
  lastAnswer = r.action === "clear" ? "" : (r.reply || "");
  pending = Boolean(approval);
  setBusy(false);
  if (!r.reply && !(r.files || []).length && !(r.images || []).length) { removeTyping(); endStream(); return; }
  if (r.action === "clear") { lastAnswer = ""; updateFloat(); chat.innerHTML = ""; stage.classList.remove("chatting"); removeTyping(); toast("Chat", r.reply); return; }
  addBot(r);
});
socket.on("delta", d => onDelta(d.text));
socket.on("operator", onOperator);
socket.on("step", onStep);
/* spoken commands from the "wake up Guts" listener */
socket.on("heard", d => { clearConfirmation(); addUser(d.text); setBusy(true); showTyping(); });
socket.on("voice_state", d => {
  if (d.mode === "off") preview({});
  renderState({wake:d});
  if (d.mode === "off" && !d.problem) { clearConfirmation(); refresh(); }
  if (d.problem) toast("Voice", d.problem);
});
socket.on("cursor_error", d => toast("Cursor", d.message));
socket.on("reminder_fired", d => {
  toast("Reminder", d.task);
  addBot({ reply: `**Reminder:** ${d.task}` });
  if ("Notification" in window && Notification.permission === "granted") new Notification("Guts reminder", { body: d.task });
});

socket.on("voice_choice", d => { $("#voicePreset").value = d.preset; });
$("#voicePreset").addEventListener("change", () => {
  socket.emit("voice_preset", $("#voicePreset").value, ok => {
    if (!ok) { socket.emit("get_state"); toast("Voice", "Wait for speech to finish, then choose again."); }
  });
});
function renderState(s) {
  if (s.voice_preset) $("#voicePreset").value = s.voice_preset;
  if (typeof s.neural_voice === "boolean") $("#voiceChoice").hidden = !s.neural_voice;
  if (typeof s.work_summary === "string") {
    const note = $("#workSummary");
    note.textContent = s.work_summary;
    note.hidden = !s.work_summary;
  }
  if (s.wake) {
    if (s.wake.mode) micMode = s.wake.mode;
    else if (["off", "error"].includes(s.wake.state)) micMode = "off";
    wakePhrase = s.wake.phrase || "";
    wakeProblem = s.wake.problem || "";
    wakeState = s.wake.state || "off";
  }
  if (typeof s.desktop_mic === "boolean") desktopMic = s.desktop_mic;
  if (typeof s.wake_enabled === "boolean") canWake = s.wake_enabled;
  if (s.llm) {
    hasModel = Boolean(s.online);
    $("#modelInfo").textContent = s.online ? s.llm.split(":").pop() : "Basic commands only";
    for (const b of $$("[data-model]")) b.hidden = !s.online;
    for (const b of $$("[data-basic]")) b.hidden = s.online;
  }
  if (typeof s.audio_active === "boolean") audio = s.audio_active;
  if (typeof s.audio_available === "boolean") audioAvailable = s.audio_available;
  if (typeof s.voice === "boolean") {
    voiceOn = s.voice;
    voiceBtn.classList.toggle("active", voiceOn);
    setIcon(voiceBtn.querySelector("i"), voiceOn ? "volume" : "volume-off");
  }
  if (s.outputs) {
    $("#filesCount").textContent = s.outputs.length || "";
    $("#filesList").innerHTML = s.outputs.length ? s.outputs.map(f => {
      const url = `/outputs/${encodeURIComponent(f.name)}`;
      return `<li><span class="ext-badge">${esc(f.kind)}</span>
        <span class="grow"><a class="title" href="${url}" target="_blank" title="${esc(f.name)}">${esc(f.name)}</a>
        <span class="sub">${new Date(f.ts * 1000).toLocaleString()}</span></span>
        <a class="icon-btn small" href="${url}?dl=1" title="Download"><i data-icon="download"></i></a></li>`;
    }).join("") : `<li class="empty">No files yet</li>`;
  }
  if (s.reminders) {
    $("#remCount").textContent = s.reminders.length || "";
    $("#remList").innerHTML = s.reminders.length ? s.reminders.map(r =>
      `<li><i data-icon="clock"></i><span class="grow"><span class="title">${esc(r.task)}</span><span class="sub">in ${esc(r.in)}</span></span></li>`
    ).join("") : `<li class="empty">No pending reminders</li>`;
  }
  if (s.memory) {
    $("#memList").innerHTML = s.memory.length ? s.memory.map(m =>
      `<li><span class="grow"><span class="title">${esc(m.key)}</span><span class="sub">${esc(m.value)}</span></span>
       <button class="icon-btn small" data-forget="${esc(m.key)}" title="Forget"><i data-icon="trash"></i></button></li>`
    ).join("") : `<li class="empty">Nothing saved yet</li>`;
  }
  paintIcons($("#drawer"));
  refresh();
}

/* ---------------- Drawer ---------------- */
const drawer = $("#drawer");
function openDrawer() {
  drawer.showModal();
  if (connected()) socket.emit("get_state");
}
function closeDrawer() { drawer.close(); }
function toggleDrawer() { drawer.open ? closeDrawer() : openDrawer(); }
$("#drawerBtn").addEventListener("click", toggleDrawer);
$("#drawerClose").addEventListener("click", closeDrawer);
drawer.addEventListener("click", e => {
  if (e.target === drawer && e.clientX < drawer.getBoundingClientRect().left) closeDrawer();
});

$$(".tab").forEach(t => t.addEventListener("click", () => {
  $$(".tab").forEach(x => { x.classList.toggle("active", x === t); x.setAttribute("aria-pressed", String(x === t)); });
  $$(".pane").forEach(p => p.classList.toggle("active", p.dataset.pane === t.dataset.tab));
}));

$$(".tile[data-tool]").forEach(b => b.addEventListener("click", () => {
  runTool(b.dataset.tool, b.dataset.args ? JSON.parse(b.dataset.args) : {});
}));
$$(".tile[data-fill]").forEach(b => b.addEventListener("click", () => {
  closeDrawer();
  input.value = b.dataset.fill;
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}));

$("#remForm").addEventListener("submit", e => {
  e.preventDefault();
  const task = $("#remTask").value.trim(), mins = parseInt($("#remMins").value, 10) || 15;
  if (!task || !connected() || occupied() || listening) return;
  $("#remTask").value = "";
  closeDrawer();
  send(`remind me to ${task} in ${mins} minutes`);
});

$("#memList").addEventListener("click", e => {
  const b = e.target.closest("[data-forget]");
  if (b && connected()) socket.emit("forget", { key: b.dataset.forget });
});

/* ---------------- Top actions ---------------- */
voiceBtn.addEventListener("click", () => socket.emit("set_voice", { enabled: !voiceOn }));
$("#newChatBtn").addEventListener("click", () => {
  clearConfirmation();
  lastAnswer = "";
  updateFloat();
  socket.emit("clear_chat");
  chat.innerHTML = "";
  stage.classList.remove("chatting");
  input.focus();
});

/* ---------------- Keyboard ---------------- */
document.addEventListener("keydown", e => {
  if (e.isComposing || e.repeat) return;
  if (e.ctrlKey && e.key === ".") { e.preventDefault(); toggleDrawer(); return; }
  if (drawer.open) return; // native Escape and focus restoration
  // A disabled submit button prevents implicit form submission during screen work.
  if (e.ctrlKey && e.key === "Enter" && e.target === input) {
    e.preventDefault();
    $("#refineBtn").click();
    return;
  }
  if (e.key === "Enter" && e.target === input && occupied()) {
    e.preventDefault();
    send(input.value);
    return;
  }
  if (e.key === "Escape") {
    if (listening) cancelMic();
    else if (occupied() || audio || micActive() || pending) stopNow();
  }
  if (e.altKey && e.key.toLowerCase() === "m") { e.preventDefault(); micBtn.click(); }
  if (e.key === "/" && !e.ctrlKey && !e.altKey && !e.metaKey && !e.target.matches("input, textarea, [contenteditable]")) {
    e.preventDefault();
    input.focus();
  }
});

/* ---------------- Toasts ---------------- */
function toast(title, text) {
  const t = document.createElement("div");
  t.className = "toast";
  t.innerHTML = `<b>${esc(title.toUpperCase())}</b>${esc(text)}`;
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 6000);
}

/* ---------------- Browser mic (Web Speech API) ---------------- */
if (SR) {
  recog = new SR();
  recog.lang = document.body.dataset.sttLang || "hi-IN";
  recog.interimResults = true;
  recog.continuous = false;
  recog.onstart = () => { if (!cancelled) { listening = true; refresh(); } };
  recog.onresult = e => {
    if (cancelled || !connected()) return;
    const res = e.results[e.results.length - 1];
    const text = res[0].transcript;
    if (res.isFinal) {
      listening = false;
      refresh();
      input.value = (input.value + " " + text).trim();
      input.focus();
      toast("Mic", "Added to your draft. Review before sending.");
    } else $("#input").placeholder = text;
  };
  const placeholder = input.placeholder;
  recog.onend = () => { input.placeholder = placeholder; listening = false; refresh(); };
  recog.onerror = e => {
    if (e.error !== "aborted") toast("Browser mic", e.error + ". You can still type.");
  };
}
function dictate() {
  if (!recog) return;
  if (listening) { recog.stop(); return; }
  cancelled = false;
  try { recog.start(); }
  catch (_) { toast("Browser mic", "Could not start. Try again or type a command."); }
}
$("#dictateBtn").addEventListener("click", () => { closeDrawer(); dictate(); });
micBtn.addEventListener("click", () => {
  if (micActive()) stopNow();
  else if (listening || !desktopMic) dictate();
  else socket.emit("start_voice", {mode:"conversation", manualFinish:!!$("#patientMode").checked});
});

// The mini view shares the main socket and microphone owner. Opening it never starts audio.
function updateFloat() {
  if (!floating || floating.closed) return;
  const d = floating.document, get = id => d.getElementById(id);
  if (!get("state")) return;
  d.body.classList.toggle("live", micActive() || audio || occupied());
  get("state").textContent = $("#statusText").textContent;
  const response = draftToken ? (localDraft ? "Check transcript. " : "") + draftText : lastAnswer || (micActive() ? "Listening" : "What would you like to do?");
  if (get("answer").textContent !== response) get("answer").textContent = response;
  get("talk").disabled = micBtn.disabled;
  get("talk").textContent = micActive() ? "End" : "Talk";
  get("halt").disabled = $("#stopBtn").disabled;
  get("ask").disabled = sendBtn.disabled;
  get("choices").hidden = !(draftToken ? localDraft : (pending && approval)) || !connected() || occupied();
  get("yes").textContent = draftToken ? "Use transcript" : "Approve";
  get("yes").disabled = draftToken ? $("#voiceFinish").disabled : false;
  get("no").textContent = draftToken ? "Discard" : "Cancel";
}
const floatBtn = $("#floatBtn");
floatBtn.hidden = !window.documentPictureInPicture;
floatBtn.addEventListener("click", async () => {
  if (floating && !floating.closed) { floating.close(); return; }
  try {
    const mini = await window.documentPictureInPicture.requestWindow({width:410, height:255});
    floating = mini;
    const d = mini.document;
    d.title = "GUTS";
    const css = d.createElement("link");
    css.rel = "stylesheet"; css.href = new URL("/static/css/float.css", window.location.href).href;
    d.head.appendChild(css);
    d.body.innerHTML = '<header><img alt=""><strong>Guts</strong><span id="light"></span><span role="status" id="state"></span></header>' +
      '<div id="answer" aria-live="polite" tabindex="0"></div>' +
      '<nav id="choices" hidden><button id="yes">Approve</button><button id="no">Cancel</button></nav>' +
      '<form><button type="button" id="talk">Talk</button><input placeholder="Ask Guts" aria-label="Ask Guts" autocomplete="off"><button type="submit" id="ask">Send</button><button type="button" id="halt">Stop</button></form>';
    d.querySelector("img").src = new URL("/static/guts.svg", window.location.href).href;
    d.querySelector("#talk").onclick = () => micBtn.click();
    d.querySelector("#halt").onclick = stopNow;
    d.querySelector("form").onsubmit = event => {
      event.preventDefault();
      const box = d.querySelector("input");
      if (!sendBtn.disabled && box.value.trim()) { send(box.value); box.value = ""; }
    };
    for (const id of ["yes", "no"]) d.getElementById(id).onclick = () => {
      if (draftToken) { finishVoice(id === "yes" ? "finish" : "discard"); return; }
      if (!pending || !approval || !connected() || occupied()) return;
      const key = approval.id;
      clearConfirmation(); setBusy(true); showTyping();
      socket.emit("confirm_action", { id:key, approve:id === "yes" });
    };
    d.addEventListener("keydown", e => { if (e.key === "Escape") stopNow(); });
    mini.addEventListener("pagehide", () => {
      if (floating === mini) { floating = null; floatBtn.setAttribute("aria-pressed", "false"); }
    });
    floatBtn.setAttribute("aria-pressed", "true");
    updateFloat();
  } catch { toast("Floating window", "Couldn't open the mini view in this browser."); }
});
const notifications = $("#notifications");
if ("Notification" in window && Notification.permission === "default") {
  notifications.hidden = false;
  notifications.addEventListener("click", async () => {
    const result = await Notification.requestPermission();
    notifications.hidden = result !== "default";
    toast("Notifications", result === "granted" ? "Enabled" : "Browser notifications are off.");
  });
}
$$(".tab").forEach(t => t.setAttribute("aria-pressed", String(t.classList.contains("active"))));
refresh();
input.focus();
})();
