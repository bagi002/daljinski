package com.btremote.features.projects

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Folder
import androidx.compose.material.icons.filled.FolderOpen
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.SmartToy
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.features.FeatureSection
import com.btremote.features.RemoteFeature
import com.btremote.features.terminal.TerminalView
import com.btremote.i18n.t
import com.btremote.protocol.RemoteException
import com.btremote.protocol.bool
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.rememberActionRunner
import kotlinx.coroutines.CancellationException
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import java.security.MessageDigest

data class Folder(val path: String, val name: String, val git: Boolean)
data class Agent(val id: String, val name: String, val available: Boolean, val running: Boolean, val chat: Boolean = false)
data class Editor(val id: String, val name: String)

/** Stariji servis ne javlja editore: samo VS Code. */
private val DEFAULT_EDITORS = listOf(Editor("code", "VS Code"))

/** Terminal agenta u folderu; isti folder i agent = isti sid (i ista tmux sesija na računaru). */
fun agentSid(agent: String, path: String): String {
    val hash = MessageDigest.getInstance("SHA-1").digest(path.toByteArray()).joinToString("") { "%02x".format(it) }
    return "agent-$agent-${hash.take(10)}"
}

private fun JsonObject.list(key: String): List<JsonObject> = (this[key] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()

private fun errorText(e: Exception) = (e as? RemoteException)?.message ?: e.message ?: e.javaClass.simpleName

/**
 * Projekti: izbor foldera na računaru, otvaranje u VS Code-u i AI agenti (Claude Code, Codex,
 * Copilot) u tom folderu, svaki u svom terminalu koji radi i kad telefon ne gleda.
 */
object ProjectsFeature : RemoteFeature {
    override val id = "projects"
    override val title get() = t("Projekti", "Projects")
    override val icon: ImageVector = Icons.Filled.Code
    override val accent = Color(0xFF5C6BC0)
    override val requiredModule = "projects"
    override val section = FeatureSection.DEVELOPER

    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        // null = nedavni projekti; inače pregled foldera ili otvoren projekat
        var browse by rememberSaveable { mutableStateOf<String?>(null) }
        var browsing by rememberSaveable { mutableStateOf(false) }
        var project by rememberSaveable { mutableStateOf<String?>(null) }
        var agent by rememberSaveable { mutableStateOf<String?>(null) }
        var agentName by rememberSaveable { mutableStateOf("") }
        // Agent sa chatom: chat je glavni ekran, terminal rezerva (nazad iz terminala vraća u chat).
        var agentChat by rememberSaveable { mutableStateOf(false) }
        var terminal by rememberSaveable { mutableStateOf(false) }

        val p = project
        val a = agent
        fun leaveTerminal() {
            terminal = false
            if (!agentChat) agent = null
        }
        when {
            p != null && a != null && agentChat && !terminal -> {
                BackHandler { agent = null }
                AgentChatView(remote, a, agentName, p, onBack = { agent = null }, onTerminal = { terminal = true })
            }
            p != null && a != null -> {
                BackHandler { leaveTerminal() }
                TerminalView(
                    remote,
                    onBack = { leaveTerminal() },
                    sid = agentSid(a, p),
                    title = "$agentName · ${p.substringAfterLast('/')}",
                    openArgs = listOf("cwd" to p, "agent" to a),
                    closeQuestion = t("Ugasiti $agentName?", "Stop $agentName?"),
                    closeText = t(
                        "Agent u ovom folderu se gasi, a razgovor sa njim završava.",
                        "The agent in this folder stops and the conversation with it ends.",
                    ),
                    onClosed = { leaveTerminal() },
                )
            }
            p != null -> {
                BackHandler { project = null }
                ProjectScreen(remote, p, onBack = { project = null }, onAgent = { id, name, chat, term ->
                    agentName = name
                    agentChat = chat
                    terminal = term || !chat
                    agent = id
                })
            }
            browsing -> {
                BackHandler { browsing = false }
                BrowseScreen(
                    remote,
                    start = browse,
                    onPath = { browse = it },
                    onPick = { project = it; browsing = false },
                    onBack = { browsing = false },
                )
            }
            else -> RecentScreen(remote, onBack, onBrowse = { browsing = true }, onPick = { project = it })
        }
    }
}

