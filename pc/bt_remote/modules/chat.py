"""Modul chat: razgovor sa AI agentom kao u VS Code-u, nakačen na agenta u terminalu.

Agent (Claude Code, Codex) radi u svojoj tmux sesiji, istoj koju telefon otvara kao terminal
(terminal.open sa agent i cwd). Chat je samo drugi pogled na tu sesiju:

* razgovor se čita iz zapisa koji agent sam vodi (Claude Code: ~/.claude/projects/…/<id>.jsonl,
  Codex: ~/.codex/sessions/…/rollout-*.jsonl) i prevodi u stavke razgovora;
* poruka sa telefona se „otkuca“ u terminal agenta (zato rade i /komande);
* pitanja agenta (dozvola za alat, izbor u meniju) čitaju se sa ekrana terminala, a odgovor
  je pomjeranje na izabranu opciju i Enter.

Stavka razgovora: {"id", "kind": "user"|"text"|"tool"|"error"|"info", ...}
    user/text/error/info: "text"
    tool: "name", "summary", "status" (running|done|error|denied), "output"

open      -> {chat, seq, state, prompt, activity, footer, items, agent, path}
send      -> poruka (ili /komanda) agentu; pokrene agenta ako ne radi
choose    -> odgovor na pitanje agenta (index opcije)
key       -> poseban taster: interrupt (Esc), mode (Shift+Tab)
new       -> novi razgovor (/clear, /new)
stop      -> ugasi agenta (i njegov terminal)
commands  -> /komande agenta za prijedloge
leave     -> telefon napustio ekran

Događaj chat.event: zaglavlje (chat, seq, state, prompt, activity, footer) i opc. item. Ako
telefonu `seq` preskoči, ponovo pozove open. state: stopped (agent ne radi), starting, idle, working.
"""

from __future__ import annotations

import asyncio
import glob
import hashlib
import json
import os
import re
import shutil
import time
import uuid
from pathlib import Path
from typing import Any

from ..context import current_device
from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..proc import run
from . import projects

MAX_ITEMS = 400
SNAPSHOT_ITEMS = 200
MAX_TEXT = 20_000
MAX_OUTPUT = 4_000
MAX_DETAIL = 3_000
MAX_MESSAGE = 50_000
MAX_PROMPT_TEXT = 3_000
POLL_S = 0.5
START_TIMEOUT_S = 40.0
COMMANDS_TTL_S = 600.0
# Veličina terminala agenta koji pokrene chat (dok se telefon ne zakači kao terminal).
START_COLS, START_ROWS = 110, 40

CHAT_AGENTS = {"claude", "codex"}


def chat_id(agent: str, folder: Path) -> str:
    return f"{agent}-{hashlib.sha1(str(folder).encode()).hexdigest()[:10]}"


