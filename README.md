# TDAMx

> A local-first, multi-provider AI agent platform for Linux, Mac, windows and Termux — with a full desktop GUI, a compact chat widget, and a keyboard-only terminal client that all share the same configuration, conversations, and API keys.

<p align="center">
  <em>Plan, execute, verify — on your own machine, with your own keys.</em>
</p>

---

## Table of Contents

- [What it is](#what-it-is)
- [The three apps](#the-three-apps)
- [Features](#features)
- [Requirements](#requirements)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Using `app.py` — full GUI](#using-apppy--full-gui)
- [Using `buddyapp.py` — chat widget](#using-buddyapppy--chat-widget)
- [Using `terminal.py` — CLI](#using-terminalpy--cli)
- [Shared data & settings](#shared-data--settings)
- [Providers & API keys](#providers--api-keys)
- [Agents](#agents)
- [Tools](#tools)
- [Security model](#security-model)
- [Configuration reference](#configuration-reference)
- [Troubleshooting](#troubleshooting)
- [Contributing](#contributing)
- [License](#license)

---

## What it is

**TDAMx AI Agent Manager 2027** is a single-machine AI automation platform. It turns a large language model (OpenAI, Anthropic, Gemini, DeepSeek, Groq, OpenRouter, Mistral, or any OpenAI-compatible endpoint) into an **autonomous desktop agent** that can:

- Read and write files, patch source code, search directories.
- Run shell commands (with `bwrap` sandboxing if available).
- Launch applications, drive the mouse and keyboard via `xdotool` / `ydotool`, take screenshots, and read the screen via OCR.
- Search the web, fetch and clean up page content, drive a headless Chromium browser via Playwright.
- Verify its own work using `assert_file`, `assert_cmd`, `assert_window`, and `assert_http`.
- Remember conversations per agent, run MCP servers, load plugins, and stream live progress.

It runs **entirely locally**. No telemetry, no cloud sync. Your API keys, conversations, and history live in `~/.ai_agents_2027/` on your own disk.

---

## The three apps

The repository ships three front-ends that all use the same engine (`app.py`), the same data directory, and the same on-disk state. You can switch between them freely — a conversation you started in the GUI is immediately visible in the terminal and vice versa.

| App | Purpose | UI |
| --- | --- | --- |
| **`app.py`** | Full-featured AI Agent Manager | Tkinter desktop window (Linux / Termux X11 / WSLg) |
| **`buddyapp.py`** | Minimal pop-up chat | Small Tkinter window (~400 × 580), chat-bubble style |
| **`terminal.py`** | Keyboard-only client | ANSI-colored REPL in any POSIX terminal |

**They are not three separate installations.** All three import `app.py` at runtime. You install once; you launch whichever suits the moment.

---

## Features

### Agent engine

- **Iterative tool-use loop** — the agent plans, calls tools, observes results, and re-plans. Not a one-shot plan-execute.
- **Native tool calling** for OpenAI-compatible, Anthropic, and Gemini adapters. No brittle JSON parsing from free text.
- **Per-agent memory** persisted to disk (`memory/<agent>.json`), with message trimming and rolling context compaction so long (40+ round) tasks don't overflow the model's window.
- **Circuit breaker** — if a tool fails three times in a row with different arguments, the agent is forced to try a different strategy or call `ask_user`.
- **Supervisor mode** — after mutating actions (`write_file`, `patch_file`, `shell`, `click`, `type_text`), a `task_complete` call is blocked until the agent verifies the result via an `assert_*` tool.
- **Three-way failure gate** — when a step fails permanently, the agent blocks and asks you to **Retry / Skip / Cancel** (Skip is hidden in strict mode).
- **Task fingerprinting** — the same prompt issued twice within 6 seconds is suppressed to prevent accidental double-execution.
- **Watchdog** — a task running longer than `watchdog_seconds` is auto-cancelled.

### Providers

Native adapters for **OpenAI**, **Anthropic**, **Google Gemini**, **DeepSeek**, **Groq**, **OpenRouter**, and **Mistral**, with first-class support for the OpenAI-compatible chat completions protocol (so any compatible endpoint works).

### Tools (30+)

- **Files** — `read_file`, `write_file`, `patch_file`, `list_dir`, `search_files`
- **Shell** — `shell`, `assert_cmd`
- **Desktop** — `launch_app`, `open_url`, `type_text`, `press_key`, `click`, `list_windows`, `screenshot`, `read_screen`
- **Web** — `web_search` (DuckDuckGo), `web_fetch` (Markdown extraction + link list), `browser_action` (Playwright headless)
- **HTTP** — `http_request`, `assert_http`
- **System** — `list_procs`, `check_port`, `wait`, `clipboard_get`, `clipboard_set`, `notify`
- **Verification** — `assert_file`, `assert_cmd`, `assert_window`, `assert_http`
- **Control** — `task_complete`, `ask_user`
- **Extensible** — plugins and MCP (Model Context Protocol) servers register additional tools automatically.

### Safety

- **Capability model** — every tool is classified `read` / `write` / `net` / `exec` / `privileged` / `desktop`, and you can gate any class behind a confirmation prompt.
- **Destructive-command detection** — `rm -rf`, `mkfs`, `dd if`, `shutdown`, and similar are pre-scanned and force a confirmation.
- **`bwrap` sandboxing** for shell commands (if `bubblewrap` is installed).
- **Audit log** at `~/.ai_agents_2027/audit.log` records every `exec` / `privileged` call with timestamp, arguments, and outcome.
- **Secret redaction** — anything that looks like an API key is masked before hitting the log.
- **`chmod 600`** on `settings.json` and memory files.
- **Dry-run mode** — plan and list available tools, execute nothing.
- **Strict mode** — no "Skip" on failure; the agent must resolve the problem or be cancelled.

### Extensibility

- **Plugins** — drop a `.py` file into `~/.ai_agents_2027/plugins/` subclassing `Plugin`; it's auto-discovered.
- **MCP servers** — configure them in `~/.ai_agents_2027/mcp_servers.json`; tools appear automatically.
- **Optional realtime server** — a local WebSocket + HTTP API on `127.0.0.1:8765` with token auth, so other programs can drive the agent.

### UX

- **Chat-bubble output** with distinct tags for user/agent/tool/error in the GUI and ANSI colors in the terminal.
- **Live monitor** — see every task's status, duration, and output.
- **Status pills** — instant read of the active agent type, key status, and safety flags (DRY-RUN, SANDBOX, AUTO-CONFIRM, STRICT).
- **Live agent search** — filter agents by name, type, or description.
- **Templates & history** — reusable prompts one click away, with quick-fill and "save as template".
- **Keyboard shortcuts** — `Enter` send, `Ctrl+Enter` send, `Shift+Enter` newline, `Esc` stop, `Ctrl+L` clear, `Ctrl+K` focus search.

---

## Requirements

### Minimum

- **Python 3.8+**
- **Linux** (X11 or Wayland), **Termux on Android**, or **WSL with GUI support** (for `app.py` / `buddyapp.py`)
- **Tkinter** — for the two GUI apps:

  ```bash
  sudo apt install python3-tk            # Debian/Ubuntu
  sudo dnf install python3-tkinter       # Fedora
  sudo pacman -S tk                      # Arch
  pkg install python-tkinter             # Termux
  ```

### Python packages

```bash
pip install requests                    # required for LLM providers and http tools
```

### Optional (recommended)

```bash
pip install aiohttp                     # enables the realtime server
pip install beautifulsoup4              # cleaner web_search / web_fetch parsing
pip install playwright                  # enables browser_action
playwright install chromium             # downloads headless Chromium
```

### Optional system tools

Install whatever is available — the agent falls back gracefully to what's present:

```bash
# Debian / Ubuntu
sudo apt install \
    xdotool wmctrl scrot tesseract-ocr \
    xclip xsel bubblewrap \
    firefox-esr

# Fedora
sudo dnf install xdotool wmctrl scrot tesseract xclip xsel bubblewrap

# Arch
sudo pacman -S xdotool wmctrl scrot tesseract xclip xsel bubblewrap

# Termux
pkg install termux-api xdotool tesseract
```

| Tool | Purpose |
| --- | --- |
| `xdotool` / `ydotool` | Mouse & keyboard automation |
| `wmctrl` / `swaymsg` | Window management |
| `scrot` / `grim` / `import` | Screenshots |
| `tesseract` | OCR for `read_screen` |
| `xclip` / `xsel` / `wl-copy` | Clipboard |
| `bubblewrap` | Shell sandboxing |
| `termux-api` | Android notifications, TTS, clipboard |

---

## Installation

```bash
git clone https://github.com/aycodewith-tech/TDAMx.git
cd TDAMx

python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt   # or: pip install requests

# Optional extras
pip install aiohttp beautifulsoup4 playwright
playwright install chromium
```

The first launch creates `~/.ai_agents_2027/` with sensible defaults. No configuration is required to start.

---

## Quick start

```bash
# 1. Run the self-test to verify everything works
python3 app.py --selftest

# 2. Add your first API key (either method works)
export OPENAI_API_KEY="sk-..."
# or open the GUI and use ⚙ Providers

# 3. Launch whichever front-end you prefer:
python3 app.py                    # full GUI
python3 buddyapp.py               # small chat widget
python3 terminal.py               # CLI REPL
```

All three read the same `~/.ai_agents_2027/settings.json`. Set a key once, use it everywhere.

---

## Using `app.py` — full GUI

```bash
python3 app.py
```

### Layout

```
┌─────────────────────────────────────────────────────────────┐
│ AI Agent Manager 2027  [🤖 AGENTIC][Key Ready][STRICT]      │
│                          [History][Providers][Plugins][Perf]│
├──────────────┬───────────────────────────────┬──────────────┤
│  Agents      │  Agent info                   │  Details     │
│  🔍 search…  │ ───────────────────────────── │              │
│  🤖 Auto-Pilot│  Chat output with rich tags  │ ───────────  │
│  ⚡ Claude    │ ───────────────────────────── │  Live tasks  │
│  💻 Shell     │  Composer                     │  monitor     │
│  🐍 Python    │  [Templates][History][Save]   │              │
│              │  Send ▸  ■ Stop  Clear  🧹    │              │
├──────────────┴───────────────────────────────┴──────────────┤
│ Perf: 12 LLM calls · avg 850 ms · 2100↑ 3400↓ · 8 tools     │
└─────────────────────────────────────────────────────────────┘
```

### Typical workflow

1. **Add keys.** Click **⚙ Providers** → paste a key per provider → **Test key** → **Save & Close**.
2. **Pick an agent.** Left column. The search box filters by name, type, and description in real time.
3. **Type a prompt** in the composer. **Send** (or `Ctrl+Enter`).
4. **Watch it run.** Tool calls stream into the output pane as `✓ shell(...)`, `✕ web_fetch(...)`, etc.
5. **Answer questions.** If the agent hits an ambiguous step, it calls `ask_user` and a dialog appears.
6. **Inspect results.** Hover the **Live Monitor** for duration; click any row to see full input and output.

### Keyboard shortcuts

| Shortcut | Action |
| --- | --- |
| `Enter` / `Ctrl+Enter` | Send message |
| `Shift+Enter` | Newline |
| `Esc` | Stop running task |
| `Ctrl+L` | Clear output pane |
| `Ctrl+K` | Focus agent search |

### Command-line modes

```bash
python3 app.py --selftest                                        # offline sanity check
python3 app.py --headless --agent "Auto-Pilot (Agentic)" \
                        --input "list files in /tmp and summarize" # run one task, no GUI
```

---

## Using `buddyapp.py` — chat widget

```bash
python3 buddyapp.py
```

A **400 × 580 pop-up chat** designed to sit beside whatever you're working on. It uses the exact same engine as `app.py`, and picks up wherever your last conversation ended — the previous messages are rendered as bubbles on launch.

### Layout

```
┌──────────────────────────────────┐
│ [Auto-Pilot (Agentic) ▾] [⚙][📊][🗑] │
├──────────────────────────────────┤
│        Hi! Ready when you are.   │
│                                  │
│                     You          │
│                 what's my disk   │
│                 usage?           │
│                                  │
│  Auto-Pilot (Agentic)            │
│  / is at 78%, /home at 42%.      │
│                                  │
├──────────────────────────────────┤
│ Type a message…              [➤] │
└──────────────────────────────────┘
```

### Buttons

| Icon | Action |
| --- | --- |
| **⚙** | Open the **Settings** dialog — edit API keys, toggle behaviors, switch agent |
| **📊** | Toggle a small **live monitor** panel below the chat |
| **🗑** | Clear this agent's conversation memory |

### Settings dialog

The **⚙ Settings** window is intentionally compact — it's the one place you need to be when you're using Buddy, so it contains everything:

- **Agent selector** synced with the header dropdown.
- **API keys** — one row per provider with a masked input, 👁 reveal toggle, `✓`/`⚠` status, and `✕` delete button. Deletions save immediately.
- **Behavior toggles** — `strict_mode`, `dry_run`, `supervisor_enabled`, `auto_confirm`, `memory_enabled`.
- **Save** writes to the shared `settings.json`. **Cancel** discards.

### Keyboard

`Enter` sends · `Shift+Enter` newline · `Esc` stops · `Ctrl+Enter` sends.

---

## Using `terminal.py` — CLI

```bash
python3 terminal.py
```

A colored REPL for anyone who lives in a terminal. Same agent, same memory, same tools — just no windows.

```
  ┌────────────────────────────────────────────┐
  │  AI Buddy Terminal  ·  v2027.2             │
  └────────────────────────────────────────────┘
   /help  ·  /quit  ·  Ctrl+C cancels · Ctrl+D exits

   agent: Auto-Pilot (Agentic)  [agentic]
   13 agents · 1 stored key · 0 plugins · 0 MCP

❯ summarize what's in ~/projects
```

### Slash commands

| Command | Description |
| --- | --- |
| `/help` | Show command list |
| `/agent` | Interactive agent picker |
| `/agent 3` / `/agent Name` | Switch agent directly |
| `/keys` | Interactive API key editor — set, keep, or delete (`-`) |
| `/settings` | Interactive behavior toggles |
| `/settings show` | Print current settings |
| `/memory [clear]` | Show message count or clear memory |
| `/history` | Recent task history |
| `/tasks` | Live task monitor (same data as the GUI) |
| `/perf` | Per-LLM and per-tool statistics |
| `/thinking [on\|off]` | Show or hide model reasoning between tool calls |
| `/clear` | Clear screen and redraw the banner |
| `/quit` | Exit (also `Ctrl+D`) |

### Keyboard

- **Any plain text** is sent to the current agent.
- **`Ctrl+C`** cancels the running task and unblocks any pending confirmation.
- **`Ctrl+D`** exits.
- **↑ / ↓** browse history (if `readline` is available).

### Non-interactive modes

```bash
python3 terminal.py --list-agents                      # show all agents
python3 terminal.py --list-keys                        # provider → stored/env/missing
python3 terminal.py --agent "..." --input "..."        # run one task, print result, exit
```

---

## Shared data & settings

Everything is stored under `~/.ai_agents_2027/`:

```
~/.ai_agents_2027/
├── settings.json         # API keys, toggles, last agent — chmod 600
├── agents.json           # agent definitions (including presets)
├── memory/
│   ├── Auto-Pilot__Agentic.json
│   ├── Claude.json
│   └── …                 # one file per agent
├── history.json          # last 300 tasks
├── templates.json        # prompt templates
├── audit.log             # every exec/privileged action
├── app.log               # debug log
├── mcp_servers.json      # MCP server definitions
└── plugins/              # drop *.py here to add tools
```

### What is shared between the three apps

| Data | `app.py` | `buddyapp.py` | `terminal.py` |
| --- | --- | --- | --- |
| API keys (`settings.json`) | ✅ | ✅ | ✅ |
| Agents (`agents.json`) | ✅ | ✅ | ✅ |
| Conversation memory | ✅ | ✅ | ✅ |
| Task history | ✅ | ✅ | ✅ |
| Templates | ✅ | — | — |
| Plugins & MCP | ✅ | ✅ | ✅ |
| Behavior toggles | ✅ | ✅ | ✅ |

**You never need to re-enter anything.** Add a key once — in any app — and the other two see it immediately on their next read.

---

## Providers & API keys

Keys can be supplied in two ways, and the app uses whichever is available:

### 1. Environment variables (recommended)

```bash
export OPENAI_API_KEY="sk-..."
export ANTHROPIC_API_KEY="sk-ant-..."
export GEMINI_API_KEY="AIza..."
export DEEPSEEK_API_KEY="..."
export GROQ_API_KEY="gsk_..."
export OPENROUTER_API_KEY="sk-or-..."
export MISTRAL_API_KEY="..."
```

If `auto_env` is on (default), these are read automatically.

### 2. Stored in `settings.json` (GUI / terminal editor)

- GUI: **⚙ Providers** → paste key → **Save & Close**.
- Buddy: **⚙** → paste key → **Save**.
- Terminal: `/keys` → select provider → paste.

Stored keys are written with `chmod 600` and are never sent anywhere except the provider's API.

### Supported providers

| Provider | Env var | Notes |
| --- | --- | --- |
| OpenAI | `OPENAI_API_KEY` | GPT-4o, GPT-4.1, o3, o4 |
| Anthropic | `ANTHROPIC_API_KEY` | Claude Sonnet 4.5, Opus 4.1, Haiku |
| Google Gemini | `GEMINI_API_KEY` | Gemini 2.0 Flash, 1.5 Pro |
| DeepSeek | `DEEPSEEK_API_KEY` | deepseek-chat, deepseek-reasoner |
| Groq | `GROQ_API_KEY` | Llama 3.3 70B, Mixtral |
| OpenRouter | `OPENROUTER_API_KEY` | Any model on OpenRouter |
| Mistral | `MISTRAL_API_KEY` | Mistral Small / Large |

Any **OpenAI-compatible** endpoint can be added by editing `PROVIDER_META` in `app.py` — supply `base_url` and it works out of the box.

---

## Agents

An **agent** is a named preset that tells the app *how* to handle input. There are six types:

| Type | Description | Example |
| --- | --- | --- |
| `agentic` | Iterative tool-use agent (recommended) | Auto-Pilot, Web Researcher |
| `llm` | Single-turn chat completion, no tools | Claude, GPT-4o mini |
| `shell` | Executes the input as a shell command | Shell, Echo, Date |
| `python` | Runs Python code with `input` / `name` in scope | Python |
| `launcher` | Launches an app, file, or URL | Launch App |
| `desktop` | Sends the input to a desktop action | Type Text |

### Preset agents (installed on first run)

- **Auto-Pilot (Agentic)** — the generalist. Plans, executes, verifies.
- **Web Researcher (Agentic)** — prefers `web_search` → `web_fetch` → `browser_action` over GUI tools.
- **GPT-4o mini** / **Claude** / **Gemini Flash** — single-turn chat.
- **Shell** / **Echo** / **Date** / **Windows** — tiny shell utilities.
- **Python** — Python snippet runner.
- **Launch App** — app / file / URL launcher.
- **Type Text** — types text into the active window.

### Custom agents

- GUI: left column → **+ Add**.
- Terminal: create the agent interactively via the agent editor, or edit `agents.json` directly.
- Buddy: pick any agent from the shared list.

Every agent supports optional **conversation memory** — toggle it globally in settings or per agent in `agents.json`.

---

## Tools

Every tool has a capability class (`read`, `write`, `net`, `exec`, `privileged`, `desktop`) used by the confirmation gate.

<details>
<summary><strong>Full tool reference</strong></summary>

### Files

| Tool | Capability | Description |
| --- | --- | --- |
| `read_file` | read | Read text file (max 200 KB) |
| `write_file` | write | Create or overwrite a file |
| `patch_file` | write | Replace first occurrence of old → new |
| `list_dir` | read | List directory (recursive optional) |
| `search_files` | read | Regex search under a path |

### Shell & process

| Tool | Capability | Description |
| --- | --- | --- |
| `shell` | exec | Run shell command (argv list or shell string) |
| `assert_cmd` | exec | Run command + assert exit code / output |
| `list_procs` | read | List processes, optionally filtered |
| `check_port` | read | Check if host:port is reachable |
| `wait` | read | Sleep N seconds (cancel-aware) |

### Desktop

| Tool | Capability | Description |
| --- | --- | --- |
| `launch_app` | desktop | Launch a GUI app by name |
| `open_url` | net | Open URL / file with default handler |
| `type_text` | desktop | Type into the active window |
| `press_key` | desktop | Send a key combo (`ctrl+c`) |
| `click` | desktop | Click at coords or centre |
| `list_windows` | read | List open windows |
| `screenshot` | write | Capture screen to PNG |
| `read_screen` | read | OCR the current screen |
| `clipboard_get` / `clipboard_set` | read / write | Clipboard |
| `notify` | write | Desktop or Termux notification |

### Web

| Tool | Capability | Description |
| --- | --- | --- |
| `web_search` | net | DuckDuckGo search (title/url/snippet) |
| `web_fetch` | net | Fetch URL → clean Markdown + link list |
| `browser_action` | net | Playwright: goto / click / fill / press / get_text / get_links / screenshot |
| `http_request` | net | Raw HTTP request |

### Verification

| Tool | Capability | Description |
| --- | --- | --- |
| `assert_file` | read | Exists / contains / regex / min size |
| `assert_cmd` | exec | Exit code + output assertion |
| `assert_window` | read | Window title contains substring |
| `assert_http` | net | HTTP status + body assertion |

### Control

| Tool | Description |
| --- | --- |
| `task_complete` | Signal completion with a summary |
| `ask_user` | Ask a clarifying question |

### Plus

- **Plugin tools** — any `Plugin` subclass dropped into `plugins/`.
- **MCP tools** — any tool exposed by a server in `mcp_servers.json` (prefixed `server.toolname`).

</details>

---

## Security model

AI Agent Manager 2027 is powerful by design — it can run shell commands and control your desktop. Treat it accordingly.

- **Keys are secrets.** `settings.json` is `chmod 600`. Never commit it to git.
- **The audit log is your friend.** Every `exec` and `privileged` tool call is recorded in `audit.log` with timestamp, arguments, and outcome. Review it after long sessions.
- **Confirmations are on by default** for `exec`, `write`, and `privileged` classes. `auto_confirm` disables this — use only inside a sandbox or VM.
- **Destructive patterns are pre-scanned.** `rm -rf`, `mkfs`, `dd if=`, `shutdown`, `pkill`, `kill -9`, and `chmod 777` always force a confirmation even if `auto_confirm` is set.
- **Sandbox mode** (`sandbox_shell`) wraps shell commands with `bwrap`: read-only root, `tmpfs` `/tmp`, network disabled. Requires `bubblewrap`.
- **Strict mode** (`strict_mode`) removes "Skip" from the failure gate — if a step fails, the agent must fix it or you must cancel.
- **Dry-run** (`dry_run`) makes the agent plan and describe tools without executing anything. Ideal for auditing an untrusted prompt.
- **Never run the agent as `root`** unless you know exactly what you're doing.

> **Reporting vulnerabilities**: please open a private GitHub security advisory rather than a public issue.

---

## Configuration reference

All configuration lives in `~/.ai_agents_2027/settings.json`. Editable from all three apps, or directly.

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `keys` | object | `{}` | Provider → API key |
| `auto_env` | bool | `true` | Read keys from environment |
| `memory_enabled` | bool | `true` | Per-agent memory persistence |
| `strict_mode` | bool | `true` | No "Skip" on failure |
| `supervisor_enabled` | bool | `true` | Verify mutations before `task_complete` |
| `dry_run` | bool | `false` | Plan only, no execution |
| `auto_confirm` | bool | `false` | Auto-approve confirmations |
| `sandbox_shell` | bool | `false` | `bwrap` shell commands |
| `max_retries` | int | `2` | Retries per failed step |
| `watchdog_seconds` | int | `600` | Auto-cancel threshold per task |
| `server_enabled` | bool | `false` | Realtime WebSocket server |
| `server_port` | int | `8765` | Realtime server port (127.0.0.1) |
| `terminal_show_thinking` | bool | `false` | Stream reasoning in `terminal.py` |
| `buddy_last_agent` | string | — | Last agent picked in `buddyapp.py` |
| `terminal_last_agent` | string | — | Last agent picked in `terminal.py` |

### Agent schema (`agents.json`)

```json
{
  "My Agent": {
    "type": "agentic",
    "provider": "openai",
    "model": "gpt-4o-mini",
    "system_prompt": "You are a careful assistant.",
    "command": "",
    "description": "Short description shown in the picker"
  }
}
```

| Field | Applies to | Description |
| --- | --- | --- |
| `type` | all | `shell`, `python`, `desktop`, `launcher`, `llm`, `agentic` |
| `provider` | `llm`, `agentic` | One of `PROVIDER_META` keys |
| `model` | `llm`, `agentic` | Model id |
| `system_prompt` | `llm`, `agentic` | System message |
| `command` | `shell`, `python`, `desktop`, `launcher` | Command, code, or template |
| `description` | all | Shown in pickers and info panel |

`{name}` and `{input}` placeholders are available in `command` templates.

### MCP server schema (`mcp_servers.json`)

```json
{
  "mcpServers": {
    "filesystem": {
      "command": "npx",
      "args": ["-y", "@modelcontextprotocol/server-filesystem", "/home/me"],
      "env": {}
    }
  }
}
```

Tools appear in the agent's tool list as `filesystem.<toolname>`.

### Writing a plugin

```python
# ~/.ai_agents_2027/plugins/hello.py
from app import Plugin

class Hello(Plugin):
    name = "hello_world"
    description = "Return a greeting"
    schema = {
        "type": "object",
        "properties": {"who": {"type": "string"}},
        "required": ["who"],
    }
    capabilities = "read"

    def run(self, args):
        return True, f"Hello, {args.get('who', 'world')}!"
```

Reload it from the GUI's **🧩 Plugins/MCP** window — no restart required.

---

## Troubleshooting

### "No API key" in the header

- Check `echo $OPENAI_API_KEY` — if empty and you didn't save a key, open **⚙ Providers** / `/keys` / **⚙ Settings** and paste one.
- Confirm `auto_env` is on if you rely on environment variables.
- In `terminal.py`, run `/keys` to see whether each provider is `stored`, `env`, or `missing`.

### GUI won't start ("no display name")

- Tkinter needs an X11 or Wayland display. On a headless server, use `terminal.py` instead.
- On WSL, install WSLg (Windows 11) or an X server like VcXsrv, and export `DISPLAY=:0`.
- On Termux, install `termux-x11` or `XServer XSDL` and run `pkg install python-tkinter`.

### `xdotool` commands fail

- Wayland sessions often block `xdotool`. Use `ydotool` (with `ydotoold` running) or `swaymsg` / `hyprctl` for that session.
- Confirm `$DISPLAY` is set: `echo $DISPLAY`.
- `xdotool getactivewindow getwindowname` must succeed on its own before automation will work.

### `web_search` returns "(no results)"

- DuckDuckGo may rate-limit. Wait a minute.
- Without `beautifulsoup4`, the regex parser is less tolerant of layout changes. `pip install beautifulsoup4` improves reliability.

### `browser_action` says "playwright not installed"

```bash
pip install playwright
playwright install chromium
```

### Task hangs forever

- The watchdog fires after `watchdog_seconds` (default 600). Watch for `⏰ Watchdog: forced stop.`
- Press **Esc** / `Ctrl+C` / **■ Stop** to cancel early.

### Agent loops on the same tool

- The circuit breaker trips after 3 identical failures and injects a "change strategy" hint.
- If it keeps looping with different args, watch the failure gate — choose **Cancel** and refine your prompt.

### "Permission denied" writing config

- `~/.ai_agents_2027/` should be `0700`, `settings.json` `0600`.
- If you `sudo`-ran the app once, fix ownership: `chown -R $USER ~/.ai_agents_2027`.

### Audit log shows unexpected commands

- That's what it's for. Every `shell`/`click`/`write_file` is logged. If something looks wrong, set `dry_run: true` and re-run the same prompt to see the plan without execution.

### `requests` missing

```bash
pip install requests
```

This is the only hard dependency. Everything else is optional.

---

## Contributing

Contributions welcome. Please:

1. **Fork** the repo and create a feature branch (`git checkout -b feature/foo`).
2. **Do not change core logic** in `app.py` without a matching test in `selftest()`.
3. **Keep the three front-ends in sync** — if you add a tool, expose it in `TOOL_SCHEMAS`, `CAPABILITIES`, and `_dispatch_core`, and verify it in `--selftest`.
4. **Run the checks before opening a PR:**
   ```bash
   python3 app.py --selftest
   python3 terminal.py --list-agents
   python3 terminal.py --list-keys
   ```
5. **Commit messages**: keep them short and imperative. One concern per PR.
6. **Report bugs** via GitHub Issues, including the output of `--selftest` and the last 50 lines of `~/.ai_agents_2027/app.log`.

### Adding a new provider

1. Add an entry to `PROVIDER_META` with `label`, `default_model`, `models`, `key_url`, `key_env`, and `adapter`.
2. If it speaks OpenAI chat completions, set `adapter: "openai"` and supply `base_url`.
3. If it needs a new protocol, add a branch in `call_llm_tools()` and a matching branch in `_exec_agentic()` for message formatting.
4. Add the provider to `_test_key()`.
5. Verify with `--selftest` and a live **Test key** in the GUI.

### Adding a new tool

1. Add a schema entry to `TOOL_SCHEMAS`.
2. Add a capability class to `CAPABILITIES`.
3. Add a dispatch branch in `AgentManager._dispatch_core`.
4. Add a test case to `selftest()`.
5. Mention it in the [Tools](#tools) section of this README.

---

## License

MIT License — see [LICENSE](LICENSE) for the full text.

**Disclaimer.** This software executes commands and controls your desktop. It is provided "as is", without warranty of any kind. You are responsible for every action the agent performs on your machine. Always review the audit log after autonomous runs, and never point the agent at infrastructure you do not own or have explicit permission to modify.

---

<p align="center">
  <sub>Built for people who want a local copilot that actually gets its hands dirty — with a seatbelt.</sub>
</p>
