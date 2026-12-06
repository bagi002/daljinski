"""Modul chat: razgovor sa AI agentom u folderu projekta, bez terminala (kao chat u VS Code-u).

Agent radi „bez ekrana“ i šalje strukturirane događaje (Claude Code: stream-json). Modul ih
prevodi u zajednički oblik stavki razgovora i šalje telefonu:

  {"id", "kind": "user"|"text"|"tool"|"error"|"info", ...}
    user/text/error/info: "text"
    tool: "name", "summary", "status" (running|done|error|denied), "output"

open       -> {chat, seq, state, approvals, items}: zakači se na razgovor (agent + folder)
send       -> pošalji poruku (pokrene agenta ako ne radi; nastavlja raniji razgovor)
answer     -> odgovor na zahtjev za odobrenje (allow, always)
interrupt  -> prekini trenutni odgovor
stop       -> ugasi agenta (razgovor ostaje, nastavlja se sljedećom porukom)
new        -> novi razgovor
leave      -> telefon napustio ekran (bez događaja)

Događaj chat.event: {chat, seq, state, approvals, item?}. Ako telefonu `seq` preskoči, ponovo
pozove open. Razgovor se pamti (~/.local/share/bt-remote/chats.json) i nastavlja i poslije
restarta servisa; stare poruke se čitaju iz zapisa samog agenta.
"""

from __future__ import annotations

import asyncio
import glob
import hashlib
import json
import os
import signal
import uuid
from collections import deque
from pathlib import Path
from typing import Any

from ..context import current_device
from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from . import projects

MAX_ITEMS = 400
SNAPSHOT_ITEMS = 200
MAX_TEXT = 20_000
MAX_OUTPUT = 4_000
MAX_DETAIL = 3_000
MAX_MESSAGE = 50_000
# Agent bez ijednog telefona koji ga gleda gasi se poslije ovoliko mirovanja (razgovor ostaje).
IDLE_STOP_S = 30 * 60
STREAM_LIMIT = 32 * 1024 * 1024

CHAT_AGENTS = {"claude"}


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
                if c.get("type") == "text":
                    parts.append(str(c.get("text", "")))
                elif c.get("type") == "image":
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
    """Više detalja za odobrenje: cijela komanda, sadržaj ili izmjena fajla."""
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


class ClaudeAdapter:
    """Claude Code u stream-json režimu; odobrenja idu preko stdio kontrolnih poruka."""

    def __init__(self, chat: Chat):
        self.chat = chat
        self._blocks: dict[str, int] = {}

    def command(self, binary: str, resume: str | None) -> list[str]:
        cmd = [
            binary, "-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
            "--permission-prompt-tool", "stdio",
        ]
        if resume:
            cmd += ["--resume", resume]
        return cmd

    def hello(self) -> list[dict]:
        return [{"type": "control_request", "request_id": f"rclin-{uuid.uuid4().hex[:8]}", "request": {"subtype": "initialize"}}]

    def user_message(self, text: str) -> dict:
        return {"type": "user", "message": {"role": "user", "content": text}}

    def interrupt(self) -> dict:
        return {"type": "control_request", "request_id": f"rclin-{uuid.uuid4().hex[:8]}", "request": {"subtype": "interrupt"}}

    def answer(self, approval: dict, allow: bool, always: bool) -> dict:
        if allow:
            response: dict[str, Any] = {"behavior": "allow", "updatedInput": approval["input"]}
            if always and approval.get("suggestions"):
                response["updatedPermissions"] = approval["suggestions"]
        else:
            response = {"behavior": "deny", "message": "Korisnik je odbio ovu radnju."}
        return {"type": "control_response", "response": {"subtype": "success", "request_id": approval["id"], "response": response}}

    def handle(self, o: dict, live: bool = True) -> None:
        """Jedan red izlaza agenta (ili zapisa ranijeg razgovora, live=False)."""
        chat = self.chat
        t = o.get("type")
        if t == "system":
            sub = o.get("subtype")
            if sub == "init" and live and isinstance(o.get("session_id"), str):
                chat.set_session(o["session_id"])
            elif sub == "permission_denied" and o.get("tool_use_id"):
                chat.update(str(o["tool_use_id"]), status="denied")
        elif t == "assistant":
            msg = o.get("message") or {}
            mid = str(msg.get("id") or uuid.uuid4().hex)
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
                        "status": "running" if live else "done", "output": "",
                    })
        elif t == "user":
            if o.get("isMeta"):
                return
            content = (o.get("message") or {}).get("content")
            if isinstance(content, str):
                # Zapis ranijeg razgovora: poruke korisnika (bez sistemskih umetaka u <...>).
                if not live and content.strip() and not content.lstrip().startswith("<"):
                    chat.add({"id": str(o.get("uuid") or uuid.uuid4().hex), "kind": "user", "text": _short(content, MAX_TEXT)})
                return
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_result":
                    tid = str(block.get("tool_use_id"))
                    current = chat.get(tid)
                    status = "error" if block.get("is_error") else "done"
                    if current is not None and current.get("status") == "denied":
                        status = "denied"
                    chat.update(tid, status=status, output=_short(_tool_output(block.get("content")), MAX_OUTPUT))
                elif block.get("type") == "text" and not live:
                    text = str(block.get("text", ""))
                    if text.strip() and not text.lstrip().startswith("<"):
                        chat.add({"id": str(o.get("uuid") or uuid.uuid4().hex), "kind": "user", "text": _short(text, MAX_TEXT)})
        elif t == "result" and live:
            if o.get("is_error") or o.get("subtype") not in (None, "success"):
                text = o.get("result") or o.get("subtype") or "greška"
                chat.add({"id": uuid.uuid4().hex, "kind": "error", "text": _short(str(text), MAX_TEXT)})
            chat.finish_turn()
        elif t == "control_request" and live:
            req = o.get("request") or {}
            rid = str(o.get("request_id"))
            if req.get("subtype") == "can_use_tool":
                name = str(req.get("tool_name", "?"))
                inp = req.get("input") or {}
                chat.ask({
                    "id": rid,
                    "tool": name,
                    "tool_use_id": req.get("tool_use_id"),
                    "summary": _short(tool_summary(name, inp, chat.folder), 500),
                    "detail": tool_detail(name, inp),
                    "always": bool(req.get("permission_suggestions")),
                    "input": inp,
                    "suggestions": req.get("permission_suggestions") or [],
                })
            else:
                chat.write({"type": "control_response", "response": {"subtype": "error", "request_id": rid, "error": "nije podržano"}})

    def transcript(self, session: str) -> Path | None:
        found = glob.glob(str(projects.HOME / ".claude/projects" / "*" / f"{glob.escape(session)}.jsonl"))
        return Path(found[0]) if found else None