def _short(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    half = limit // 2
    return text[:half] + f"\n…({len(text) - limit} znakova izostavljeno)…\n" + text[-half:]


def _tool_output(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict):
                if c.get("type") in ("text", "input_text", "output_text"):
                    parts.append(str(c.get("text", "")))
                elif c.get("type") in ("image", "input_image"):
                    parts.append("[slika]")
        return "\n".join(parts)
    return "" if content is None else str(content)


def _rel(path: Any, folder: Path) -> str:
    p = str(path or "")
    prefix = str(folder) + "/"
    return p[len(prefix):] if p.startswith(prefix) else p


def tool_summary(name: str, inp: dict, folder: Path) -> str:
    """Jedan red o tome šta alat radi (komanda, fajl, pretraga...)."""
    if not isinstance(inp, dict):
        return ""
    if name == "Bash":
        return str(inp.get("command", ""))
    if name in ("Read", "Write", "Edit", "MultiEdit", "NotebookEdit"):
        return _rel(inp.get("file_path") or inp.get("notebook_path"), folder)
    if name in ("Grep", "Glob"):
        where = inp.get("path")
        return str(inp.get("pattern", "")) + (f"  ({_rel(where, folder)})" if where else "")
    if name == "WebFetch":
        return str(inp.get("url", ""))
    if name == "WebSearch":
        return str(inp.get("query", ""))
    if name in ("Task", "Agent"):
        return str(inp.get("description", ""))
    if name == "TodoWrite":
        todos = inp.get("todos")
        return f"{len(todos)} zadataka" if isinstance(todos, list) else ""
    for v in inp.values():
        if isinstance(v, str) and v:
            return v
    return ""


def tool_detail(name: str, inp: dict) -> str:
    """Više detalja o alatu: cijela komanda, sadržaj ili izmjena fajla."""
    if not isinstance(inp, dict):
        return ""
    if name == "Bash":
        return str(inp.get("command", ""))
    if name == "Write":
        return _short(str(inp.get("content", "")), MAX_DETAIL)
    if name == "Edit":
        old = "\n".join("- " + line for line in str(inp.get("old_string", "")).splitlines())
        new = "\n".join("+ " + line for line in str(inp.get("new_string", "")).splitlines())
        return _short(old + "\n" + new, MAX_DETAIL)
    return _short(json.dumps(inp, ensure_ascii=False, indent=1), MAX_DETAIL)


# --- ekran terminala ----------------------------------------------------------------

_FOOTER = re.compile(r"(?i)esc to cancel|enter to confirm|press enter|enter to select|esc back|enter continue|esc to (?:exit|go back|close)")
_NUM_OPT = re.compile(r"^(\s*)([❯›>]\s*)?(\d{1,2})\.\s+(\S.*)$")
_CURSOR_OPT = re.compile(r"^(\s*)([❯›])\s+(\S.*)$")
_SEPARATOR = re.compile(r"^\s*[─━═]{10,}\s*$")
_DECOR = re.compile(r"^\s*[╌┄┈─━═]{10,}\s*$")
_HINT = re.compile(r"\s+\((?:[a-z]|esc|shift\+tab|tab)\)$")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def parse_prompt(lines: list[str]) -> dict | None:
    """Pitanje agenta na dnu ekrana: {"text", "options": [..], "selected"} ili None.

    Prepoznaje menije oba agenta: numerisane opcije („❯ 1. Yes“, „› 1. Yes, proceed (y)“) i
    one bez brojeva („❯ No, exit“ / „  Yes, I trust this folder“), sa redom pomoći ispod
    („Esc to cancel“, „Press enter to confirm or esc to cancel“, „Enter to confirm“).
    """
    lines = [line.rstrip() for line in lines]
    while lines and not lines[-1].strip():
        lines.pop()
    footer = None
    seen = 0
    for i in range(len(lines) - 1, -1, -1):
        if not lines[i].strip():
            continue
        if _FOOTER.search(lines[i]):
            footer = i
            break
        seen += 1
        if seen >= 4:
            return None
    if footer is None:
        return None

    i = footer - 1
    while i >= 0 and not lines[i].strip():
        i -= 1
    bottom = i
    options: list[tuple[int, str, bool]] = []  # (red, tekst, izabrana)
    numbered = False
    num_indent = None
    # Numerisane opcije, odozdo prema gore; redovi dublje uvučeni od broja su nastavak opcije.
    j = bottom
    cont: list[str] = []
    while j >= 0:
        line = lines[j]
        m = _NUM_OPT.match(line)
        if m:
            numbered = True
            num_indent = len(m.group(1)) + len(m.group(2) or "")
            text = " ".join([m.group(4).strip(), *reversed(cont)])
            options.append((j, text, bool(m.group(2) and m.group(2).strip())))
            cont = []
        elif not line.strip():
            if not numbered:
                break
        elif numbered and num_indent is not None and _indent(line) >= num_indent + 2:
            cont.append(line.strip())
        elif not numbered and j > bottom - 12:
            # Prije prve opcije (odozdo) mogu biti samo nastavci; ako ih je previše, nije meni.
            cont.append(line.strip())
        else:
            break
        j -= 1
    if numbered:
        options.reverse()
        top = options[0][0]
        nums = [int(_NUM_OPT.match(lines[r]).group(3)) for r, _, _ in options]
        if nums != list(range(1, len(nums) + 1)) or len(options) < 2:
            return None
    else:
        # Meni bez brojeva: red sa kursorom i susjedi sa tekstom u istoj koloni.
        r0 = next((r for r in range(bottom, max(-1, bottom - 12), -1) if _CURSOR_OPT.match(lines[r])), None)
        if r0 is None:
            return None
        m = _CURSOR_OPT.match(lines[r0])
        col = m.start(3)
        rows = [r0]
        r = r0 - 1
        while r >= 0 and lines[r].strip() and _indent(lines[r]) == col:
            rows.insert(0, r)
            r -= 1
        r = r0 + 1
        while r <= bottom and lines[r].strip() and _indent(lines[r]) == col:
            rows.append(r)
            r += 1
        if len(rows) < 2:
            return None
        options = [(r, lines[r][col:].strip() if r != r0 else m.group(3).strip(), r == r0) for r in rows]
        top = rows[0]

    # Tekst pitanja: redovi iznad opcija do separatora ili dva prazna reda zaredom.
    text_lines: list[str] = []
    r = top - 1
    while r >= 0 and not lines[r].strip():
        r -= 1
    while r >= 0 and len(text_lines) < 30:
        line = lines[r]
        if _SEPARATOR.match(line):
            break
        if not line.strip():
            if r == 0 or not lines[r - 1].strip():
                break
            text_lines.insert(0, "")
        elif not _DECOR.match(line):
            text_lines.insert(0, line)
        r -= 1
    margin = min((_indent(x) for x in text_lines if x.strip()), default=0)
    text = "\n".join(x[margin:] for x in text_lines).strip()
    selected = next((n for n, (_, _, sel) in enumerate(options) if sel), 0)
    return {
        "text": _short(text, MAX_PROMPT_TEXT),
        "options": [_HINT.sub("", o[1]) for o in options],
        "selected": selected,
    }


def _input_line(lines: list[str]) -> int | None:
    """Red polja za poruku: počinje sa ❯/› odmah ispod separatora."""
    for i in range(len(lines) - 1, 0, -1):
        if re.match(r"^[❯›>](\s|$)", lines[i]) and _SEPARATOR.match(lines[i - 1]):
            return i
    return None


def input_ready(lines: list[str]) -> bool:
    """Agent čeka unos (vidi se polje za poruku)."""
    return _input_line(lines) is not None


# „✻ Thinking… (12s · ↓ 1.2k tokens)“, „• Working (3s • esc to interrupt)“
_SPINNER = re.compile(r"^[·✢✳✶✻✽✺*•◦⠁-⣿]\s+\S.*\((?:\d+[hms] ?)+")


def screen_activity(lines: list[str]) -> str:
    """Red iznad polja za poruku koji kaže šta agent upravo radi."""
    i = _input_line(lines)
    if i is None:
        return ""
    for line in reversed(lines[max(0, i - 12) : i - 1]):
        s = line.strip()
        if _SPINNER.match(s):
            return s[:200]
    return ""


def screen_working(lines: list[str]) -> bool:
    return any(re.search(r"(?i)esc to interrupt", line) for line in lines[-8:])


def screen_footer(lines: list[str]) -> str:
    """Red ispod polja za poruku (režim rada, model...)."""
    for i in range(len(lines) - 1, 0, -1):
        if _SEPARATOR.match(lines[i]):
            rest = [x.strip() for x in lines[i + 1 :] if x.strip()]
            return rest[0][:200] if rest else ""
    return ""


# --- tmux ---------------------------------------------------------------------------


class Tmux:
    """Rad sa tmux sesijom agenta (u testovima se mijenja lažnom)."""

    async def exists(self, name: str) -> bool:
        try:
            await run(["tmux", "has-session", "-t", f"={name}"], timeout=5.0)
            return True
        except ActionFailed:
            return False

    async def pane_pid(self, name: str) -> int | None:
        try:
            out = await run(["tmux", "display-message", "-p", "-t", f"={name}:", "#{pane_pid}"], timeout=5.0)
            return int(out.strip())
        except (ActionFailed, ValueError):
            return None

    async def capture(self, name: str) -> list[str]:
        try:
            out = await run(["tmux", "capture-pane", "-p", "-J", "-t", f"={name}:"], timeout=5.0)
        except ActionFailed:
            return []
        return out.split("\n")

    async def start(self, name: str, folder: Path, command: list[str]) -> None:
        env = dict(os.environ)
        env.pop("INVOCATION_ID", None)
        env.pop("JOURNAL_STREAM", None)
        env.setdefault("TERM", "xterm-256color")
        env.setdefault("COLORTERM", "truecolor")
        proc = await asyncio.create_subprocess_exec(
            *tmux_start_command(name, folder, command, detached=True), cwd=str(folder), env=env,
            stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, err = await asyncio.wait_for(proc.communicate(), 15)
        except asyncio.TimeoutError:
            proc.kill()
            raise ActionFailed("tmux se nije pokrenuo na vrijeme") from None
        if proc.returncode != 0:
            raise ActionFailed(f"agent se ne može pokrenuti: {err.decode(errors='replace').strip()}")

    async def paste(self, name: str, text: str) -> None:
        buf = f"rclin-{uuid.uuid4().hex[:8]}"
        proc = await asyncio.create_subprocess_exec(
            "tmux", "load-buffer", "-b", buf, "-", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE,
        )
        _, err = await proc.communicate(text.encode())
        if proc.returncode != 0:
            raise ActionFailed(f"tmux load-buffer: {err.decode(errors='replace').strip()}")
        await run(["tmux", "paste-buffer", "-p", "-d", "-b", buf, "-t", f"={name}:"], timeout=5.0)

    async def keys(self, name: str, *keys: str) -> None:
        await run(["tmux", "send-keys", "-t", f"={name}:", *keys], timeout=5.0)

    async def kill(self, name: str) -> None:
        try:
            await run(["tmux", "kill-session", "-t", f"={name}"], timeout=5.0)
        except ActionFailed:
            pass


def tmux_start_command(name: str, folder: Path, command: list[str], detached: bool = False) -> list[str]:
    """tmux sesija agenta; tmux server (ako se tek pali) radi kao zaseban systemd posao,
    pa restart servisa bt-remote ne gasi agente koji rade."""
    cmd = ["tmux", "new-session"]
    if detached:
        cmd += ["-d", "-x", str(START_COLS), "-y", str(START_ROWS)]
    else:
        cmd += ["-A"]
    cmd += ["-s", name, "-c", str(folder), *command, ";", "set-option", "-t", name, "status", "off"]
    if shutil.which("systemd-run"):
        cmd = ["systemd-run", "--user", "--scope", "--quiet", "--collect", f"--unit=rclin-tmux-{int(time.time() * 1000)}", *cmd]
    return cmd


def descendants(pid: int) -> list[int]:
    """pid i svi njegovi potomci."""
    children: dict[int, list[int]] = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open(f"/proc/{name}/stat", "rb") as f:
                stat = f.read()
        except OSError:
            continue
        fields = stat[stat.rfind(b")") + 2 :].split()
        if len(fields) > 1:
            children.setdefault(int(fields[1]), []).append(int(name))
    out, todo = [], [pid]
    while todo:
        p = todo.pop()
        out.append(p)
        todo.extend(children.get(p, []))
    return out


# --- zapisi agenata -----------------------------------------------------------------


class ClaudeAgent:
    """Claude Code: sesija iz ~/.claude/sessions/<pid>.json, razgovor iz njenog .jsonl zapisa."""

    new_command = "/clear"

    def __init__(self, chat: Chat):
        self.chat = chat
        self._blocks: dict[str, int] = {}
        self.status: str | None = None

    def reset(self) -> None:
        self._blocks.clear()

    def locate(self, pids: list[int]) -> tuple[str | None, Path | None]:
        """(id sesije, putanja zapisa) agenta među procesima; status ide u self.status."""
        self.status = None
        for pid in pids:
            try:
                data = json.loads((projects.HOME / ".claude/sessions" / f"{pid}.json").read_text())
            except (OSError, ValueError):
                continue
            session = data.get("sessionId")
            if not isinstance(session, str):
                continue
            self.status = data.get("status") if isinstance(data.get("status"), str) else None
            found = glob.glob(str(projects.HOME / ".claude/projects" / "*" / f"{glob.escape(session)}.jsonl"))
            return session, (Path(found[0]) if found else None)
        return None, None

    def busy(self) -> bool | None:
        if self.status is None:
            return None
        return self.status in ("busy", "waiting")

    def handle(self, o: dict) -> None:
        chat = self.chat
        if o.get("isSidechain"):
            return
        t = o.get("type")
        if t == "assistant":
            msg = o.get("message") or {}
            mid = str(msg.get("id") or o.get("uuid") or uuid.uuid4().hex)
            for block in msg.get("content") or []:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text" and str(block.get("text", "")).strip():
                    n = self._blocks.get(mid, 0)
                    self._blocks[mid] = n + 1
                    chat.add({"id": f"{mid}:{n}", "kind": "text", "text": _short(str(block["text"]), MAX_TEXT)})
                elif kind == "tool_use":
                    name = str(block.get("name", "?"))
                    inp = block.get("input") or {}
                    chat.add({
                        "id": str(block.get("id")), "kind": "tool", "name": name,
                        "summary": _short(tool_summary(name, inp, chat.folder), 500),
                        "status": "running", "output": "",
                    })
        elif t == "user":
            if o.get("isMeta"):
                return
            uid = str(o.get("uuid") or uuid.uuid4().hex)
            content = (o.get("message") or {}).get("content")
            if isinstance(content, str):
                text = self._user_text(content)
                if text:
                    chat.add({"id": uid, "kind": "user", "text": _short(text, MAX_TEXT)})
                return
            texts = []
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    tid = str(block.get("tool_use_id"))
                    current = chat.get(tid)
                    status = "error" if block.get("is_error") else "done"
                    output = _tool_output(block.get("content"))
                    if block.get("is_error") and re.search(r"(?i)user (?:doesn't want|rejected|denied)|permission", output):
                        status = "denied"
                    if current is not None:
                        chat.update(tid, status=status, output=_short(output, MAX_OUTPUT))
                elif block.get("type") == "text":
                    text = self._user_text(str(block.get("text", "")))
                    if text:
                        texts.append(text)
                elif block.get("type") == "image":
                    texts.append("[slika]")
            if texts:
                chat.add({"id": uid, "kind": "user", "text": _short("\n".join(texts), MAX_TEXT)})
        elif t == "system" and o.get("subtype") in ("api_error",):
            chat.add({"id": str(o.get("uuid") or uuid.uuid4().hex), "kind": "error", "text": _short(str(o.get("content") or o.get("error") or "greška"), MAX_TEXT)})

    @staticmethod
    def _user_text(content: str) -> str:
        s = content.strip()
        if not s:
            return ""
        m = re.match(r"<command-name>(/?[^<]*)</command-name>", s)
        if m:
            name = m.group(1).strip()
            args = re.search(r"<command-args>(.*?)</command-args>", s, re.S)
            name = name if name.startswith("/") else "/" + name
            return f"{name} {args.group(1).strip()}".strip() if args else name
        if s.startswith("<") or s.startswith("[Request interrupted"):
            return ""
        return content

    async def commands(self) -> list[dict]:
        """/komande: Claude Code ih javlja na početku rada u stream-json režimu."""
        binary = projects.find_agent("claude")
        if binary is None:
            return []
        proc = await asyncio.create_subprocess_exec(
            binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            cwd=str(self.chat.folder), stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=32 * 1024 * 1024, start_new_session=True,
        )
        out: list[dict] = []
        try:
            assert proc.stdin is not None and proc.stdout is not None
            proc.stdin.write(b'{"type":"control_request","request_id":"rclin-cmds","request":{"subtype":"initialize"}}\n')
            await proc.stdin.drain()

            async def read() -> None:
                assert proc.stdout is not None
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        return
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    if o.get("type") == "control_response":
                        resp = (o.get("response") or {}).get("response") or {}
                        for c in resp.get("commands") or []:
                            if isinstance(c, dict) and c.get("name") and not str(c["name"]).startswith("__"):
                                out.append({"name": "/" + str(c["name"]), "description": str(c.get("description", ""))[:200],
                                            "hint": str(c.get("argumentHint", ""))[:100]})
                        return

            await asyncio.wait_for(read(), 20)
        except (asyncio.TimeoutError, OSError):
            pass
        finally:
            if proc.returncode is None:
                proc.kill()
            await proc.wait()
        names = {c["name"] for c in out}
        for name, desc in CLAUDE_EXTRA_COMMANDS:
            if name not in names:
                out.append({"name": name, "description": desc, "hint": ""})
        return out


CLAUDE_EXTRA_COMMANDS = [
    ("/resume", "Resume a previous conversation"),
    ("/status", "Show version, model, account and connectivity"),
    ("/permissions", "Manage allow & deny tool permission rules"),
    ("/memory", "Edit Claude memory files"),
    ("/help", "Show help and available commands"),
]

CODEX_COMMANDS = [
    ("/model", "choose what model and reasoning effort to use"),
    ("/permissions", "choose what Codex is allowed to do"),
    ("/new", "start a new chat during a conversation"),
    ("/compact", "summarize conversation to prevent hitting the context limit"),
    ("/diff", "show git diff (including untracked files)"),
    ("/review", "review my current changes and find issues"),
    ("/status", "show current session configuration and token usage"),
    ("/plan", "switch to Plan mode"),
    ("/goal", "set or view the goal for a long-running task"),
    ("/init", "create an AGENTS.md file with instructions for Codex"),
    ("/resume", "resume a saved chat"),
    ("/fork", "fork the current chat"),
    ("/mention", "mention a file"),
    ("/fast", "2x speed, increased usage"),
    ("/usage", "view account usage or use a usage limit reset"),
    ("/skills", "use skills to improve how Codex performs specific tasks"),
    ("/memories", "configure memory use and generation"),
    ("/recap", "summarize the current conversation now"),
    ("/rename", "rename the current thread"),
    ("/export", "export the conversation as markdown"),
    ("/worktree", "start or continue a conversation in a new worktree"),
    ("/side", "start a side conversation"),
    ("/agents", "open the agent command center"),
    ("/hooks", "view and manage lifecycle hooks"),
    ("/experimental", "toggle experimental features"),
    ("/config", "configure Codex preferences"),
    ("/pwd", "show the current working directory"),
    ("/archive", "archive this session"),
]


class CodexAgent:
    """Codex: razgovor iz rollout-*.jsonl fajla koji proces agenta drži otvoren."""

    new_command = "/new"

    def __init__(self, chat: Chat):
        self.chat = chat
        self.running_turn = False

    def reset(self) -> None:
        self.running_turn = False

    def locate(self, pids: list[int]) -> tuple[str | None, Path | None]:
        root = str(projects.HOME / ".codex/sessions") + "/"
        found: list[str] = []
        for pid in pids:
            try:
                fds = os.listdir(f"/proc/{pid}/fd")
            except OSError:
                continue
            for fd in fds:
                try:
                    target = os.readlink(f"/proc/{pid}/fd/{fd}")
                except OSError:
                    continue
                if target.startswith(root) and os.path.basename(target).startswith("rollout-") and target.endswith(".jsonl"):
                    found.append(target)
        if not found:
            return None, None
        path = max(set(found), key=lambda p: os.path.getmtime(p) if os.path.exists(p) else 0)
        return os.path.basename(path), Path(path)

    def busy(self) -> bool | None:
        return self.running_turn

    def handle(self, o: dict) -> None:
        if o.get("type") != "event_msg":
            return
        p = o.get("payload") or {}
        kind = p.get("type")
        if kind == "task_started":
            self.running_turn = True
        elif kind in ("task_complete", "turn_aborted"):
            self.running_turn = False
            if kind == "turn_aborted":
                self.chat.add({"id": uuid.uuid4().hex, "kind": "info", "text": "Prekinuto."})
        elif kind == "error":
            self.chat.add({"id": uuid.uuid4().hex, "kind": "error", "text": _short(str(p.get("message", "greška")), MAX_TEXT)})
        elif kind in ("item_started", "item_completed"):
            item = p.get("item")
            if isinstance(item, dict):
                self._item(item, done=kind == "item_completed")

    @staticmethod
    def _text(content: Any) -> str:
        if isinstance(content, str):
            return content
        parts = []
        for c in content or []:
            if isinstance(c, dict) and isinstance(c.get("text"), str):
                parts.append(c["text"])
        return "\n".join(parts)

    def _item(self, item: dict, done: bool) -> None:
        chat = self.chat
        t = item.get("type")
        iid = str(item.get("id") or uuid.uuid4().hex)
        if t == "UserMessage":
            text = self._text(item.get("content"))
            if text.strip() and done:
                chat.add({"id": iid, "kind": "user", "text": _short(text, MAX_TEXT)})
        elif t == "AgentMessage":
            text = self._text(item.get("content"))
            if text.strip() and done:
                chat.add({"id": iid, "kind": "text", "text": _short(text, MAX_TEXT)})
        elif t in ("Reasoning", "HookPrompt", "Plan"):
            return
        elif t == "ContextCompaction":
            if done:
                chat.add({"id": iid, "kind": "info", "text": "Razgovor je sažet."})
        elif t == "CommandExecution":
            cmd = item.get("command")
            if isinstance(cmd, list):
                cmd = cmd[2] if len(cmd) == 3 and cmd[1] in ("-lc", "-c") else " ".join(str(c) for c in cmd)
            status = "running"
            if done:
                st = str(item.get("status", "")).lower()
                code = item.get("exit_code")
                status = "denied" if st == "declined" else "error" if st == "failed" or (isinstance(code, int) and code != 0) else "done"
            chat.add({"id": iid, "kind": "tool", "name": "Bash", "summary": _short(str(cmd or ""), 500), "status": status,
                      "output": _short(str(item.get("aggregated_output") or ""), MAX_OUTPUT)})
        elif t in ("FileChange", "PatchApply"):
            changes = item.get("changes")
            paths: list[str] = []
            diffs: list[str] = []
            if isinstance(changes, dict):
                changes = [{"path": k, **(v if isinstance(v, dict) else {})} for k, v in changes.items()]
            for c in changes or []:
                if isinstance(c, dict):
                    paths.append(_rel(c.get("path"), chat.folder))
                    if isinstance(c.get("diff") or c.get("unified_diff"), str):
                        diffs.append(c.get("diff") or c.get("unified_diff"))
            st = str(item.get("status", "")).lower()
            status = "running" if not done else "denied" if st == "declined" else "error" if st == "failed" else "done"
            chat.add({"id": iid, "kind": "tool", "name": "Edit", "summary": ", ".join(paths)[:500], "status": status,
                      "output": _short("\n".join(diffs), MAX_OUTPUT)})
        else:
            name = str(item.get("tool") or item.get("name") or t or "?")
            summary = ""
            for key in ("query", "path", "url", "command", "server"):
                if isinstance(item.get(key), str):
                    summary = item[key]
                    break
            status = "done" if done else "running"
            if done and (item.get("error") or str(item.get("status", "")).lower() == "failed"):
                status = "error"
            chat.add({"id": iid, "kind": "tool", "name": name, "summary": _short(summary, 500), "status": status, "output": ""})

    async def commands(self) -> list[dict]:
        return [{"name": n, "description": d, "hint": ""} for n, d in CODEX_COMMANDS]


AGENT_KINDS = {"claude": ClaudeAgent, "codex": CodexAgent}


class Chat:
    """Pogled na jednog agenta (agent + folder) u njegovoj tmux sesiji."""

    def __init__(self, module: ChatModule, agent: str, folder: Path):
        self.module = module
        self.agent = agent
        self.folder = folder
        self.id = chat_id(agent, folder)
        from .terminal import tmux_session

        self.session_name = tmux_session(agent, folder)
        self.kind = AGENT_KINDS[agent](self)
        self.items: list[dict] = []
        self._index: dict[str, dict] = {}
        self.state = "stopped"
        self.prompt: dict | None = None
        self.activity = ""
        self.footer = ""
        self.ready = False
        self.seq = 0
        self.watchers: set[str] = set()
        self.transcript: Path | None = None
        self.session: str | None = None
        self._offset = 0
        self._partial = b""
        self._pending: list[str] = []
        self._poll_task: asyncio.Task | None = None
        self._starting_since: float | None = None
        self._lock = asyncio.Lock()
        self._header: tuple | None = None
        self._commands: tuple[float, list[dict]] | None = None

    @property
    def tmux(self) -> Tmux:
        return self.module.tmux

    # --- stavke -------------------------------------------------------------

    def get(self, item_id: str) -> dict | None:
        return self._index.get(item_id)

    def add(self, item: dict) -> None:
        if item["id"] in self._index:
            current = self._index[item["id"]]
            if all(current.get(k) == v for k, v in item.items()):
                return
            current.update(item)
            self._emit(current)
            return
        self.items.append(item)
        self._index[item["id"]] = item
        if len(self.items) > MAX_ITEMS:
            old = self.items.pop(0)
            self._index.pop(old["id"], None)
        self._emit(item)

    def update(self, item_id: str, **fields: Any) -> None:
        item = self._index.get(item_id)
        if item is not None and any(item.get(k) != v for k, v in fields.items()):
            item.update(fields)
            self._emit(item)

    def _clear(self) -> None:
        self.items.clear()
        self._index.clear()
        self.kind.reset()

    # --- telefon ------------------------------------------------------------

    def header(self) -> dict:
        return {"chat": self.id, "seq": self.seq, "state": self.state, "prompt": self.prompt,
                "activity": self.activity, "footer": self.footer}

    def snapshot(self) -> dict:
        return {**self.header(), "agent": self.agent, "path": str(self.folder), "session": self.session,
                "items": self.items[-SNAPSHOT_ITEMS:]}

    def _emit(self, item: dict | None = None) -> None:
        self.seq += 1
        if item is None:
            self._header = (self.state, json.dumps(self.prompt), self.activity, self.footer)
        if not self.watchers:
            return
        data = self.header()
        if item is not None:
            data["item"] = item
        for device in list(self.watchers):
            self.module.ctx.emit_to(device, "chat.event", data)

    def _emit_header_if_changed(self) -> None:
        if (self.state, json.dumps(self.prompt), self.activity, self.footer) != self._header:
            self._emit()

    # --- praćenje agenta ------------------------------------------------------

    def watch(self) -> None:
        if self._poll_task is None or self._poll_task.done():
            self._poll_task = asyncio.get_running_loop().create_task(self._poll_loop())

    def unwatch_if_unused(self) -> None:
        if not self.watchers and not self._pending and self._poll_task is not None:
            self._poll_task.cancel()
            self._poll_task = None

    async def _poll_loop(self) -> None:
        try:
            while self.watchers or self._pending:
                try:
                    await self.refresh()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.module.log.exception("chat: greška pri praćenju agenta")
                await asyncio.sleep(POLL_S)
        finally:
            if asyncio.current_task() is self._poll_task:
                self._poll_task = None

    async def refresh(self) -> None:
        """Jedan pogled na agenta: radi li, njegov zapis razgovora i ekran."""
        async with self._lock:
            await self._refresh()

    async def _refresh(self) -> None:
        if not await self.tmux.exists(self.session_name):
            self.prompt, self.activity, self.footer, self.ready = None, "", "", False
            if self._starting_since is not None and time.monotonic() - self._starting_since < 3:
                self.state = "starting"
            else:
                if self._starting_since is not None or self._pending:
                    self._starting_since = None
                    if self._pending:
                        self._pending.clear()
                        self.add({"id": uuid.uuid4().hex, "kind": "error",
                                  "text": f"{projects.AGENTS[self.agent]} se zatvorio prije nego što je primio poruku. Otvori terminal da vidiš zašto."})
                self.state = "stopped"
            self._emit_header_if_changed()
            return
        pane = await self.tmux.pane_pid(self.session_name)
        pids = await asyncio.to_thread(descendants, pane) if pane else []
        session, path = await asyncio.to_thread(self.kind.locate, pids)
        if session != self.session or path != self.transcript:
            if session != self.session:
                self._clear()
                self._emit()
            self.session = session
            self.transcript = path
            self._offset = 0
            self._partial = b""
        if self.transcript is not None:
            await asyncio.to_thread(self._read_transcript)

        lines = await self.tmux.capture(self.session_name)
        prompt = parse_prompt(lines)
        self.prompt = prompt
        self.ready = prompt is None and input_ready(lines)
        self.footer = screen_footer(lines) if prompt is None else ""
        busy = self.kind.busy()
        working = screen_working(lines) or bool(busy)
        self.activity = screen_activity(lines) if working else ""
        if self._starting_since is not None:
            if self.ready or prompt is not None:
                self._starting_since = None
            elif time.monotonic() - self._starting_since > START_TIMEOUT_S:
                self._starting_since = None
        if self._starting_since is not None:
            self.state = "starting"
        else:
            self.state = "working" if working or prompt is not None else "idle"
            if self.state == "idle":
                for item in self.items:
                    if item.get("kind") == "tool" and item.get("status") == "running":
                        item["status"] = "done"
                        self._emit(item)
        self._emit_header_if_changed()
        if self._pending and self.ready:
            text = self._pending.pop(0)
            await self._type(text)

    def _read_transcript(self) -> None:
        assert self.transcript is not None
        try:
            with self.transcript.open("rb") as f:
                size = os.fstat(f.fileno()).st_size
                if size < self._offset:
                    self._offset, self._partial = 0, b""
                    self._clear()
                f.seek(self._offset)
                data = f.read()
        except OSError:
            return
        self._offset += len(data)
        data = self._partial + data
        lines = data.split(b"\n")
        self._partial = lines.pop()
        for line in lines:
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                try:
                    self.kind.handle(obj)
                except Exception:  # jedan čudan red ne smije srušiti razgovor
                    self.module.log.exception("chat: ne mogu obraditi red zapisa")

    # --- radnje -------------------------------------------------------------

    async def _type(self, text: str) -> None:
        await self.tmux.paste(self.session_name, text)
        await asyncio.sleep(0.3)
        await self.tmux.keys(self.session_name, "Enter")

    async def start(self) -> None:
        if await self.tmux.exists(self.session_name):
            return
        command = projects.agent_command(self.agent)
        await self.tmux.start(self.session_name, self.folder, command)
        self.module.log.info("chat: pokrenut %s u %s (tmux %s)", self.agent, self.folder, self.session_name)
        self._starting_since = time.monotonic()
        self.state = "starting"
        self._emit()

    async def send(self, text: str) -> None:
        await self.refresh()
        if self.prompt is not None:
            raise NotReady("agent čeka odgovor na pitanje iznad polja za poruku")
        if self.state in ("stopped", "starting"):
            if self.state == "stopped":
                await self.start()
            self._pending.append(text)
            self.watch()
            return
        await self._type(text)

    async def choose(self, index: int) -> None:
        await self.refresh()
        if self.prompt is None:
            raise NotReady("agent više ne čeka odgovor")
        options = self.prompt["options"]
        if not 0 <= index < len(options):
            raise BadArgs("nepostojeća opcija")
        delta = index - int(self.prompt.get("selected", 0))
        keys = ["Down"] * delta if delta > 0 else ["Up"] * (-delta)
        for k in keys:
            await self.tmux.keys(self.session_name, k)
        await self.tmux.keys(self.session_name, "Enter")
        await asyncio.sleep(0.2)
        await self.refresh()

    async def key(self, name: str) -> None:
        keys = {"interrupt": "Escape", "mode": "BTab", "escape": "Escape"}
        if name not in keys:
            raise BadArgs(f"nepoznat taster '{name}'")
        if not await self.tmux.exists(self.session_name):
            raise NotReady("agent ne radi")
        await self.tmux.keys(self.session_name, keys[name])
        await asyncio.sleep(0.2)
        await self.refresh()

    async def stop(self) -> None:
        self._pending.clear()
        await self.tmux.kill(self.session_name)
        await self.refresh()

    async def commands(self) -> list[dict]:
        if self._commands and time.monotonic() - self._commands[0] < COMMANDS_TTL_S:
            return self._commands[1]
        cmds = await self.kind.commands()
        if cmds:
            self._commands = (time.monotonic(), cmds)
        return cmds


class ChatModule(Module):
    name = "chat"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.chats: dict[str, Chat] = {}
        self.tmux = Tmux()

    async def start(self) -> None:
        self.ctx.device_gone_listeners.append(self._on_device_gone)

    async def stop(self) -> None:
        for chat in self.chats.values():
            chat.watchers.clear()
            chat._pending.clear()
            if chat._poll_task is not None:
                chat._poll_task.cancel()
                try:
                    await chat._poll_task
                except (asyncio.CancelledError, Exception):
                    pass
                chat._poll_task = None

    def _on_device_gone(self, device: str) -> None:
        for chat in self.chats.values():
            if device in chat.watchers:
                chat.watchers.discard(device)
                chat.unwatch_if_unused()

    def _chat(self, agent: str, path: str) -> Chat:
        if agent not in CHAT_AGENTS:
            raise BadArgs(f"chat ne podržava agenta '{agent}'")
        folder = projects.check_folder(path)
        cid = chat_id(agent, folder)
        chat = self.chats.get(cid)
        if chat is None:
            chat = Chat(self, agent, folder)
            self.chats[cid] = chat
        return chat

    def _watch(self, chat: Chat) -> None:
        chat.watchers.add(current_device.get())
        chat.watch()

    # --- akcije ---------------------------------------------------------------

    @action("agents")
    async def agents(self) -> dict:
        return {"agents": sorted(CHAT_AGENTS)}

    @action("open")
    async def open(self, agent: str, path: str) -> dict:
        chat = self._chat(agent, path)
        await chat.refresh()
        self._watch(chat)
        projects.remember_recent(chat.folder)
        return chat.snapshot()

    @action("leave", quiet=True)
    async def leave(self, agent: str, path: str) -> None:
        chat = self._chat(agent, path)
        chat.watchers.discard(current_device.get())
        chat.unwatch_if_unused()

    @action("send")
    async def send(self, agent: str, path: str, text: str) -> dict:
        text = text.strip()
        if not text:
            raise BadArgs("poruka je prazna")
        if len(text) > MAX_MESSAGE:
            raise BadArgs(f"poruka je preduga (najviše {MAX_MESSAGE} znakova)")
        chat = self._chat(agent, path)
        self._watch(chat)
        await chat.send(text)
        return {"chat": chat.id}

    @action("choose")
    async def choose(self, agent: str, path: str, index: int) -> None:
        await self._chat(agent, path).choose(int(index))

    @action("key")
    async def key(self, agent: str, path: str, key: str) -> None:
        await self._chat(agent, path).key(key)

    @action("interrupt")
    async def interrupt(self, agent: str, path: str) -> None:
        await self._chat(agent, path).key("interrupt")

    @action("stop")
    async def stop_agent(self, agent: str, path: str) -> None:
        await self._chat(agent, path).stop()

    @action("new")
    async def new(self, agent: str, path: str) -> dict:
        chat = self._chat(agent, path)
        self._watch(chat)
        await chat.refresh()
        if chat.state not in ("stopped",):
            await chat.send(chat.kind.new_command)
        return chat.snapshot()

    @action("commands")
    async def commands(self, agent: str, path: str) -> dict:
        return {"commands": await self._chat(agent, path).commands()}
