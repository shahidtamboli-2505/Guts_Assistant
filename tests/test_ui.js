// Run with node --test tests/test_ui.js. No browser, microphone, or network.
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const read = file => fs.readFileSync(path.join(__dirname, "..", file), "utf8");
const template = read("templates/index.html");

function page(mic = false, pip = undefined) {
  const handlers = {}, sent = [], elements = {};
  const io = () => ({
    on(name, fn) { handlers[name] = fn; },
    emit(name, payload) { sent.push([name, payload]); }
  });
  function element() {
    return {
      value: "", dataset: {}, classList: { add() {}, toggle() {}, remove() {} },
      addEventListener(key, fn) { this[key] = fn; },
      setAttribute(key, value) { this[key] = value; },
      querySelector: () => ({ dataset: {}, parentNode: document }),
      querySelectorAll: () => [], appendChild() {}, remove() {}, focus() {},
      showModal() { this.open = true; }, close() { this.open = false; }
    };
  }
  for (const [, id] of template.matchAll(/ id="([^"]+)"/g)) elements[id] = element();
  const document = {
    ...element(), body: element(), createElement: element,
    querySelector(selector) {
      const result = elements[selector.slice(1)];
      assert.ok(result, selector);
      return result;
    }
  };
  let recognition;
  class Recognition {
    constructor() { recognition = this; }
    start() { this.onstart(); }
    abort() { this.onend(); }
  }
  const window = { io, documentPictureInPicture: pip, location:{ href:"http://localhost/" }, SpeechRecognition: mic ? Recognition : undefined };
  vm.runInNewContext(read("static/js/app.js"), { document, io, window, URL, setTimeout() {} });
  const ready = () => handlers.ready({
    wake: { state: "sleeping", phrase: "hello test" },
    llm: "offline", online: false, voice: true, audio_available: true
  });
  return { ...elements, handlers, sent, ready, recognition,
    submit: () => elements.composer.submit({ preventDefault() {} }),
    key: (key, mods) => document.keydown({ key, preventDefault() {}, ...mods }) };
}

test("typed commands work without browser speech and never queue during disconnect", () => {
  const p = page();
  p.ready();
  assert.equal(p.micBtn.disabled, true);
  assert.equal(p.sendBtn.disabled, false);
  assert.match(p.heroSub.textContent, /hello test/);
  p.input.value = " time ";
  p.submit();
  assert.equal(p.sent[0][0], "send_command");
  assert.equal(p.sent[0][1].text, "time");
  p.input.value = "draft";
  p.submit();
  p.handlers.disconnect();
  p.submit();
  assert.equal(p.input.value, "draft");
  assert.equal(p.statusText.textContent, "Disconnected");
  p.ready();
  assert.equal(p.sent.length, 1);
});

test("voice output remains stoppable after a reply and wake updates", () => {
  const p = page();
  p.ready();
  p.handlers.audio_state({active: true});
  p.handlers.reply({reply: "Hello"});
  p.handlers.voice_state({state: "thinking"});
  assert.equal(p.statusText.textContent, "Voice output active");
  assert.equal(p.stopBtn.disabled, false);
  p.key("Escape");
  assert.equal(p.sent[0][0], "stop");
  p.handlers.audio_state({active: false});
  p.handlers.voice_state({state: "listening"});
  assert.match(p.statusText.textContent, /Listening/);
  p.key(".", {ctrlKey:true});
  assert.ok(p.drawer.open);
  p.key("Escape");
  assert.equal(p.sent.at(-1)[0], "get_state");
});

test("dictation preserves a typed draft and ignores late cancelled results", () => {
  const p = page(true);
  p.ready();
  p.input.value = "draft";
  const result = Object.assign([{ transcript: "words" }], { isFinal:true });
  p.key("m", {altKey:true});
  assert.equal(p.micBtn["aria-pressed"], "true");
  p.recognition.onresult({results:[result]});
  assert.equal(p.input.value, "draft words");
  p.recognition.onend();
  p.micBtn.click();
  p.key("Escape");
  p.recognition.onresult({results:[result]});
  assert.equal(p.input.value, "draft words");
  assert.equal(p.sent.length, 0);
});

test("Enter during screen work accepts stop without submitting another command", () => {
  const p = page();
  p.ready();
  p.handlers.operator({run:"demo", state:"started", goal:"demo"});
  assert.equal(p.statusText.textContent, "Working on your screen");
  p.input.value = "another command";
  p.key("Enter", {target:p.input});
  assert.equal(p.sent.length, 0);
  p.input.value = "stop";
  p.key("Enter", {target:p.input});
  assert.equal(p.sent[0][0], "stop");
});

