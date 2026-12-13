import {PcmMicrophone, PcmPlayback, bytesToBase64, MAX_SOCKET_BUFFER_BYTES} from "./audio.js";

const $ = id => document.getElementById(id);
const terminal = new Set(["PROPOSAL_READY", "REFUSED", "ESCALATED", "EXPIRED", "CLOSED"]);
const transcriptLimit = 6000;
let capabilities = {mode: "offline"};
let session = null;
let view = null;
let socket = null;
let microphone = null;
let playback = new PcmPlayback();
let pendingInterrupt = null;
let speechFrames = 0;
let starting = false;
let endedByUser = false;

function notify(message, error = false) {
  $("message").textContent = message;
  $("message").classList.toggle("error", error);
}

function transcript(id, text) {
  if (typeof text !== "string" || !text.trim()) return;
  const panel = $(id);
  const item = document.createElement("p");
  item.textContent = text.slice(0, 2000);
  panel.append(item);
  while (panel.textContent.length > transcriptLimit || panel.children.length > 24) panel.firstChild.remove();
  panel.scrollTop = panel.scrollHeight;
}

function connected() { return socket?.readyState === WebSocket.OPEN; }

function send(message, quiet = false) {
  if (!connected()) {
    if (!quiet) notify("The connection is closed. Start a new session; confirmation is never replayed.", true);
    return false;
  }
  const text = JSON.stringify(message);
  if (socket.bufferedAmount + text.length > MAX_SOCKET_BUFFER_BYTES) {
    if (!quiet) notify("The connection is slow. Microphone audio was paused; text is still available.", true);
    return false;
  }
  socket.send(text);
  return true;
}

function questionText(question) {
  if (!question) return "No further useful question is available for this conversation.";
  if (question.prompt) return question.prompt;
  const phrases = {
    minimum: "What is the minimum quantity you need by the stated first deadline?",
    split: "Would a split delivery be acceptable?",
    delay: "What is the latest delivery bucket you could accept?",
    warehouse: "Would the named alternative warehouse be acceptable?",
    substitute: "Would the explicitly named product substitute be acceptable?"
  };
  return phrases[question.kind] || "Please review the selected question with the agent.";
}

function render(next) {
  if (!next || typeof next !== "object") return;
  const previous = view;
  view = next;
  if (pendingInterrupt && view.turn_id !== pendingInterrupt.turn) {
    pendingInterrupt.resolve();
    pendingInterrupt = null;
  }
  const active = connected() && !terminal.has(view.state);
  const changed = previous?.proposal_hash !== view.proposal_hash || previous?.turn_id !== view.turn_id;
  if (changed) $("reviewed").checked = false;
  $("state").textContent = String(view.state || "Connected").replaceAll("_", " ");
  $("question").textContent = questionText(view.question);
  $("readback").textContent = view.readback || "No candidate terms are awaiting confirmation.";
  const original = view.original_order || view.order || view.context?.order;
  if (original) $("original").textContent = JSON.stringify(original, null, 2);
  $("preview").textContent = view.preview ? JSON.stringify(view.preview, null, 2) : "No proposal yet.";
  const readbackReady = Boolean(view.proposal_hash && view.readback &&
    ["READBACK_PENDING", "CONFIRMATION_PENDING"].includes(view.state));
  $("reviewed").disabled = !active || !readbackReady;
  $("confirm").disabled = !active || !$("reviewed").checked || view.state !== "CONFIRMATION_PENDING";
  $("reject").disabled = !active || !readbackReady;
  $("text").disabled = $("send").disabled = !active;
  $("mic").disabled = $("interrupt").disabled = !active;
  $("mute").disabled = !microphone?.stream;
  $("resume-audio").disabled = !connected();
  $("end").disabled = !connected();
  const canContinue = Boolean(view.next_customer && terminal.has(view.state));
  $("continue").classList.toggle("hidden", !canContinue);
  $("continue").disabled = !canContinue || starting;
}

