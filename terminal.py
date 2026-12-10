#!/usr/bin/env python3
"""
AI Buddy Terminal — CLI companion to app.py
============================================
Shares the EXACT SAME data and logic as app.py:

  • ~/.ai_agents_2027/settings.json       (API keys + behavior toggles)
  • ~/.ai_agents_2027/agents.json         (agent definitions)
  • ~/.ai_agents_2027/memory/*.json       (conversations)
  • ~/.ai_agents_2027/schedules.json      (scheduled tasks)
  • ~/.ai_agents_2027/mcp_servers.json + plugins/

What's new in this version:
  • Vision indicator in agent listings ([vision] tag)
  • /longterm on|off to run agents in long-term mode
  • Banner shows long-term state
  • Full numeric settings editor (already present, re-verified)
  • Applied long_term flag when running tasks

Run:
    python3 terminal.py                  # interactive REPL
    python3 terminal.py --agent "..."    # start with a specific agent
    python3 terminal.py --input "..."    # run one task and exit
    python3 terminal.py --list-agents    # list agents and exit
    python3 terminal.py --list-keys      # show key status and exit
    python3 terminal.py --setup          # re-run the device profile wizard
"""

import os
import sys
import time
import queue
import json
import argparse
import threading
from datetime import datetime, timedelta

try:
    import signal
    signal.signal(signal.SIGINT, signal.default_int_handler)
except Exception:
    pass

if os.name == "nt":
    os.system("")

# ---------------------------------------------------------------------------
# Reuse app.py
# ---------------------------------------------------------------------------
print("\033[2m  loading config, agents, MCP…\033[0m", end="\r", flush=True)
import app as core  # noqa: F401
from app import (
    VERSION,
    PROVIDER_META,
    AgentManager,
    TaskMonitor,
    PerfMonitor,
    PluginManager,
    MCPManager,
    BrowserSession,
    ScheduleStore,
    Scheduler,
    SystemInfo,
    is_termux,
    has_display,
    _model_supports_vision,
)
print(" " * 60, end="\r", flush=True)


# ---------------------------------------------------------------------------
# ANSI helpers
# ---------------------------------------------------------------------------
def _supports_color():
    if os.getenv("NO_COLOR"):
        return False
    if os.getenv("FORCE_COLOR"):
        return True
    if not sys.stdout.isatty():
        return False
    if os.getenv("TERM") == "dumb":
        return False
    return True


COLOR = _supports_color()


def _c(text, code):
    if not COLOR:
        return str(text)
    return f"\033[{code}m{text}\033[0m"


def bold(s):   return _c(s, "1")
def dim(s):    return _c(s, "2")
def red(s):    return _c(s, "31")
def green(s):  return _c(s, "32")
def yellow(s): return _c(s, "33")
def blue(s):   return _c(s, "34")
def purple(s): return _c(s, "35")
def cyan(s):   return _c(s, "36")


def _supports_readline():
    try:
        import readline  # noqa
        return True
    except ImportError:
        return False


HAS_READLINE = _supports_readline()


def _pop_readline_history():
    if not HAS_READLINE:
        return
    try:
        import readline
        n = readline.get_current_history_length()
        if n > 0:
            readline.remove_history_item(n - 1)
    except Exception:
        pass


def _safe_input(prompt, default=""):
    try:
        v = input(prompt)
        return v if v is not None else default
    except (EOFError, KeyboardInterrupt):
        return default


# ---------------------------------------------------------------------------
# Terminal confirmation broker
# ---------------------------------------------------------------------------
class TerminalConfirm:
    def __init__(self):
        self.requests = queue.Queue()
        self.auto_yes = False

    def ask(self, title, message, timeout=120):
        if self.auto_yes:
            return True
        result = {"value": False}
        ev = threading.Event()
        self.requests.put({"kind": "yesno", "title": title,
                           "message": message, "result": result, "event": ev})
        ev.wait(timeout=timeout + 5)
        return bool(result["value"])

    def ask_input(self, title, message, default="", timeout=300):
        if self.auto_yes:
            return default or ""
        result = {"value": None}
        ev = threading.Event()
        self.requests.put({"kind": "input", "title": title,
                           "message": message, "default": default,
                           "result": result, "event": ev})
        ev.wait(timeout=timeout + 5)
        return result["value"] if result["value"] is not None else (default or "")

    def ask_choice(self, title, message, options, timeout=600):
        if self.auto_yes:
            return options[0] if options else None
        result = {"value": options[-1] if options else None}
        ev = threading.Event()
        self.requests.put({"kind": "choice", "title": title,
                           "message": message, "options": options,
                           "result": result, "event": ev})
        ev.wait(timeout=timeout + 5)
        return result["value"]

    def cancel_all(self):
        while True:
            try:
                req = self.requests.get_nowait()
            except queue.Empty:
                break
            if req["event"].is_set():
                continue
            k = req["kind"]
            if k == "yesno":
                req["result"]["value"] = False
            elif k == "input":
                req["result"]["value"] = req.get("default", "")
            elif k == "choice":
                opts = req.get("options", [])
                req["result"]["value"] = opts[-1] if opts else None
            req["event"].set()


# ---------------------------------------------------------------------------
# First-launch device profile wizard
# ---------------------------------------------------------------------------
DEVICE_OPTIONS = [
    ("desktop", "Desktop (stationary PC)"),
    ("laptop", "Laptop"),
    ("server", "Server (headless)"),
    ("vm", "Virtual machine / Docker"),
    ("termux", "Android / Termux"),
    ("wsl", "WSL (Windows Subsystem for Linux)"),
    ("sbc", "Raspberry Pi / single-board computer"),
    ("other", "Other"),
]

USE_CASE_OPTIONS = [
    ("general", "General desktop automation"),
    ("research", "Web research / information gathering"),
    ("dev", "Software development / file management"),
    ("sysadmin", "System administration / server tasks"),
    ("android", "Android / Termux automation"),
    ("mixed", "Mixed / all of the above"),
]