test("desktop conversation needs an explicit click and survives multiple turns", () => {
  const p = page();
  p.handlers.ready({desktop_mic:true, audio_available:true, wake:{mode:"off", state:"off"}});
  assert.equal(p.sent.length, 0);
  assert.equal(p.micBtn.disabled, false);
  p.micBtn.click();
  assert.equal(p.sent[0][0], "start_voice");
  assert.equal(p.sent[0][1].mode, "conversation");
  for (let i = 0; i < 2; i++) {
    p.handlers.voice_state({mode:"conversation", state:"listening"});
    assert.match(p.statusText.textContent, /Listening/);
    assert.equal(p.stopBtn.disabled, false);
    p.handlers.heard({text:"hi"});
    p.handlers.reply({reply:"Hello"});
    assert.equal(p.micBtn["aria-pressed"], "true");
  }
  p.key("Escape");
  assert.equal(p.sent.at(-1)[0], "stop");
  p.handlers.voice_state({mode:"off",state:"off"});
  assert.equal(p.micBtn["aria-pressed"], "false");
  p.handlers.disconnect();
  p.ready();
  assert.equal(p.sent.length, 2);
});

test("refine requests a draft without submitting the original command", () => {
  const p = page();
  p.handlers.ready({llm:"test", online:true});
  p.input.value = "open a chat";
  p.key("Enter", {ctrlKey:true, target:p.input});
  assert.equal(p.sent[0][1].text, "Improve prompt: open a chat");
  assert.equal(p.input.value, "open a chat");
});

test("saved work is plain text and clearing state hides it", () => {
  const p = page();
  p.ready();
  p.handlers.state({ work_summary: "<topic> / 2 papers found" });
  assert.equal(p.workSummary.hidden, false);
  assert.equal(p.workSummary.textContent, "<topic> / 2 papers found");
  p.handlers.state({ work_summary: "" });
  assert.equal(p.workSummary.hidden, true);
  assert.equal(p.sent.length, 0);
});

test("floating view shares the socket and approval is single-use", async () => {
  const parts = {};
  const part = key => parts[key] ||= { value:"", classList:{toggle() {}} };
  const mini = { document:{
    head:{appendChild() {}}, body:part("body"), createElement:part,
    getElementById:part, querySelector:part, addEventListener() {}
  }, addEventListener() {} };
  const p = page(false, {requestWindow:async () => mini});
  p.ready();
  await p.floatBtn.click();
  assert.equal(p.floatBtn["aria-pressed"], "true");
  assert.equal(p.sent.length, 0);
  p.handlers.reply({reply:"Send this to Alex?", confirm:{id:"once"}});
  assert.equal(parts.answer.textContent, "Send this to Alex?");
  assert.equal(parts.choices.hidden, false);
  parts.yes.onclick();
  parts.yes.onclick();
  assert.equal(p.sent.length, 1);
  assert.equal(p.sent[0][0], "confirm_action");
  assert.equal(p.sent[0][1].id, "once");
  parts["#halt"].onclick();
  assert.equal(p.sent.at(-1)[0], "stop");
});

test("no floating button without browser support", () => {
  const p = page();
  assert.equal(p.floatBtn.hidden, true);
});

test("ordinary transcript has no command buttons and offline transcript needs review", () => {
  const p = page();
  p.handlers.ready({desktop_mic:true, wake:{mode:"conversation",state:"collecting"}});
  p.handlers.voice_preview({text:"Open WhatsApp and type", id:"draft-one"});
  assert.equal(p.voiceDraft.hidden, false);
  assert.equal(p.voiceWords.textContent, "Open WhatsApp and type");
  assert.equal(p.sent.length, 0);
  assert.equal(p.reviewLocal.hidden, true);
  p.handlers.voice_preview({text:"Offline", id:"fallback", local:true});
  assert.equal(p.reviewLocal.hidden, false);
  p.voiceFinish.click();
  assert.equal(p.sent[0][0], "voice_draft");
  assert.equal(p.sent[0][1].choice, "finish");
  p.handlers.voice_state({state:"off",mode:"off"});
  assert.equal(p.voiceDraft.hidden, true);
});

test("browser recognition never submits on silence", () => {
  const p = page(true);
  p.ready();
  p.micBtn.click();
  p.recognition.onresult({results:[Object.assign([{transcript:"open chrome"}], {isFinal:true})]});
  assert.equal(p.input.value, "open chrome");
  assert.equal(p.sent.length, 0);
});
