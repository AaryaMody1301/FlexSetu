# FlexSetu · Local judge kit

Open **pitch.html** in a browser for the seven-slide overview. Scroll or use
Page Down. **walkthrough.md** gives a two-minute demo and fallback steps.
The three Phase 7 evidence files are historical measured results. They include
the seven-policy CSV, the safety checks and the detailed summary.

## Run the application

Use a trusted copy of the kit and compare the ZIP's SHA-256 with the value
provided separately before extraction. Unzip into a fresh private directory.
Use Python 3.12 and uv 0.13.9. The first setup downloads open-source Python
dependencies from a package registry. Later launches use the installed local
environment. No Node, database, microphone, Google account or API key is needed.

From the extracted directory on Linux

```bash
python3.12 start.py --verify
python3.12 start.py --check
python3.12 start.py
```

Windows PowerShell

```powershell
py -3.12 start.py --verify
py -3.12 start.py --check
py -3.12 start.py
```

Use each command only after the previous one succeeds. Verification compares
file hashes with the enclosed manifest. It detects damage and cannot authenticate
an untrusted publisher. Check mode installs the locked application into a new
local .flexsetu directory and prints the replay as JSON. Starting without
options also serves the workspace on http://127.0.0.1:8765/ and the text demo
on http://127.0.0.1:8765/voice. Keep the terminal open. Press Ctrl+C to stop.

Run only on a trusted local computer. Never expose this synthetic application
publicly. If port 8765 is occupied, use check mode. For an interrupted setup,
extract again to a new location. Do not move a created Python environment.
Keeping the original ZIP lets you repeat the installation. Initial setup
needs network access or a populated package cache.

Repository and full PostgreSQL verification instructions are at
https://github.com/AaryaMody1301/FlexSetu. The manifest records the exact
source commit. Hosted Enterprise and live inference are disabled in this kit.