@Composable
private fun RecentScreen(remote: Remote, onBack: () -> Unit, onBrowse: () -> Unit, onPick: (String) -> Unit) {
    var folders by remember { mutableStateOf<List<Folder>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(remote) {
        try {
            folders = remote.call("projects.recent").list("folders").map {
                Folder(it.string("path").orEmpty(), it.string("name").orEmpty(), it.bool("git") == true)
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = errorText(e)
            folders = emptyList()
        }
    }
    FeatureScaffold(title = t("Projekti", "Projects"), onBack = onBack) { padding ->
        LazyColumn(Modifier.fillMaxSize().padding(padding), contentPadding = PaddingValues(bottom = 16.dp)) {
            item {
                Button(onClick = onBrowse, modifier = Modifier.fillMaxWidth().padding(16.dp)) {
                    Icon(Icons.Filled.FolderOpen, contentDescription = null)
                    Spacer(Modifier.size(8.dp))
                    Text(t("Izaberi folder", "Choose a folder"))
                }
            }
            item {
                Text(
                    t("Nedavni", "Recent"),
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
                )
            }
            val list = folders
            when {
                list == null -> item { Loading() }
                list.isEmpty() -> item {
                    Text(
                        error ?: t("Još nema nedavnih projekata.", "No recent projects yet."),
                        color = if (error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.padding(16.dp),
                    )
                }
                else -> items(list, key = { it.path }) { f -> FolderRow(f.name, f.path, f.git) { onPick(f.path) } }
            }
        }
    }
}

@Composable
private fun BrowseScreen(remote: Remote, start: String?, onPath: (String) -> Unit, onPick: (String) -> Unit, onBack: () -> Unit) {
    var path by remember { mutableStateOf(start) }
    var parent by remember { mutableStateOf<String?>(null) }
    var home by remember { mutableStateOf<String?>(null) }
    var dirs by remember { mutableStateOf<List<Folder>?>(null) }
    var error by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(remote, path) {
        dirs = null
        error = null
        try {
            val r = remote.call("projects.list", jsonArgs("path" to path))
            val here = r.string("path").orEmpty()
            parent = r.string("parent")
            home = r.string("home")
            dirs = r.list("dirs").map {
                val name = it.string("name").orEmpty()
                Folder("$here/$name", name, it.bool("git") == true)
            }
            if (path != here) path = here
            onPath(here)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            error = errorText(e)
            dirs = emptyList()
        }
    }
    // Sistemsko „nazad“ ide folder gore, pa tek onda izlazi iz pregleda.
    BackHandler(enabled = parent != null) { path = parent }

    val shown = path?.let { p -> home?.let { h -> if (p.startsWith(h)) "~" + p.removePrefix(h) else p } ?: p } ?: "~"
    FeatureScaffold(
        title = shown,
        onBack = onBack,
        actions = {
            IconButton(onClick = { path = home }) { Icon(Icons.Filled.Home, contentDescription = t("Početni folder", "Home folder")) }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            Button(
                onClick = { path?.let(onPick) },
                enabled = path != null && dirs != null,
                modifier = Modifier.fillMaxWidth().padding(16.dp),
            ) { Text(t("Otvori ovaj folder", "Open this folder")) }
            LazyColumn(Modifier.weight(1f)) {
                parent?.let { up ->
                    item {
                        ListItem(
                            headlineContent = { Text("..") },
                            leadingContent = { Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = null) },
                            modifier = Modifier.clickable { path = up },
                        )
                    }
                }
                val list = dirs
                when {
                    list == null -> item { Loading() }
                    error != null -> item { Text(error.orEmpty(), color = MaterialTheme.colorScheme.error, modifier = Modifier.padding(16.dp)) }
                    list.isEmpty() -> item {
                        Text(t("Nema podfoldera.", "No subfolders."), color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(16.dp))
                    }
                    else -> items(list, key = { it.path }) { f -> FolderRow(f.name, null, f.git) { path = f.path } }
                }
            }
        }
    }
}

@Composable
private fun ProjectScreen(remote: Remote, path: String, onBack: () -> Unit, onAgent: (id: String, name: String, chat: Boolean, terminal: Boolean) -> Unit) {
    val runner = rememberActionRunner()
    var agents by remember { mutableStateOf<List<Agent>?>(null) }
    var editors by remember { mutableStateOf(DEFAULT_EDITORS) }
    var reload by remember { mutableStateOf(0) }
    var stop by remember { mutableStateOf<Agent?>(null) }

    LaunchedEffect(remote, path, reload) {
        try {
            val r = remote.call("projects.agents", jsonArgs("path" to path))
            agents = r.list("agents").map {
                Agent(it.string("id").orEmpty(), it.string("name").orEmpty(), it.bool("available") == true, it.bool("running") == true, it.bool("chat") == true)
            }
            if (r.containsKey("editors")) {
                editors = r.list("editors").filter { it.bool("available") == true }
                    .map { Editor(it.string("id").orEmpty(), it.string("name").orEmpty()) }
            }
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            runner.showError(errorText(e))
            agents = emptyList()
        }
    }

    stop?.let { ag ->
        AlertDialog(
            onDismissRequest = { stop = null },
            title = { Text(t("Ugasiti ${ag.name}?", "Stop ${ag.name}?")) },
            text = { Text(t("Agent u ovom folderu se gasi, a razgovor sa njim završava.", "The agent in this folder stops and the conversation with it ends.")) },
            confirmButton = {
                TextButton(onClick = {
                    stop = null
                    runner.run {
                        remote.call("projects.close_agent", jsonArgs("agent" to ag.id, "path" to path))
                        reload++
                    }
                }) { Text(t("Ugasi", "Stop")) }
            },
            dismissButton = { TextButton(onClick = { stop = null }) { Text(t("Odustani", "Cancel")) } },
        )
    }

    FeatureScaffold(title = path.substringAfterLast('/'), onBack = onBack) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Text(path, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            items(editors, key = { "editor-" + it.id }) { ed ->
                OutlinedButton(
                    onClick = {
                        runner.run {
                            if (ed.id == "code") {
                                remote.call("projects.open_vscode", jsonArgs("path" to path), timeoutMs = 30_000)
                            } else {
                                remote.call("projects.open_editor", jsonArgs("path" to path, "editor" to ed.id), timeoutMs = 30_000)
                            }
                            runner.showError(t("Otvoreno u: ${ed.name}", "Opened in ${ed.name}"))
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Icon(Icons.Filled.Code, contentDescription = null)
                    Spacer(Modifier.size(8.dp))
                    Text(t("Otvori u: ${ed.name}", "Open in ${ed.name}"))
                }
            }
            item {
                Text(
                    t("AI agenti", "AI agents"),
                    style = MaterialTheme.typography.titleSmall,
                    color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(top = 8.dp),
                )
            }
            val list = agents
            if (list == null) {
                item { Loading() }
            } else {
                items(list, key = { it.id }) { ag ->
                    AgentCard(
                        ag,
                        onOpen = { onAgent(ag.id, ag.name, ag.chat, false) },
                        onTerminal = { onAgent(ag.id, ag.name, ag.chat, true) },
                        onStop = { stop = ag },
                    )
                }
                item {
                    Text(
                        t(
                            "Agent radi na računaru i kad izađeš iz aplikacije; kad se vratiš, nastavljaš gdje si stao.",
                            "The agent keeps running on the computer when you leave the app; come back to continue where you left off.",
                        ),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun AgentCard(agent: Agent, onOpen: () -> Unit, onTerminal: () -> Unit, onStop: () -> Unit) {
    Card(
        onClick = onOpen,
        enabled = agent.available,
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(Icons.Filled.SmartToy, contentDescription = null)
            Spacer(Modifier.size(16.dp))
            Column(Modifier.weight(1f)) {
                Text(agent.name, style = MaterialTheme.typography.titleMedium)
                Text(
                    when {
                        !agent.available -> t("Nije instaliran na računaru", "Not installed on the computer")
                        agent.chat && agent.running -> t("Chat · u terminalu radi", "Chat · running in terminal")
                        agent.chat -> t("Dodirni za chat", "Tap to chat")
                        agent.running -> t("Radi · dodirni za nastavak", "Running · tap to continue")
                        else -> t("Dodirni za pokretanje", "Tap to start")
                    },
                    style = MaterialTheme.typography.bodySmall,
                    color = if (agent.running) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (agent.chat && agent.available) {
                IconButton(onClick = onTerminal) { Icon(Icons.Filled.Terminal, contentDescription = t("Terminal", "Terminal")) }
            }
            if (agent.running) {
                IconButton(onClick = onStop) { Icon(Icons.Filled.Stop, contentDescription = t("Ugasi", "Stop")) }
            }
        }
    }
}

@Composable
private fun FolderRow(name: String, path: String?, git: Boolean, onClick: () -> Unit) {
    ListItem(
        headlineContent = { Text(name, maxLines = 1, overflow = TextOverflow.Ellipsis) },
        supportingContent = path?.let { { Text(it, maxLines = 1, overflow = TextOverflow.Ellipsis) } },
        leadingContent = { Icon(Icons.Filled.Folder, contentDescription = null) },
        trailingContent = if (git) {
            { Text("git", style = MaterialTheme.typography.labelSmall, color = MaterialTheme.colorScheme.primary) }
        } else {
            null
        },
        modifier = Modifier.clickable(onClick = onClick),
    )
}

@Composable
private fun Loading() {
    Box(Modifier.fillMaxWidth().padding(24.dp), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
}