def first_launch_wizard(manager):
    print()
    print(cyan("═" * 62))
    print(cyan("  👋 Welcome — first-time setup"))
    print(cyan("═" * 62))
    print(dim("  Help the AI understand your machine. Press Enter to skip any"))
    print(dim("  question; you can re-run this later with /setup."))
    print()

    info = SystemInfo.detect()
    profile = {
        "device_type": "", "device_label": "",
        "os": (info.get("distro") or info.get("os") or "").strip(),
        "desktop_env": (info.get("desktop") or "").strip(),
        "session": (info.get("session") or "").strip(),
        "use_case": "", "use_case_label": "", "notes": "",
        "detected": {
            "os": info.get("os"), "release": info.get("release"),
            "arch": info.get("arch"), "distro": info.get("distro"),
            "termux": info.get("termux"), "session": info.get("session"),
            "desktop": info.get("desktop"), "is_root": info.get("is_root"),
        },
        "ts": datetime.now().isoformat(timespec="seconds"),
    }

    print(bold("  1. What kind of device is this?"))
    for i, (_, label) in enumerate(DEVICE_OPTIONS, 1):
        print(f"     {i}. {label}")
    hint = ""
    if is_termux():
        hint = " (detected: Termux → 5)"
    elif os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv"):
        hint = " (detected: container → 4)"
    if hint:
        print(dim(f"     auto-detect hint:{hint}"))
    ans = _safe_input(dim("  choice [1-8, Enter to skip]: "), "").strip()
    if ans.isdigit() and 1 <= int(ans) <= len(DEVICE_OPTIONS):
        profile["device_type"] = DEVICE_OPTIONS[int(ans) - 1][0]
        profile["device_label"] = DEVICE_OPTIONS[int(ans) - 1][1]
    elif is_termux():
        profile["device_type"] = "termux"
        profile["device_label"] = "Android / Termux"
    print()

    print(bold("  2. Operating system"))
    print(dim(f"     Detected: {profile['os'] or '(unknown)'}"))
    ans = _safe_input(dim("  Enter = accept, or type the correct OS: "), "").strip()
    if ans:
        profile["os"] = ans
    print()

    if has_display() or profile["desktop_env"]:
        print(bold("  3. Desktop environment / window manager"))
        print(dim(f"     Detected: {profile['desktop_env'] or profile['session']}"))
        ans = _safe_input(
            dim("  Enter = accept, or type DE (gnome/kde/xfce/i3/sway/headless): "),
            "").strip()
        if ans:
            profile["desktop_env"] = ans
        print()

    print(bold("  4. What will you mainly use this agent for?"))
    for i, (_, label) in enumerate(USE_CASE_OPTIONS, 1):
        print(f"     {i}. {label}")
    ans = _safe_input(dim("  choice [1-6, Enter to skip]: "), "").strip()
    if ans.isdigit() and 1 <= int(ans) <= len(USE_CASE_OPTIONS):
        profile["use_case"] = USE_CASE_OPTIONS[int(ans) - 1][0]
        profile["use_case_label"] = USE_CASE_OPTIONS[int(ans) - 1][1]
    print()

    print(bold("  5. Anything else the AI should know? (optional)"))
    print(dim("     e.g. 'I run KDE on Wayland, dual monitors, prefer short answers'"))
    ans = _safe_input(dim("  › "), "").strip()
    if ans:
        profile["notes"] = ans
    print()

    manager.settings["device_profile"] = profile
    manager.settings["terminal_first_launch_done"] = True
    manager.save_settings()

    print(green("  ✓ Profile saved. The AI will use it for agentic tasks."))
    print(dim("  Change later with /setup or /profile"))
    print()


# ---------------------------------------------------------------------------
# Terminal scheduler (defers when user is mid-task)
# ---------------------------------------------------------------------------
class TerminalScheduler(Scheduler):
    def __init__(self, store, manager, buddy,
                 on_fire=None, tick_seconds=30):
        super().__init__(store, manager, on_fire=on_fire,
                         tick_seconds=tick_seconds)
        self.buddy = buddy

    def _check(self):
        if self.buddy and self.buddy._is_running:
            return
        super()._check()