ADAPTERS = {"claude": ClaudeAdapter}


class Chat:
    """Jedan razgovor: agent u folderu, njegov proces i stavke razgovora."""

    def __init__(self, module: ChatModule, agent: str, folder: Path, session: str | None):
        self.module = module
        self.agent = agent
        self.folder = folder
        self.id = chat_id(agent, folder)
        self.session = session
        self.adapter = ADAPTERS[agent](self)
        self.items: list[dict] = []
        self._index: dict[str, dict] = {}
        self.approvals: dict[str, dict] = {}
        self.state = "idle"  # idle | working
        self.seq = 0
        self.watchers: set[str] = set()
        self.proc: asyncio.subprocess.Process | None = None
        self._tasks: list[asyncio.Task] = []
        self._stderr: deque[str] = deque(maxlen=40)
        self._idle_timer: asyncio.TimerHandle | None = None
        self.loaded = False
        self._init_seen = False

    # --- stavke -------------------------------------------------------------

    def get(self, item_id: str) -> dict | None:
        return self._index.get(item_id)

    def add(self, item: dict) -> None:
        if item["id"] in self._index:
            self._index[item["id"]].update(item)
            self._emit(self._index[item["id"]])
            return
        self.items.append(item)
        self._index[item["id"]] = item
        if len(self.items) > MAX_ITEMS:
            old = self.items.pop(0)
            self._index.pop(old["id"], None)
        self._emit(item)

    def update(self, item_id: str, **fields: Any) -> None:
        item = self._index.get(item_id)
        if item is not None:
            item.update(fields)
            self._emit(item)

    def ask(self, approval: dict) -> None:
        self.approvals[approval["id"]] = approval
        self._emit()

    def finish_turn(self) -> None:
        self.state = "idle"
        for item in self.items:
            if item.get("kind") == "tool" and item.get("status") == "running":
                item["status"] = "done"
        self.approvals.clear()
        self._emit()
        self._schedule_idle_stop()

    def set_session(self, session: str) -> None:
        self._init_seen = True
        if session != self.session:
            self.session = session
            self.module.save_session(self)

    # --- telefon ------------------------------------------------------------

    def public_approvals(self) -> list[dict]:
        return [{k: a[k] for k in ("id", "tool", "summary", "detail", "always")} for a in self.approvals.values()]

    def header(self) -> dict:
        return {"chat": self.id, "seq": self.seq, "state": self.state, "approvals": self.public_approvals()}

    def snapshot(self) -> dict:
        return {**self.header(), "agent": self.agent, "path": str(self.folder), "session": self.session,
                "items": self.items[-SNAPSHOT_ITEMS:]}

    def _emit(self, item: dict | None = None) -> None:
        self.seq += 1
        if not self.watchers:
            return
        data = self.header()
        if item is not None:
            data["item"] = item
        for device in list(self.watchers):
            self.module.ctx.emit_to(device, "chat.event", data)

    # --- proces -------------------------------------------------------------

    def write(self, obj: dict) -> None:
        if self.proc is None or self.proc.stdin is None or self.proc.returncode is not None:
            raise NotReady("agent ne radi")
        self.proc.stdin.write((json.dumps(obj, ensure_ascii=False) + "\n").encode())

    @property
    def running(self) -> bool:
        return self.proc is not None and self.proc.returncode is None

    async def ensure_running(self) -> None:
        if self.running:
            return
        binary = projects.find_agent(self.agent)
        if binary is None:
            raise NotReady(f"{projects.AGENTS[self.agent]} nije instaliran na računaru")
        env = dict(os.environ)
        env.pop("INVOCATION_ID", None)
        env.pop("JOURNAL_STREAM", None)
        env["TERM"] = "dumb"
        self._stderr.clear()
        self._init_seen = False
        try:
            self.proc = await asyncio.create_subprocess_exec(
                *self.adapter.command(binary, self.session),
                cwd=str(self.folder), env=env, limit=STREAM_LIMIT, start_new_session=True,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
        except OSError as e:
            raise ActionFailed(f"agent se ne može pokrenuti: {e}") from None
        self.module.log.info("chat: pokrenut %s u %s%s", self.agent, self.folder, " (nastavak)" if self.session else "")
        proc = self.proc
        self._tasks = [
            asyncio.get_running_loop().create_task(self._read(proc)),
            asyncio.get_running_loop().create_task(self._read_err(proc)),
        ]
        for msg in self.adapter.hello():
            self.write(msg)

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stdout is not None
        while True:
            try:
                line = await proc.stdout.readline()
            except (ValueError, asyncio.LimitOverrunError):
                continue
            if not line:
                break
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                try:
                    self.adapter.handle(obj)
                except Exception:  # jedan čudan red ne smije srušiti razgovor
                    self.module.log.exception("chat: ne mogu obraditi red agenta")
        code = await proc.wait()
        if proc is not self.proc:
            return
        if self.state == "working" or code not in (0, -signal.SIGTERM, -signal.SIGKILL):
            tail = "\n".join(self._stderr).strip()
            text = f"Agent se zatvorio (izlaz {code})." + (f"\n{_short(tail, MAX_OUTPUT)}" if tail else "")
            self.add({"id": uuid.uuid4().hex, "kind": "error", "text": text})
            if self.session and not self._init_seen:
                # Raniji razgovor se ne može nastaviti (obrisan, drugi nalog...): počni novi.
                self.session = None
                self.module.save_session(self)
                self.add({"id": uuid.uuid4().hex, "kind": "info",
                          "text": "Raniji razgovor se ne može nastaviti; sljedeća poruka počinje novi."})
        self.module.log.info("chat: %s u %s se zatvorio (izlaz %s)", self.agent, self.folder, code)
        self.state = "idle"
        self.approvals.clear()
        self._emit()

    async def _read_err(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr is not None
        async for line in proc.stderr:
            self._stderr.append(line.decode(errors="replace").rstrip())

    async def send(self, text: str) -> None:
        self._cancel_idle_stop()
        await self.ensure_running()
        self.add({"id": uuid.uuid4().hex, "kind": "user", "text": text})
        self.state = "working"
        self.write(self.adapter.user_message(text))
        self._emit()

    def answer(self, request_id: str, allow: bool, always: bool) -> None:
        approval = self.approvals.pop(request_id, None)
        if approval is None:
            raise NotReady("ovaj zahtjev više ne čeka odgovor")
        self.write(self.adapter.answer(approval, allow, always))
        if not allow and approval.get("tool_use_id"):
            self.update(str(approval["tool_use_id"]), status="denied")
        self._emit()

    def interrupt(self) -> None:
        if self.running and self.state == "working":
            self.write(self.adapter.interrupt())

    async def stop(self) -> None:
        self._cancel_idle_stop()
        proc, self.proc = self.proc, None
        for task in self._tasks:
            task.cancel()
        self._tasks = []
        if proc is not None and proc.returncode is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except asyncio.TimeoutError:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                await proc.wait()
        self.state = "idle"
        self.approvals.clear()
        self._emit()

    def _schedule_idle_stop(self) -> None:
        self._cancel_idle_stop()
        if not self.watchers and self.running:
            self._idle_timer = asyncio.get_running_loop().call_later(
                IDLE_STOP_S, lambda: asyncio.get_running_loop().create_task(self._idle_stop()),
            )

    async def _idle_stop(self) -> None:
        self._idle_timer = None
        if not self.watchers and self.state == "idle":
            await self.stop()

    def _cancel_idle_stop(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def load_history(self) -> None:
        """Poruke ranijeg razgovora iz zapisa agenta (poslije restarta servisa)."""
        self.loaded = True
        if not self.session or self.items:
            return
        path = self.adapter.transcript(self.session)
        if path is None:
            return
        watchers, self.watchers = self.watchers, set()
        try:
            with path.open(errors="replace") as f:
                for line in f:
                    try:
                        obj = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(obj, dict):
                        try:
                            self.adapter.handle(obj, live=False)
                        except Exception:
                            continue
        except OSError:
            pass
        finally:
            self.watchers = watchers


class ChatModule(Module):
    name = "chat"

    def __init__(self, ctx):
        super().__init__(ctx)
        self.chats: dict[str, Chat] = {}

    async def start(self) -> None:
        self.ctx.device_gone_listeners.append(self._on_device_gone)

    async def stop(self) -> None:
        for chat in list(self.chats.values()):
            await chat.stop()

    def _on_device_gone(self, device: str) -> None:
        for chat in self.chats.values():
            if device in chat.watchers:
                chat.watchers.discard(device)
                if chat.state == "idle":
                    chat._schedule_idle_stop()

    # --- zapamćeni razgovori -------------------------------------------------

    def _store(self) -> Path:
        return projects._data_dir() / "chats.json"

    def _load_sessions(self) -> dict:
        try:
            data = json.loads(self._store().read_text())
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_session(self, chat: Chat) -> None:
        data = self._load_sessions()
        if chat.session:
            data[chat.id] = {"agent": chat.agent, "path": str(chat.folder), "session": chat.session}
        else:
            data.pop(chat.id, None)
        try:
            self._store().parent.mkdir(parents=True, exist_ok=True)
            self._store().write_text(json.dumps(data, indent=1))
        except OSError as e:
            self.log.warning("chat: ne mogu sačuvati razgovor: %s", e)

    def _chat(self, agent: str, path: str) -> Chat:
        if agent not in CHAT_AGENTS:
            raise BadArgs(f"chat ne podržava agenta '{agent}'")
        folder = projects.check_folder(path)
        cid = chat_id(agent, folder)
        chat = self.chats.get(cid)
        if chat is None:
            saved = self._load_sessions().get(cid) or {}
            session = saved.get("session") if isinstance(saved.get("session"), str) else None
            chat = Chat(self, agent, folder, session)
            self.chats[cid] = chat
        return chat

    # --- akcije ---------------------------------------------------------------

    @action("agents")
    async def agents(self) -> dict:
        return {"agents": sorted(CHAT_AGENTS)}

    @action("open")
    async def open(self, agent: str, path: str) -> dict:
        chat = self._chat(agent, path)
        if not chat.loaded:
            await asyncio.to_thread(chat.load_history)
        chat.watchers.add(current_device.get())
        chat._cancel_idle_stop()
        projects.remember_recent(chat.folder)
        return chat.snapshot()

    @action("leave", quiet=True)
    async def leave(self, agent: str, path: str) -> None:
        chat = self._chat(agent, path)
        chat.watchers.discard(current_device.get())
        if chat.state == "idle":
            chat._schedule_idle_stop()

    @action("send")
    async def send(self, agent: str, path: str, text: str) -> dict:
        text = text.strip()
        if not text:
            raise BadArgs("poruka je prazna")
        if len(text) > MAX_MESSAGE:
            raise BadArgs(f"poruka je preduga (najviše {MAX_MESSAGE} znakova)")
        chat = self._chat(agent, path)
        chat.watchers.add(current_device.get())
        if chat.state == "working":
            raise NotReady("agent još radi; sačekaj ili ga prekini")
        await chat.send(text)
        return {"chat": chat.id}

    @action("answer")
    async def answer(self, agent: str, path: str, request_id: str, allow: bool, always: bool = False) -> None:
        self._chat(agent, path).answer(request_id, allow, always)

    @action("interrupt")
    async def interrupt(self, agent: str, path: str) -> None:
        self._chat(agent, path).interrupt()

    @action("stop")
    async def stop_agent(self, agent: str, path: str) -> None:
        await self._chat(agent, path).stop()

    @action("new")
    async def new(self, agent: str, path: str) -> dict:
        chat = self._chat(agent, path)
        await chat.stop()
        chat.session = None
        chat.items.clear()
        chat._index.clear()
        self.save_session(chat)
        chat._emit()
        return chat.snapshot()
