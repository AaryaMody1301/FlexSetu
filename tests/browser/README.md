# Voice browser verification

These tests make no Gemini calls. The audio unit script checks PCM encoding,
mono conversion, streaming resampling across 8/16/44.1/48/96 kHz, frame bounds,
playback queue limits and cleanup. It currently contains 16 assertions.

The Playwright script launches real headless Chromium, generates an ephemeral
48 kHz synthetic sine-wave microphone WAV, and starts local Uvicorn automatically.
It checks the actual AudioWorklet/PCM pipeline, permission denial, mute, barge-in,
cancelled turns, playback queue overflow, transport backpressure, device-ended
cleanup, safe text rendering, confirmation controls and a 375px mobile viewport.
Provider events in those tests are explicitly routed scripted events. A separate
browser flow uses the actual local backend to confirm A=20, continue with B=10,
and verify an independently solved, non-executable preview with zero weighted
unmet minimum and 60% original on-time fill. There are 16 browser checks, including retention of a safe provider error after disconnect.

This verifies browser audio transport and offline negotiation behavior. It does
not measure Gemini voice recognition, physical microphone quality or live latency.
The device-removal check dispatches the browser track-ended event deterministically;
it does not claim a physical USB device was disconnected.

Install Playwright as a scratch-only test tool, using an installed Chromium/Chrome:

```bash
npm install --prefix /tmp/flexsetu-browser-tools playwright@1.58.2 --no-audit --no-fund
node tests/browser/audio-unit.mjs
FLEXSETU_PLAYWRIGHT_MODULE=/tmp/flexsetu-browser-tools/node_modules/playwright/index.mjs \
FLEXSETU_TEST_PYTHON="$PWD/.venv/bin/python" \
FLEXSETU_CHROMIUM_EXECUTABLE=/usr/bin/chromium \
node tests/browser/voice-browser.mjs
```

On Windows PowerShell, point to an existing free Chrome/Chromium installation:

```powershell
$tools = Join-Path $env:TEMP "flexsetu-browser-tools"
npm install --prefix $tools playwright@1.58.2 --no-audit --no-fund
$env:FLEXSETU_PLAYWRIGHT_MODULE = Join-Path $tools "node_modules/playwright/index.mjs"
$env:FLEXSETU_TEST_PYTHON = (Resolve-Path ".venv/Scripts/python.exe").Path
$env:FLEXSETU_CHROMIUM_EXECUTABLE = "C:/Program Files/Google/Chrome/Application/chrome.exe"
node tests/browser/audio-unit.mjs
node tests/browser/voice-browser.mjs
```

Windows commands are documented, not claimed as executed. If no executable is
specified, the script searches common Linux Chromium/Chrome locations. Optional
`FLEXSETU_BROWSER_BASE_URL` uses an already running local app instead of starting
one. `FLEXSETU_BROWSER_ARTIFACTS` chooses a scratch directory; by default generated
WAV, screenshot and JSON evidence go under the system temporary directory. Never
commit generated microphone files or browser caches. No raw user speech is used.