# ---------------------------------------------------------------------------
# Terminal buddy
# ---------------------------------------------------------------------------
class TerminalBuddy:
    def __init__(self):
        self.monitor = TaskMonitor()
        self.confirm = TerminalConfirm()
        self.perf = PerfMonitor()
        self.plugin_mgr = PluginManager()
        self.mcp_mgr = MCPManager()
        self.manager = AgentManager(
            self.monitor, self.confirm,
            ui_cb=self._on_agent_event,
            perf=self.perf,
            plugin_mgr=self.plugin_mgr,
            mcp_mgr=self.mcp_mgr,
        )
        self.confirm.auto_yes = bool(
            self.manager.settings.get("auto_confirm", False))

        self.ui_events = queue.Queue()
        self.result_queue = queue.Queue()
        self._schedule_results = []
        self._scheduler_running_count = 0
        self._done = None
        self._started = 0.0
        self._is_running = False
        self._watchdog = int(
            self.manager.settings.get("watchdog_seconds", 600))
        self.show_thinking = bool(
            self.manager.settings.get("terminal_show_thinking", False))
        self._long_term_default = bool(
            self.manager.settings.get("terminal_long_term_default", False))

        self.sched_store = ScheduleStore()
        self.scheduler = None

        self.current_agent = self._load_last_agent()

    # ------------------------------------------------------------------
    def _load_last_agent(self):
        names = self.manager.get_agent_names()
        if not names:
            return None
        last = (self.manager.settings.get("terminal_last_agent")
                or self.manager.settings.get("buddy_last_agent"))
        if last and last in names:
            return last
        for pref in ("Web Researcher (Agentic)", "Auto-Pilot (Agentic)"):
            if pref in names:
                return pref
        return names[0]

    def _save_last_agent(self, name):
        self.manager.settings["terminal_last_agent"] = name
        self.manager.save_settings()

    def _on_agent_event(self, kind, payload):
        if self._scheduler_running_count > 0:
            return
        self.ui_events.put((kind, payload))

    def _on_schedule_fire(self, sid, output):
        self._schedule_results.append((sid, output))

    def _agent_vision(self, name):
        ag = self.manager.get_agent(name)
        return _model_supports_vision(ag.get("provider"), ag.get("model"))

    # ------------------------------------------------------------------
    def _banner(self):
        print()
        print(cyan("  ┌────────────────────────────────────────────┐"))
        print(cyan("  │") + bold(f"  AI Buddy Terminal  ·  v{VERSION}          ")
              + cyan(" │"))
        print(cyan("  └────────────────────────────────────────────┘"))
        print(dim("   /help  ·  /quit  ·  Ctrl+C cancels · Ctrl+D exits"))
        print()
        self._show_agent_line()
        n_agents = len(self.manager.get_agent_names())
        n_keys = len(self.manager.settings.get("keys", {}))
        n_plugins = len(self.plugin_mgr.by_name)
        n_mcp = len(self.mcp_mgr.clients)
        n_sched = len(self.sched_store.all())
        print(dim(f"   {n_agents} agents · {n_keys} keys · "
                  f"{n_plugins} plugins · {n_mcp} MCP · "
                  f"{n_sched} schedules"))
        if self._long_term_default:
            print(yellow("   ⏳ long-term mode is ON for new tasks"))
        print()

    def _show_agent_line(self):
        if self.current_agent:
            ag = self.manager.get_agent(self.current_agent)
            atype = ag.get("type", "?")
            mr = ag.get("max_rounds") or self.manager.settings.get(
                "max_rounds", 40)
            vis = " 👁" if self._agent_vision(self.current_agent) else ""
            print(dim("   agent: ") + bold(self.current_agent)
                  + dim(f"  [{atype}, {mr} rounds{vis}]"))
        else:
            print(yellow("   no agent selected — use /agent"))

    def run(self):
        if not self.manager.settings.get("terminal_first_launch_done"):
            first_launch_wizard(self.manager)

        if self.manager.settings.get("scheduler_enabled", True):
            self.scheduler = TerminalScheduler(
                self.sched_store, self.manager, self,
                on_fire=self._on_schedule_fire, tick_seconds=30)
            self.scheduler.start()

        self._banner()
        try:
            self._repl()
        finally:
            self._on_exit()
        return 0

    def _repl(self):
        while True:
            while self._schedule_results:
                sid, out = self._schedule_results.pop(0)
                print()
                print(yellow(f"  📅 Schedule {sid[:6]} completed"))
                body = (str(out) or "(empty)").splitlines()
                for line in body[:6]:
                    print(f"     {line}")
                if len(body) > 6:
                    print(dim(f"     … ({len(body) - 6} more lines)"))

            self._drain_ui()
            while not self.confirm.requests.empty():
                self._process_confirm()

            try:
                line = input(cyan("❯ ")).strip()
            except EOFError:
                print()
                print(dim("  bye"))
                return
            except KeyboardInterrupt:
                print()
                continue

            if not line:
                continue

            if line.startswith("/"):
                if self._handle_command(line):
                    return
            else:
                self._run_task(line)

    # ------------------------------------------------------------------
    def _handle_command(self, line):
        parts = line.split(maxsplit=2)
        cmd = parts[0].lower()
        rest = parts[1:]

        if cmd in ("/quit", "/exit", "/q"):
            print(dim("  bye"))
            return True
        if cmd in ("/help", "/h", "/?"):
            self._cmd_help()
        elif cmd in ("/setup", "/wizard", "/profile"):
            first_launch_wizard(self.manager)
        elif cmd in ("/agent", "/a"):
            self._cmd_agent(rest)
        elif cmd in ("/agents", "/ag"):
            self._cmd_agents()
        elif cmd in ("/keys", "/key", "/k"):
            self._cmd_keys()
        elif cmd in ("/settings", "/set", "/rounds"):
            if rest and rest[0] == "show":
                self._cmd_settings_show()
            else:
                self._cmd_settings()
        elif cmd in ("/schedules", "/sched"):
            self._cmd_schedules()
        elif cmd in ("/longterm", "/lt"):
            self._cmd_longterm(rest)
        elif cmd in ("/memory", "/mem"):
            self._cmd_memory(rest)
        elif cmd in ("/history", "/hist"):
            self._cmd_history()
        elif cmd in ("/tasks", "/t"):
            self._cmd_tasks()
        elif cmd == "/perf":
            self._cmd_perf()
        elif cmd == "/thinking":
            self._toggle_thinking(rest)
        elif cmd == "/clear":
            os.system("cls" if os.name == "nt" else "clear")
            self._banner()
        else:
            print(red(f"  unknown command: {cmd}"))
        return False

    def _cmd_help(self):
        print()
        print(bold("  Chat / agent"))
        for c, d in [
            ("/agent [n|name]", "list agents or switch"),
            ("/agents", "add / edit / delete agents"),
            ("/keys", "edit / test / delete API keys"),
            ("/settings", "edit rounds, watchdogs, retries, toggles"),
            ("/settings show", "dump current settings"),
            ("/schedules", "add / edit / delete / run schedules"),
            ("/longterm [on|off]", "toggle long-term mode for new tasks"),
            ("/setup", "re-run the device profile wizard"),
            ("/memory [clear]", "message count / clear memory"),
            ("/history", "recent task history"),
            ("/tasks", "running + recent tasks"),
            ("/perf", "per-LLM and per-tool stats"),
            ("/thinking [on|off]", "show reasoning between steps"),
            ("/clear", "clear screen"),
            ("/quit", "exit"),
        ]:
            print(f"   {c:24s} {dim(d)}")
        print()
        print(dim("  Anything else is sent to the current agent."))
        print()

    # ------------------------------------------------------------------
    def _cmd_agent(self, rest):
        names = self.manager.get_agent_names()
        if rest and rest[0]:
            target = " ".join(rest).strip()
            if target in self.manager.agents:
                self.current_agent = target
                self._save_last_agent(target)
                print(green(f"  → {target}"))
                return
            if target.isdigit():
                idx = int(target) - 1
                if 0 <= idx < len(names):
                    self.current_agent = names[idx]
                    self._save_last_agent(self.current_agent)
                    print(green(f"  → {self.current_agent}"))
                    return
            print(red(f"  no agent: {target}"))
            return

        print()
        print(bold("  Agents"))
        for i, n in enumerate(names, 1):
            ag = self.manager.get_agent(n)
            atype = ag.get("type", "?")
            desc = (ag.get("description", "") or "")[:40]
            mark = cyan("▶") if n == self.current_agent else " "
            vis = green(" 👁") if self._agent_vision(n) else ""
            print(f"   {mark} {i:2d}. {n:24s} {dim(f'[{atype:8s}]')}"
                  f"{vis} {dim(desc)}")
        print()
        try:
            ans = input(dim(f"  select [1-{len(names)}], Enter to cancel: ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return
        if ans.isdigit() and 1 <= int(ans) <= len(names):
            self.current_agent = names[int(ans) - 1]
            self._save_last_agent(self.current_agent)
            print(green(f"  → {self.current_agent}"))

    def _cmd_agents(self):
        while True:
            names = self.manager.get_agent_names()
            print()
            print(bold("  Agent Manager"))
            if not names:
                print(dim("  (no agents)"))
            else:
                for i, n in enumerate(names, 1):
                    ag = self.manager.get_agent(n)
                    atype = ag.get("type", "?")
                    desc = (ag.get("description", "") or "")[:36]
                    vis = green("👁") if self._agent_vision(n) else " "
                    print(f"   {i:2d}. {vis} {n:22s} "
                          f"{dim(f'[{atype:8s}]')} {dim(desc)}")
            print(dim("  a=add  e=edit  d=delete  Enter=back"))
            ans = _safe_input(dim("  action: "), "").strip().lower()
            if not ans:
                return
            if ans == "a":
                self._agent_add_wizard()
            elif ans == "e":
                if not names:
                    continue
                idx = _safe_input(dim(f"  edit # [1-{len(names)}]: "), "").strip()
                if idx.isdigit() and 1 <= int(idx) <= len(names):
                    self._agent_edit_wizard(names[int(idx) - 1])
            elif ans == "d":
                if not names:
                    continue
                idx = _safe_input(dim(f"  delete # [1-{len(names)}]: "), "").strip()
                if idx.isdigit() and 1 <= int(idx) <= len(names):
                    name = names[int(idx) - 1]
                    c = _safe_input(red(f"  Delete '{name}'? [y/N] "), "").strip().lower()
                    if c == "y":
                        self.manager.agents.pop(name, None)
                        self.manager.save_agents()
                        if self.current_agent == name:
                            self.current_agent = self._load_last_agent()
                        print(green(f"  deleted: {name}"))

    def _agent_add_wizard(self):
        print()
        print(bold("  + New Agent"))
        name = _safe_input(dim("  Name: "), "").strip()
        if not name:
            print(red("  cancelled"))
            return
        if name in self.manager.agents:
            print(red(f"  '{name}' already exists"))
            return

        types = ["shell", "python", "desktop", "launcher", "llm", "agentic"]
        print(dim("  Types: " + ", ".join(f"{i+1}={t}" for i, t in enumerate(types))))
        t = _safe_input(dim("  Type [1-6, default=6 agentic]: "), "").strip()
        atype = types[int(t) - 1] if t.isdigit() and 1 <= int(t) <= 6 else "agentic"

        desc = _safe_input(dim("  Description: "), "").strip()
        data = {"type": atype, "description": desc, "command": ""}

        if atype in ("llm", "agentic"):
            providers = list(PROVIDER_META.keys())
            print(dim("  Providers: "
                      + ", ".join(f"{i+1}={p}" for i, p in enumerate(providers))))
            p = _safe_input(dim("  Provider [1-N, default=1 openai]: "), "").strip()
            provider = (providers[int(p) - 1]
                        if p.isdigit() and 1 <= int(p) <= len(providers)
                        else "openai")
            data["provider"] = provider

            meta = PROVIDER_META[provider]
            print(dim(f"  Suggested models: "
                      + ", ".join(meta["models"][:4])))
            if meta.get("vision_models"):
                print(dim("  Vision models: "
                          + ", ".join(meta["vision_models"][:4])))
            model = _safe_input(dim(f"  Model [default={meta['default_model']}]: "),
                                "").strip()
            data["model"] = model or meta["default_model"]

            sp = _safe_input(
                dim("  System prompt (Enter for default): "), "").strip()
            data["system_prompt"] = sp or "You are a helpful assistant."

            mr = _safe_input(
                dim("  Max rounds (Enter for global default): "), "").strip()
            if mr:
                try:
                    data["max_rounds"] = int(mr)
                except ValueError:
                    pass
        else:
            print(dim("  Use {name} and {input} as placeholders."))
            cmd = _safe_input(dim("  Command: "), "").strip()
            data["command"] = cmd

        self.manager.agents[name] = data
        self.manager.save_agents()
        print(green(f"  ✓ Created '{name}' [{atype}]"))

    def _agent_edit_wizard(self, name):
        ag = self.manager.get_agent(name)
        if not ag:
            return
        print()
        print(bold(f"  Edit '{name}'"))
        print(dim("  Press Enter to keep current value."))

        new_desc = _safe_input(
            dim(f"  Description [{ag.get('description', '')}]: "), "").strip()
        if new_desc:
            ag["description"] = new_desc

        atype = ag.get("type", "shell")

        if atype in ("llm", "agentic"):
            p = ag.get("provider", "openai")
            new_p = _safe_input(
                dim(f"  Provider [{p}] ({', '.join(PROVIDER_META.keys())}): "),
                "").strip()
            if new_p and new_p in PROVIDER_META:
                ag["provider"] = new_p

            m = ag.get("model", "")
            new_m = _safe_input(dim(f"  Model [{m}]: "), "").strip()
            if new_m:
                ag["model"] = new_m

            sp = ag.get("system_prompt", "")
            print(dim(f"  Current system prompt ({len(sp)} chars):"))
            for line in (sp or "").splitlines()[:3]:
                print(dim(f"    {line}"))
            new_sp = _safe_input(
                dim("  New system prompt (\\n for newlines, Enter to keep): "),
                "").strip()
            if new_sp:
                ag["system_prompt"] = new_sp.replace("\\n", "\n")

            mr = ag.get("max_rounds", "")
            new_mr = _safe_input(
                dim(f"  Max rounds [{mr or 'global'}]: "), "").strip()
            if new_mr:
                try:
                    ag["max_rounds"] = int(new_mr)
                except ValueError:
                    pass
        else:
            cmd = ag.get("command", "")
            if isinstance(cmd, list):
                cmd = json.dumps(cmd)
            preview = (str(cmd)[:80] + "…") if len(str(cmd)) > 80 else str(cmd)
            new_cmd = _safe_input(
                dim(f"  Command [{preview}]: "), "").strip()
            if new_cmd:
                ag["command"] = new_cmd

        self.manager.save_agents()
        print(green(f"  ✓ Saved '{name}'"))

    # ------------------------------------------------------------------
    def _cmd_keys(self):
        providers = list(PROVIDER_META.keys())
        while True:
            keys = self.manager.settings.get("keys", {})
            auto_env = bool(self.manager.settings.get("auto_env", True))
            print()
            print(bold("  Providers / API keys"))
            for i, p in enumerate(providers, 1):
                meta = PROVIDER_META[p]
                stored = bool(keys.get(p))
                env_set = auto_env and bool(os.getenv(meta["key_env"], ""))
                if stored:
                    mark = green("✓"); src = "stored"
                elif env_set:
                    mark = green("✓"); src = "env"
                else:
                    mark = yellow("⚠"); src = "missing"
                print(f"   {i:2d}. {mark} {meta['label']:14s} "
                      f"{dim(f'[{src}]')}")
            print(dim("     0. done"))
            ans = _safe_input(dim("  edit provider [0-N]: "), "").strip()
            if ans == "0" or not ans:
                return
            if not (ans.isdigit() and 1 <= int(ans) <= len(providers)):
                continue
            p = providers[int(ans) - 1]
            meta = PROVIDER_META[p]
            existing = keys.get(p, "")
            shown = ((existing[:4] + "…" + existing[-4:])
                     if len(existing) > 10 else (existing or "(empty)"))
            print(dim(f"  current stored: {shown}"))
            print(dim(f"  env var {meta['key_env']}: "
                      f"{'set' if os.getenv(meta['key_env']) else 'unset'}"))
            print(dim("  set new key  ·  '-' to delete  ·  't' to test  ·  "
                      "Enter to keep"))
            val = _safe_input(dim("  › "), "").strip()
            if val == "-":
                keys.pop(p, None)
                self.manager.settings["keys"] = keys
                self.manager.save_settings()
                print(yellow(f"  deleted key for {p}"))
            elif val.lower() == "t":
                self._test_provider_key(p)
            elif val:
                keys[p] = val
                self.manager.settings["keys"] = keys
                self.manager.save_settings()
                print(green(f"  saved key for {p}"))

    def _test_provider_key(self, provider):
        key = self.manager.settings.get("keys", {}).get(provider, "")
        if not key and self.manager.settings.get("auto_env", True):
            key = os.getenv(PROVIDER_META[provider]["key_env"], "")
        if not key:
            print(red("  no key available to test"))
            return
        model = PROVIDER_META[provider]["default_model"]
        custom = _safe_input(
            dim(f"  test model [{model}]: "), "").strip()
        if custom:
            model = custom
        print(dim("  testing…"))
        ok, msg = core._test_key(provider, key, model)
        if ok:
            print(green(f"  {msg}"))
        else:
            print(red(f"  {msg}"))

    # ------------------------------------------------------------------
    _SETTINGS = [
        ("max_rounds", "Max agentic rounds", "int", 5, 500),
        ("long_term_max_rounds", "Long-term max rounds", "int", 20, 2000),
        ("long_term_watchdog_seconds", "Long-term watchdog (s)", "int", 60, 86400),
        ("watchdog_seconds", "Default watchdog (s)", "int", 30, 86400),
        ("max_retries", "Max retries per step", "int", 0, 10),
        ("memory_enabled", "Memory enabled", "bool", None, None),
        ("strict_mode", "Strict mode (no Skip)", "bool", None, None),
        ("supervisor_enabled", "Supervisor (verify before done)", "bool", None, None),
        ("dry_run", "Dry run (no execution)", "bool", None, None),
        ("auto_confirm", "Auto-confirm tools", "bool", None, None),
        ("sandbox_shell", "Sandbox shell (bwrap)", "bool", None, None),
        ("scheduler_enabled", "Scheduler enabled", "bool", None, None),
        ("auto_env", "Read keys from environment", "bool", None, None),
        ("terminal_show_thinking", "Show reasoning (terminal)", "bool", None, None),
    ]

    def _cmd_settings_show(self):
        print()
        print(bold("  Settings"))
        s = self.manager.settings
        for key, label, kind, _mn, _mx in self._SETTINGS:
            v = s.get(key, False if kind == "bool" else 0)
            if kind == "bool":
                mark = green("●") if v else dim("○")
                print(f"   {mark} {label}")
            else:
                print(f"   · {label}: {v}")
        if self._long_term_default:
            print(yellow("   · long-term mode is ON"))
        print()

    def _cmd_settings(self):
        while True:
            print()
            print(bold("  Settings"))
            s = self.manager.settings
            for i, (key, label, kind, _mn, _mx) in enumerate(self._SETTINGS, 1):
                v = s.get(key, False if kind == "bool" else 0)
                if kind == "bool":
                    mark = green("●") if v else dim("○")
                    print(f"   {i:2d}. {mark} {label}")
                else:
                    print(f"   {i:2d}. {label}: {v}")
            print(dim("     0. save & exit"))
            ans = _safe_input(dim("  edit #: "), "").strip()
            if ans == "0" or not ans:
                break
            if not (ans.isdigit() and 1 <= int(ans) <= len(self._SETTINGS)):
                continue
            key, label, kind, mn, mx = self._SETTINGS[int(ans) - 1]
            if kind == "bool":
                s[key] = not bool(s.get(key, False))
                print(f"   {label} → {'on' if s[key] else 'off'}")
            else:
                cur = s.get(key, mn or 0)
                new = _safe_input(dim(f"   {label} [{cur}]: "), "").strip()
                if new:
                    try:
                        v = int(new)
                        if mn is not None and v < mn:
                            v = mn
                        if mx is not None and v > mx:
                            v = mx
                        s[key] = v
                        print(f"   {label} → {v}")
                    except ValueError:
                        print(red("   not a number"))
        self.manager.save_settings()
        self.confirm.auto_yes = bool(
            self.manager.settings.get("auto_confirm", False))
        self.show_thinking = bool(
            self.manager.settings.get("terminal_show_thinking", False))
        self._watchdog = int(
            self.manager.settings.get("watchdog_seconds", 600))
        print(green("  ✓ Settings saved"))

    def _cmd_longterm(self, rest):
        if rest and rest[0].lower() in ("on", "off"):
            self._long_term_default = rest[0].lower() == "on"
        else:
            self._long_term_default = not self._long_term_default
        self.manager.settings["terminal_long_term_default"] = \
            self._long_term_default
        self.manager.save_settings()
        state = "ON" if self._long_term_default else "OFF"
        print(green(f"  long-term mode: {state}"))
        if self._long_term_default:
            print(dim("  New tasks will use long_term_max_rounds="
                      f"{self.manager.settings.get('long_term_max_rounds', 200)}"
                      f" and long_term_watchdog_seconds="
                      f"{self.manager.settings.get('long_term_watchdog_seconds', 3600)}"))

    # ------------------------------------------------------------------
    def _cmd_schedules(self):
        if not self.manager.settings.get("scheduler_enabled", True):
            print(yellow("  scheduler is disabled — enable in /settings"))
            return
        while True:
            scheds = self.sched_store.all()
            print()
            print(bold("  Scheduled Tasks"))
            if not scheds:
                print(dim("  (none)"))
            else:
                for i, s in enumerate(scheds, 1):
                    when = (s.get("run_at", "") or "").replace("T", " ")[:16]
                    status = s.get("status", "?")
                    repeat = s.get("repeat", "none")
                    lt = " [long]" if s.get("long_term") else ""
                    enabled = ("" if s.get("enabled", True)
                               else red(" (disabled)"))
                    mark = green("✓") if status == "done" else (
                        yellow("▶") if status == "running" else "·")
                    print(f"   {i:2d}. {mark} {s['id'][:6]} {dim(when)}  "
                          f"{s['agent']:22s} {dim(f'[{repeat}]{lt}')} "
                          f"{dim(status)}{enabled}")
            print(dim("  a=add  e=edit  d=delete  r=run now  t=toggle  "
                      "o=show output  Enter=back"))
            ans = _safe_input(dim("  action: "), "").strip().lower()
            if not ans:
                return
            if ans == "a":
                self._schedule_add_wizard()
            elif ans in ("e", "d", "r", "t", "o"):
                if not scheds:
                    continue
                idx = _safe_input(
                    dim(f"  {ans} # [1-{len(scheds)}]: "), "").strip()
                if not (idx.isdigit() and 1 <= int(idx) <= len(scheds)):
                    continue
                sid = scheds[int(idx) - 1]["id"]
                if ans == "e":
                    self._schedule_edit_wizard(sid)
                elif ans == "d":
                    c = _safe_input(red(f"  delete {sid[:6]}? [y/N] "),
                                     "").strip().lower()
                    if c == "y":
                        self.sched_store.remove(sid)
                        print(green("  deleted"))
                elif ans == "r":
                    if self.scheduler:
                        self.scheduler.run_now(sid)
                        print(yellow(f"  ▶ fired {sid[:6]}"))
                elif ans == "t":
                    s = self.sched_store.get(sid)
                    self.sched_store.update(
                        sid, enabled=not s.get("enabled", True))
                    print(green("  toggled"))
                elif ans == "o":
                    s = self.sched_store.get(sid)
                    print()
                    print(bold(f"  Schedule {sid[:6]} — {s['agent']}"))
                    print(dim(f"  when:   {s.get('run_at', '')}"))
                    print(dim(f"  repeat: {s.get('repeat', 'none')}"))
                    print(dim(f"  status: {s.get('status', '?')}"))
                    print(dim(f"  input:  {s.get('input', '')[:200]}"))
                    out = s.get("last_output", "")
                    print()
                    print(bold("  last output:"))
                    for line in (out or "(empty)").splitlines()[:20]:
                        print(f"    {line}")

    def _schedule_add_wizard(self):
        print()
        print(bold("  + New Schedule"))
        names = self.manager.get_agent_names()
        if not names:
            print(red("  no agents available"))
            return
        print(dim("  Agents: " + ", ".join(f"{i+1}={n}" for i, n in enumerate(names))))
        a = _safe_input(dim("  Agent # [1]: "), "").strip()
        agent = (names[int(a) - 1]
                 if a.isdigit() and 1 <= int(a) <= len(names)
                 else names[0])

        print(dim("  Input (use \\n for newlines):"))
        inp = _safe_input(dim("  › "), "").strip().replace("\\n", "\n")
        if not inp:
            print(red("  cancelled — empty input"))
            return

        default_when = (datetime.now() + timedelta(minutes=5)).strftime(
            "%Y-%m-%d %H:%M")
        when_s = _safe_input(
            dim(f"  Run at [YYYY-MM-DD HH:MM, default {default_when}]: "),
            "").strip()
        if not when_s:
            run_at = datetime.now() + timedelta(minutes=5)
        else:
            try:
                run_at = datetime.strptime(when_s, "%Y-%m-%d %H:%M")
            except ValueError:
                print(red("  invalid time — use YYYY-MM-DD HH:MM"))
                return

        repeat = _safe_input(
            dim("  Repeat [none/hourly/daily/weekly, default none]: "),
            "").strip().lower() or "none"
        if repeat not in ("none", "hourly", "daily", "weekly"):
            repeat = "none"

        lt = _safe_input(
            dim("  Long-term task? [y/N]: "), "").strip().lower() == "y"

        self.sched_store.add(agent=agent, input_=inp, run_at=run_at,
                              repeat=repeat, long_term=lt)
        print(green(f"  ✓ Scheduled for "
                    f"{run_at.strftime('%Y-%m-%d %H:%M')}"
                    f"{' (' + repeat + ')' if repeat != 'none' else ''}"))

    def _schedule_edit_wizard(self, sid):
        s = self.sched_store.get(sid)
        if not s:
            return
        print()
        print(bold(f"  Edit Schedule {sid[:6]}"))
        print(dim("  Press Enter to keep current value."))

        names = self.manager.get_agent_names()
        print(dim(f"  current agent: {s['agent']}"))
        print(dim("  Agents: " + ", ".join(f"{i+1}={n}" for i, n in enumerate(names))))
        a = _safe_input(dim("  new agent # (Enter to keep): "), "").strip()
        agent = s["agent"]
        if a.isdigit() and 1 <= int(a) <= len(names):
            agent = names[int(a) - 1]

        cur_inp = s.get("input", "")
        print(dim(f"  current input: {cur_inp[:100]}"
                  f"{'…' if len(cur_inp) > 100 else ''}"))
        new_inp = _safe_input(
            dim("  new input (\\n for newlines, Enter to keep): "),
            "").strip().replace("\\n", "\n")
        input_ = new_inp or cur_inp

        cur_when = (s.get("run_at", "") or "").replace("T", " ")[:16]
        new_when = _safe_input(
            dim(f"  run at [{cur_when}]: "), "").strip()
        run_at_str = s.get("run_at", "")
        if new_when:
            try:
                dt = datetime.strptime(new_when, "%Y-%m-%d %H:%M")
                run_at_str = dt.isoformat(timespec="seconds")
            except ValueError:
                print(red("  invalid time — keeping current"))

        cur_rep = s.get("repeat", "none")
        new_rep = _safe_input(
            dim(f"  repeat [{cur_rep}] (none/hourly/daily/weekly): "),
            "").strip().lower()
        repeat = new_rep if new_rep in ("none", "hourly", "daily", "weekly") \
            else cur_rep

        cur_lt = bool(s.get("long_term", False))
        lt_ans = _safe_input(
            dim(f"  long-term [{'y' if cur_lt else 'n'}] (y/n, Enter to keep): "),
            "").strip().lower()
        if lt_ans == "y":
            long_term = True
        elif lt_ans == "n":
            long_term = False
        else:
            long_term = cur_lt

        self.sched_store.update(
            sid, agent=agent, input=input_, run_at=run_at_str,
            repeat=repeat, long_term=long_term)
        print(green(f"  ✓ Saved schedule {sid[:6]}"))

    # ------------------------------------------------------------------
    def _cmd_memory(self, rest):
        if not self.current_agent:
            print(yellow("  no agent selected"))
            return
        mem = self.manager.get_memory(self.current_agent)
        count = mem.count() if mem else 0
        print(dim(f"  {self.current_agent}: {count} messages"))
        if rest and rest[0] == "clear":
            ans = _safe_input(dim("  clear memory? [y/N] "), "").strip().lower()
            if ans in ("y", "yes"):
                self.manager.clear_memory(self.current_agent)
                print(green("  cleared."))

    def _cmd_history(self):
        recent = self.manager.history.get_recent(20)
        print()
        if not recent:
            print(dim("  no history"))
            return
        print(bold("  Recent tasks"))
        for h in recent:
            mark = green("✓") if h.get("success") else red("✕")
            print(f"   {mark} {dim(h.get('agent', '')):>28s}  "
                  f"{h.get('command', '')[:60]}")

    def _cmd_tasks(self):
        tasks = self.monitor.get_tasks()
        print()
        if not tasks:
            print(dim("  no tasks yet"))
            return
        print(bold("  Tasks"))
        for t in tasks[-15:]:
            st = t.get("status", "?")
            mark = yellow("▶") if st == "running" else green("✓")
            dur = t.get("duration")
            dur_s = f"{dur:.1f}s" if dur else "…"
            print(f"   {mark} {dim(t.get('agent', '')):>28s}  "
                  f"{dur_s:>8s}  {t.get('input', '')[:40]}")

    def _cmd_perf(self):
        s = self.perf.summary()
        print()
        print(bold("  Perf"))
        print(f"   LLM calls   : {s['llm_calls']}")
        print(f"   LLM avg ms  : {s['llm_avg_ms']:.0f}")
        print(f"   tokens in   : {s['tokens_in']}")
        print(f"   tokens out  : {s['tokens_out']}")
        print()
        if s["actions"]:
            print(bold("  Tools"))
            for name, ok_rate, avg, total in s["actions"]:
                print(f"   {name:20s}  "
                      f"{ok_rate * 100:3.0f}% ok  {avg:6.0f} ms  {total}×")

    def _toggle_thinking(self, rest):
        if rest and rest[0] in ("on", "off"):
            self.show_thinking = rest[0] == "on"
        else:
            self.show_thinking = not self.show_thinking
        self.manager.settings["terminal_show_thinking"] = self.show_thinking
        self.manager.save_settings()
        print(dim(f"  thinking: {'on' if self.show_thinking else 'off'}"))

    # ------------------------------------------------------------------
    def _run_task(self, inp):
        if not self.current_agent:
            print(yellow("  no agent — use /agent"))
            return
        if self._is_running:
            print(yellow("  busy — a task is already running"))
            return

        agent = self.manager.get_agent(self.current_agent)
        if agent.get("type") in ("llm", "agentic") and not inp:
            return

        while True:
            try:
                self.ui_events.get_nowait()
            except queue.Empty:
                break

        lt_tag = " ⏳" if self._long_term_default else ""
        print()
        print(cyan("  You"))
        for line in inp.splitlines() or [inp]:
            print(f"    {line}")
        print()
        print(green(f"  {self.current_agent}{lt_tag}"))

        profile_backup = None
        if agent.get("type") == "agentic":
            profile = self.manager.settings.get("device_profile")
            if profile:
                profile_backup = agent.get("system_prompt", "")
                profile_txt = ("\n\nUser device profile:\n"
                               + json.dumps(profile, indent=2, default=str))
                agent["system_prompt"] = (profile_backup or "") + profile_txt

        self._done = threading.Event()
        self._started = time.time()
        self._is_running = True
        self._task_long_term = self._long_term_default

        def cb(out):
            self.result_queue.put(out)
            self._done.set()

        try:
            self.manager.run_agent(self.current_agent, inp, cb,
                                   long_term=self._task_long_term)
            self._wait_for_task()
        finally:
            if profile_backup is not None:
                agent["system_prompt"] = profile_backup
            self._is_running = False

    def _wait_for_task(self):
        cancelled = False
        wd = (int(self.manager.settings.get("long_term_watchdog_seconds",
                                            3600))
              if self._task_long_term else self._watchdog)
        try:
            while not self._done.is_set():
                self._drain_ui()
                self._process_confirm()

                if time.time() - self._started > wd:
                    if not cancelled:
                        print(yellow("    ⏰ watchdog — cancelling"))
                        self.manager.cancel_current()
                        self.confirm.cancel_all()
                        cancelled = True

                try:
                    self._done.wait(0.15)
                except KeyboardInterrupt:
                    print(yellow("\n    ■ cancelling…"))
                    self.manager.cancel_current()
                    self.confirm.cancel_all()
                    cancelled = True
        except Exception as e:
            print(red(f"\n    error: {e}"))

        self._drain_ui()

        try:
            out = self.result_queue.get_nowait()
        except queue.Empty:
            out = "(no response)"
        print()
        body = (out or "").strip() or "(no response)"
        for line in body.splitlines():
            print(f"    {line}")
        print()

    def _drain_ui(self):
        try:
            while True:
                kind, payload = self.ui_events.get_nowait()
                if kind == "phase":
                    print(dim(f"    · {payload}"))
                elif kind == "stream":
                    if self.show_thinking:
                        text = str(payload).strip()
                        if text:
                            for line in text.splitlines():
                                print(purple(f"    │ {line}"))
                elif kind == "step":
                    i, total, desc, state = payload
                    mark = {"running": "▶", "ok": "✓",
                            "fail": "✕"}.get(state, "•")
                    label = (f"[{i}/{total}] {mark} {desc}" if i
                             else f"{mark} {desc}")
                    color = {"ok": green, "fail": red}.get(state, dim)
                    print("    " + color(label))
        except queue.Empty:
            pass

    def _process_confirm(self):
        try:
            req = self.confirm.requests.get_nowait()
        except queue.Empty:
            return

        print()
        print(yellow(f"  ⚠ {req['title']}"))
        for line in str(req["message"]).splitlines():
            print(f"     {line}")

        try:
            if req["kind"] == "yesno":
                ans = input(dim("  proceed? [y/N] ")).strip().lower()
                _pop_readline_history()
                req["result"]["value"] = ans in ("y", "yes")
            elif req["kind"] == "input":
                v = input(dim("  › "))
                _pop_readline_history()
                req["result"]["value"] = v
            elif req["kind"] == "choice":
                opts = req["options"]
                for i, o in enumerate(opts, 1):
                    print(f"     {i}. {o}")
                while True:
                    ans = input(dim(f"  choice [1-{len(opts)}]: ")).strip()
                    if ans.isdigit() and 1 <= int(ans) <= len(opts):
                        _pop_readline_history()
                        req["result"]["value"] = opts[int(ans) - 1]
                        break
                    print(red(f"  enter 1-{len(opts)}"))
        except (EOFError, KeyboardInterrupt):
            print(yellow("\n  (interrupted — using safe default)"))
            if req["kind"] == "choice":
                opts = req.get("options", [])
                req["result"]["value"] = opts[-1] if opts else None
            else:
                req["result"]["value"] = None

        req["event"].set()

    def _on_exit(self):
        try:
            if self.scheduler:
                self.scheduler.stop()
        except Exception:
            pass
        try:
            self.manager.cancel_current()
        except Exception:
            pass
        try:
            self.mcp_mgr.close()
        except Exception:
            pass
        try:
            BrowserSession.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="AI Buddy Terminal — CLI companion to app.py")
    parser.add_argument("--agent", help="agent to start with")
    parser.add_argument("--input", help="run one task and exit")
    parser.add_argument("--long-term", action="store_true",
                        help="run with long-term mode (extended rounds)")
    parser.add_argument("--list-agents", action="store_true",
                        help="list available agents and exit")
    parser.add_argument("--list-keys", action="store_true",
                        help="show stored / env API key status and exit")
    parser.add_argument("--setup", action="store_true",
                        help="re-run the device profile wizard and exit")
    args = parser.parse_args()

    buddy = TerminalBuddy()

    if args.long_term:
        buddy._long_term_default = True

    if args.setup:
        first_launch_wizard(buddy.manager)
        return 0

    if args.list_agents:
        for n in buddy.manager.get_agent_names():
            ag = buddy.manager.get_agent(n)
            mr = ag.get("max_rounds") or buddy.manager.settings.get(
                "max_rounds", 40)
            vis = "👁" if buddy._agent_vision(n) else " "
            print(f"{vis} {n:32s} [{ag.get('type', '?'):8s}, {mr:3d} rounds] "
                  f"{ag.get('description', '')}")
        return 0

    if args.list_keys:
        keys = buddy.manager.settings.get("keys", {})
        auto_env = bool(buddy.manager.settings.get("auto_env", True))
        for p, meta in PROVIDER_META.items():
            stored = bool(keys.get(p))
            env_set = auto_env and bool(os.getenv(meta["key_env"], ""))
            if stored:
                src = "stored"
            elif env_set:
                src = "env"
            else:
                src = "missing"
            print(f"{meta['label']:14s} {src}")
        return 0

    if args.agent:
        if args.agent in buddy.manager.agents:
            buddy.current_agent = args.agent
        else:
            print(red(f"unknown agent: {args.agent}"))
            return 1

    if args.input:
        buddy._run_task(args.input)
        buddy._on_exit()
        return 0

    return buddy.run()


if __name__ == "__main__":
    sys.exit(main())