async function stopMicrophone(announce = true) {
  if (microphone) await microphone.stop();
  microphone = null;
  speechFrames = 0;
  $("mic").textContent = "Start microphone";
  $("mute").disabled = true;
  $("mute").textContent = "Mute";
  $("mute").setAttribute("aria-pressed", "false");
  if (announce && connected()) send({type: "audio_end", turn_id: view?.turn_id}, true);
}

async function cleanup({clearTranscripts = false} = {}) {
  await stopMicrophone(false);
  await playback.close();
  if (pendingInterrupt) {
    pendingInterrupt.resolve();
    pendingInterrupt = null;
  }
  if (clearTranscripts) {
    $("input-transcript").replaceChildren();
    $("output-transcript").replaceChildren();
  }
  $("mic").disabled = $("mute").disabled = $("send").disabled = $("text").disabled = true;
  $("interrupt").disabled = $("resume-audio").disabled = $("confirm").disabled = true;
  $("reviewed").disabled = $("reject").disabled = $("end").disabled = true;
}

async function interruptTurn() {
  playback.flush();
  $("reviewed").checked = false;
  $("confirm").disabled = true;
  if (!connected() || pendingInterrupt) return;
  const turn = view?.turn_id;
  let resolve;
  const done = new Promise(complete => { resolve = complete; });
  pendingInterrupt = {turn, resolve};
  send({type: "interrupt", turn_id: turn});
  const timer = setTimeout(() => {
    if (pendingInterrupt?.turn === turn) {
      pendingInterrupt.resolve();
      pendingInterrupt = null;
      notify("Interruption is awaiting the server. Review any new terms before confirming.");
    }
  }, 2000);
  await done;
  clearTimeout(timer);
}

function providerEvent(event) {
  if (!event || typeof event !== "object") return;
  if (event.turn_id !== undefined && event.turn_id !== null && view?.turn_id !== event.turn_id) return;
  if (event.kind === "interrupted") {
    playback.flush();
    $("confirm").disabled = true;
    $("reviewed").checked = false;
    return;
  }
  // Audio/transcripts from a cancelled turn cannot become a new answer or confirmation.
  if (event.kind === "audio") {
    try { playback.enqueue(event.audio_base64); }
    catch (error) { notify(error.message, true); }
  } else if (event.kind === "input_transcript") {
    transcript("input-transcript", event.text);
  } else if (["output_transcript", "text"].includes(event.kind)) {
    transcript("output-transcript", event.text);
  } else if (event.kind === "error" || event.kind === "goaway") {
    playback.flush();
    notify(event.message || event.text || "The provider stopped. End the session or continue with an explicitly offline session.", true);
  }
}

function handleMessage(message) {
  if (message.type === "state" || message.type === "ready") {
    if (message.view) render(message.view);
    $("connection").textContent = "Connected";
    if (view) render(view);
  } else if (message.type === "provider") {
    providerEvent(message.event);
  } else if (message.type === "error") {
    notify(message.message || "The operation was rejected safely. Please clarify or start a new session.", true);
  } else if (message.type === "closed") {
    socket?.close();
  }
}

async function connectSession(created) {
  session = {id: created.session_id, token: created.token};
  view = created.view;
  const scheme = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${scheme}//${location.host}/v1/voice/sessions/${encodeURIComponent(session.id)}/stream`);
  socket = ws;
  $("connection").textContent = "Connecting…";
  ws.onopen = () => {
    if (socket !== ws) return;
    // The scoped token is sent in the first frame, never in a URL or browser storage.
    send({type: "authenticate", token: session.token});
    render(view);
  };
  ws.onmessage = ({data}) => {
    if (socket !== ws || typeof data !== "string" || data.length > 100000) return;
    try { handleMessage(JSON.parse(data)); }
    catch { notify("The server sent an invalid event. End this session and use text fallback.", true); }
  };
  ws.onerror = () => notify("The connection could not be established. Check the local service and start a new session.", true);
  ws.onclose = async () => {
    if (socket !== ws) return;
    socket = null;
    $("connection").textContent = "Disconnected";
    await cleanup({clearTranscripts: true});
    $("start").disabled = false;
    for (const id of ["incident", "customer", "language"]) $(id).disabled = false;
    if (!endedByUser && !$("message").classList.contains("error")) notify("Connection closed. Start a new session; provider context and confirmation are not replayed.", true);
  };
}

