"""Modul projects: izbor foldera projekta, otvaranje u VS Code-u i AI agenti u njemu.

recent       -> nedavni folderi (iz VS Code-a i oni otvoreni sa telefona)
list         -> podfolderi jednog foldera (samo unutar home foldera)
open_editor  -> otvori folder u VS Code-u ili Cursor-u na računaru (open_vscode: stari naziv)
agents       -> koji AI agenti (Claude Code, Codex, Copilot, Cursor) i editori postoje na računaru

Sam agent se pokreće kao terminal (terminal.open sa agent i cwd), u tmux sesiji.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import sqlite3
import time
import urllib.parse
from pathlib import Path

from ..errors import ActionFailed, BadArgs, NotReady
from ..module import Module, action
from ..proc import run

MAX_DIRS = 500
MAX_RECENT = 20
HOME = Path.home()
VSCODE_STATE = HOME / ".config/Code/User/globalStorage/state.vscdb"
VSCODE_WORKSPACES = HOME / ".config/Code/User/workspaceStorage"

AGENTS = {
    "claude": "Claude Code",
    "codex": "Codex",
    "copilot": "GitHub Copilot",
    "cursor": "Cursor Agent",
}
EDITORS = {
    "code": "VS Code",
    "cursor": "Cursor",
}


def _data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or str(HOME / ".local/share")
    return Path(base) / "bt-remote"


def _newest(pattern: str) -> str | None:
    found = [p for p in glob.glob(str(HOME / pattern)) if os.access(p, os.X_OK)]
    return max(found, key=os.path.getmtime) if found else None


def find_agent(agent: str) -> str | None:
    """Putanja do CLI-ja agenta: iz PATH-a, inače iz VS Code ekstenzije koja ga nosi."""
    if agent == "claude":
        return (
            shutil.which("claude")
            or next((p for p in (HOME / ".local/bin/claude", HOME / ".claude/local/claude") if os.access(p, os.X_OK)), None)
            or _newest(".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude")
        )
    if agent == "codex":
        return shutil.which("codex") or _newest(".vscode/extensions/openai.chatgpt-*/bin/linux-x86_64/codex")
    if agent == "copilot":
        return shutil.which("copilot")
    if agent == "cursor":
        return shutil.which("cursor-agent") or (str(HOME / ".local/bin/cursor-agent") if os.access(HOME / ".local/bin/cursor-agent", os.X_OK) else None)
    return None


# Kad agent izađe sa greškom, poruka ostaje na ekranu dok se ne pritisne Enter
# (inače telefon vidi samo „terminal je zatvoren“).
_KEEP_ERROR = (
    '"$@"; s=$?; [ "$s" -eq 0 ] || { printf "\\n[%s je izašao sa greškom %s. Pritisni Enter.]\\n" "$0" "$s"; read _; }; exit "$s"'
)


def agent_command(agent: str) -> list[str]:
    if agent not in AGENTS:
        raise BadArgs(f"nepoznat agent '{agent}' (dozvoljeno: {', '.join(AGENTS)})")
    path = find_agent(agent)
    if path is None:
        raise NotReady(f"{AGENTS[agent]} nije instaliran na računaru")
    command = [str(path)]
    if agent == "codex" and "/.vscode/extensions/" in str(path):
        # Codex iz VS Code ekstenzije ne može sam pokrenuti pozadinski server
        # („this CLI has no complete local package“), pa radi bez njega.
        command.append("--no-daemon")
    return ["sh", "-c", _KEEP_ERROR, AGENTS[agent], *command]


def check_folder(path: str | None) -> Path:
    """Postojeći folder unutar home foldera (telefon ne bira bilo šta na disku)."""
    if not path:
        raise BadArgs("folder nije izabran")
    folder = Path(os.path.expanduser(path)).resolve()
    if folder != HOME and HOME not in folder.parents:
        raise BadArgs("folder mora biti unutar home foldera")
    if not folder.is_dir():
        raise NotReady(f"folder {folder} ne postoji")
    return folder


def _recent_file() -> Path:
    return _data_dir() / "recent-projects.json"


def remember_recent(folder: Path) -> None:
    path = _recent_file()
    try:
        items = json.loads(path.read_text()) if path.is_file() else []
    except (OSError, ValueError):
        items = []
    items = [str(folder)] + [p for p in items if isinstance(p, str) and p != str(folder)]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(items[:MAX_RECENT]))
    except OSError:
        pass


def _file_uri_path(uri: object) -> str | None:
    if isinstance(uri, str) and uri.startswith("file://"):
        return urllib.parse.unquote(urllib.parse.urlparse(uri).path)
    return None


def vscode_workspaces(root: Path = VSCODE_WORKSPACES) -> list[str]:
    """Folderi otvarani u VS Code-u (workspaceStorage/*/workspace.json), najskoriji prvi."""
    try:
        dirs = sorted((d for d in root.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    except OSError:
        return []
    out = []
    for d in dirs[:200]:
        try:
            path = _file_uri_path(json.loads((d / "workspace.json").read_text()).get("folder"))
        except (OSError, ValueError, AttributeError):
            continue
        if path:
            out.append(path)
    return out


def vscode_recent(db: Path = VSCODE_STATE, workspaces: Path = VSCODE_WORKSPACES) -> list[str]:
    """Nedavni folderi iz VS Code-a: File → Open Recent, pa svi otvarani folderi."""
    return _vscode_history(db) + vscode_workspaces(workspaces)


def _vscode_history(db: Path) -> list[str]:
    if not db.is_file():
        return []
    try:
        con = sqlite3.connect(f"file:{db}?immutable=1", uri=True)
        try:
            row = con.execute("SELECT value FROM ItemTable WHERE key = 'history.recentlyOpenedPathsList'").fetchone()
        finally:
            con.close()
        entries = json.loads(row[0]).get("entries", []) if row else []
    except (sqlite3.Error, ValueError, TypeError, AttributeError):
        return []
    out = []
    for e in entries:
        path = _file_uri_path(e.get("folderUri") if isinstance(e, dict) else None)
        if path:
            out.append(path)
    return out


def _is_git(path: Path) -> bool:
    return (path / ".git").exists()


class ProjectsModule(Module):
    name = "projects"

    @action("recent")
    async def recent(self) -> dict:
        try:
            ours = json.loads(_recent_file().read_text()) if _recent_file().is_file() else []
        except (OSError, ValueError):
            ours = []
        seen, folders = set(), []
        for p in [*ours, *vscode_recent()]:
            if not isinstance(p, str) or p in seen:
                continue
            seen.add(p)
            path = Path(p)
            hidden = any(part.startswith(".") for part in path.relative_to(HOME).parts) if HOME in path.parents else False
            if not hidden and path.is_dir() and (path == HOME or HOME in path.parents):
                folders.append({"path": p, "name": path.name or p, "git": _is_git(path)})
            if len(folders) >= MAX_RECENT:
                break
        return {"home": str(HOME), "folders": folders}

    @action("list")
    async def list(self, path: str | None = None) -> dict:
        folder = check_folder(path or str(HOME))
        try:
            entries = sorted(
                (e for e in os.scandir(folder) if e.is_dir(follow_symlinks=True) and not e.name.startswith(".")),
                key=lambda e: e.name.lower(),
            )
        except PermissionError:
            raise NotReady(f"nema pristupa folderu {folder}") from None
        dirs = [{"name": e.name, "git": _is_git(Path(e.path))} for e in entries[:MAX_DIRS]]
        return {
            "path": str(folder),
            "parent": str(folder.parent) if folder != HOME else None,
            "home": str(HOME),
            "git": _is_git(folder),
            "dirs": dirs,
        }

    @action("agents")
    async def agents(self, path: str | None = None) -> dict:
        """Agenti na računaru; sa `path` i da li neki već radi u tom folderu."""
        from .chat import CHAT_AGENTS
        from .terminal import tmux_session

        folder = check_folder(path) if path else None
        out = []
        for k, v in AGENTS.items():
            item = {"id": k, "name": v, "available": find_agent(k) is not None, "running": False, "chat": k in CHAT_AGENTS}
            if folder is not None and shutil.which("tmux"):
                try:
                    await run(["tmux", "has-session", "-t", tmux_session(k, folder)], timeout=5.0)
                    item["running"] = True
                except ActionFailed:
                    pass
            out.append(item)
        editors = [{"id": k, "name": v, "available": shutil.which(k) is not None} for k, v in EDITORS.items()]
        return {"agents": out, "editors": editors}

    @action("open_vscode")
    async def open_vscode(self, path: str) -> dict:
        return await self.open_editor(path, "code")

    @action("open_editor")
    async def open_editor(self, path: str, editor: str = "code") -> dict:
        if editor not in EDITORS:
            raise BadArgs(f"nepoznat editor '{editor}' (dozvoljeno: {', '.join(EDITORS)})")
        folder = check_folder(path)
        program = shutil.which(editor)
        if program is None:
            raise NotReady(f"{EDITORS[editor]} nije instaliran (komanda '{editor}')")
        # Kao zaseban systemd posao: restart ovog servisa ne gasi editor.
        await run(
            ["systemd-run", "--user", "--collect", "--quiet", f"--unit=rclin-{editor}-{int(time.time() * 1000)}", program, str(folder)],
            timeout=20.0,
        )
        remember_recent(folder)
        return {"path": str(folder), "editor": editor}

    @action("close_agent")
    async def close_agent(self, agent: str, path: str) -> dict:
        """Ugasi agenta u folderu (i kad telefon nema otvoren njegov terminal)."""
        from .terminal import tmux_session

        if agent not in AGENTS:
            raise BadArgs("nepoznat agent")
        session = tmux_session(agent, check_folder(path))
        try:
            await run(["tmux", "kill-session", "-t", session], timeout=5.0)
        except ActionFailed:
            return {"closed": False}
        return {"closed": True}