async function startSession(continuing = false) {
  if (starting) return;
  if (capabilities.mode === "developer_free" && !$("external-ack").checked) {
    notify("Read and accept the external audio notice before starting a live session.", true);
    return;
  }
  starting = true;
  endedByUser = false;
  $("start").disabled = true;
  const previous = session;
  const nextCustomer = continuing ? view?.next_customer : $("customer").value;
  try {
    await stopMicrophone(false);
    if (socket) {
      const old = socket;
      endedByUser = true;
      await new Promise(resolve => {
        const timer = setTimeout(() => { old.close(); resolve(); }, 2000);
        old.addEventListener("close", () => { clearTimeout(timer); resolve(); }, {once: true});
        send({type: "end"}, true);
      });
      socket = null;
    }
    await cleanup({clearTranscripts: true});
    await playback.unlock();
    endedByUser = false;
    $("input-transcript").replaceChildren();
    $("output-transcript").replaceChildren();
    const request = {
      incident_id: $("incident").value, customer_id: nextCustomer,
      language: $("language").value, external_audio_ack: $("external-ack").checked
    };
    if (continuing && previous) {
      request.previous_session_id = previous.id;
      request.previous_token = previous.token;
    }
    const response = await fetch("/v1/voice/sessions", {method: "POST",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(request), signal: AbortSignal.timeout(10000)});
    if (!response.ok) {
      const errors = {429: "The local session budget is exhausted. End another session or wait for expiry.",
        403: "This local request was not authorized.", 503: "The requested provider is unavailable. Offline operation remains available."};
      throw new Error(errors[response.status] || "The scoped session could not be created. Check the selected customer and local configuration.");
    }
    const created = await response.json();
    if (!created.session_id || !created.token || !created.view) throw new Error("The server returned an incomplete session.");
    for (const id of ["incident", "customer", "language"]) $(id).disabled = true;
    if (nextCustomer) $("customer").value = nextCustomer;
    await connectSession(created);
    notify(capabilities.mode === "offline" ? "Offline scripted replay: use text to interpret a response. Microphone bytes are transport-only." : "Live processing enabled for this synthetic session. Exact browser confirmation is still required.");
  } catch (error) {
    $("start").disabled = false;
    notify(error.name === "TimeoutError" ? "Session creation timed out. No confirmation was applied." : error.message, true);
  } finally {
    starting = false;
  }
}

$("start").addEventListener("click", () => startSession());
$("continue").addEventListener("click", () => startSession(true));
$("end").addEventListener("click", async () => {
  endedByUser = true;
  send({type: "end"}, true);
  socket?.close();
  await cleanup({clearTranscripts: true});
  session = null;
  view = null;
  $("continue").classList.add("hidden");
  $("state").textContent = "CLOSED";
  notify("Conversation ended. Temporary browser transcripts were cleared; no order was executed.");
});

$("mic").addEventListener("click", async () => {
  if (microphone?.stream) {
    await stopMicrophone();
    $("permission").textContent = "Stopped";
    return;
  }
  try {
    await playback.unlock();
    microphone = new PcmMicrophone((buffer, rms) => {
      if (pendingInterrupt) return;
      speechFrames = playback.playing && rms > 0.035 ? speechFrames + 1 : 0;
      if (speechFrames >= 3) {
        interruptTurn();
        speechFrames = 0;
        return;
      }
      if (!send({type: "audio", data: bytesToBase64(buffer), turn_id: view?.turn_id}, true)) {
        stopMicrophone(false);
        notify("Microphone paused because the connection cannot keep up. Text fallback is available.", true);
      }
    }, message => {
      $("permission").textContent = "Device disconnected";
      $("mic").textContent = "Start microphone";
      $("mute").disabled = true;
      notify(message, true);
    });
    await microphone.start();
    $("permission").textContent = "Allowed";
    $("mic").textContent = "Stop microphone";
    $("mute").disabled = false;
    $("audio-info").textContent = `Device context ${microphone.context.sampleRate} Hz → mono PCM16 LE 16000 Hz input; 24000 Hz output.`;
  } catch (error) {
    const denied = ["NotAllowedError", "PermissionDeniedError"].includes(error.name);
    $("permission").textContent = denied ? "Denied" : "Unavailable";
    notify(denied ? "Microphone permission was denied. You can continue with text input." :
      "Microphone setup failed. Check the device or continue with text input.", true);
  }
});

$("mute").addEventListener("click", () => {
  if (!microphone) return;
  microphone.mute(!microphone.muted);
  $("mute").textContent = microphone.muted ? "Unmute" : "Mute";
  $("mute").setAttribute("aria-pressed", String(microphone.muted));
});
$("interrupt").addEventListener("click", interruptTurn);
$("resume-audio").addEventListener("click", () => playback.unlock().catch(error => notify(error.message, true)));
$("text-form").addEventListener("submit", async event => {
  event.preventDefault();
  const text = $("text").value.trim();
  if (!text || text.length > 2000) return;
  if (playback.playing) await interruptTurn();
  if (send({type: "text", text, turn_id: view?.turn_id})) {
    transcript("input-transcript", text);
    $("text").value = "";
    $("confirm").disabled = true;
    $("reviewed").checked = false;
  }
});
$("reviewed").addEventListener("change", () => {
  if ($("reviewed").checked && view?.proposal_hash && view.state === "READBACK_PENDING") {
    send({type: "readback_ack", proposal_hash: view.proposal_hash, turn_id: view.turn_id});
  }
  $("confirm").disabled = !$("reviewed").checked || view?.state !== "CONFIRMATION_PENDING";
});
$("confirm").addEventListener("click", () => {
  if ($("confirm").disabled || !view?.proposal_hash) return;
  $("confirm").disabled = true;
  send({type: "confirm", proposal_hash: view.proposal_hash,
    proposal_version: view.proposal_version, turn_id: view.turn_id});
});
$("reject").addEventListener("click", () => {
  $("reviewed").checked = false;
  $("confirm").disabled = true;
  send({type: "reject", turn_id: view?.turn_id});
});

window.addEventListener("pagehide", () => {
  if (connected()) send({type: "end"}, true);
  socket?.close();
  cleanup({clearTranscripts: true});
});

async function initialize() {
  try {
    const response = await fetch("/v1/voice/capabilities", {signal: AbortSignal.timeout(5000)});
    if (!response.ok) throw new Error();
    capabilities = await response.json();
    const live = capabilities.mode === "developer_free";
    $("mode").textContent = live ? "Live · developer_free" : "Offline · scripted replay";
    $("external-label").classList.toggle("hidden", !live);
    $("offline-note").classList.toggle("hidden", live);
    notify(live ? "Use synthetic speech only. Review the external processing notice before starting." :
      "Offline mode makes no Gemini requests. Start a scoped session to test text, read-back and confirmation.");
    if (navigator.permissions?.query) {
      try {
        const permission = await navigator.permissions.query({name: "microphone"});
        const update = () => { $("permission").textContent = permission.state === "prompt" ? "Not requested" : permission.state; };
        permission.onchange = update;
        update();
      } catch { /* Permission query is optional; getUserMedia still reports errors. */ }
    }
  } catch {
    $("mode").textContent = "Unavailable";
    $("start").disabled = true;
    notify("The local voice service is unavailable. Start FlexSetu and reload this page.", true);
  }
}

initialize();

// A workspace link only selects a synthetic participant. Start remains explicit.
const participant = new URLSearchParams(location.search).get("customer");
if ([...$("customer").options].some(option => option.value === participant)) {
  $("customer").value = participant;
}
