package com.btremote.features.projects

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.AddComment
import androidx.compose.material.icons.filled.Block
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Error
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilledIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.btremote.connection.Remote
import com.btremote.i18n.t
import com.btremote.protocol.RemoteException
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.rememberActionRunner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull

/** Stavka razgovora sa računara (modul chat). */
data class ChatItem(
    val id: String,
    val kind: String,
    val text: String = "",
    val name: String = "",
    val summary: String = "",
    val status: String = "",
    val output: String = "",
)

/** Pitanje agenta sa ekrana terminala (dozvola, izbor u meniju). */
data class AgentPrompt(val text: String, val options: List<String>, val selected: Int)

/** /komanda agenta za prijedloge u polju za poruku. */
data class SlashCommand(val name: String, val description: String, val hint: String)

fun chatItem(o: JsonObject) = ChatItem(
    id = o.string("id").orEmpty(),
    kind = o.string("kind").orEmpty(),
    text = o.string("text").orEmpty(),
    name = o.string("name").orEmpty(),
    summary = o.string("summary").orEmpty(),
    status = o.string("status").orEmpty(),
    output = o.string("output").orEmpty(),
)

private fun prompt(o: JsonObject): AgentPrompt? = (o["prompt"] as? JsonObject)?.let { p ->
    AgentPrompt(
        p.string("text").orEmpty(),
        (p["options"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull }.orEmpty(),
        p.int("selected") ?: 0,
    )
}

/** Prijedlozi dok se kuca /komanda (samo prva riječ, bez razmaka). */
fun slashSuggestions(input: String, commands: List<SlashCommand>, max: Int = 8): List<SlashCommand> {
    if (!input.startsWith("/") || input.contains(' ') || input.contains('\n')) return emptyList()
    val q = input.lowercase()
    val starts = commands.filter { it.name.lowercase().startsWith(q) }
    val contains = commands.filter { it !in starts && q.length > 1 && it.name.lowercase().contains(q.drop(1)) }
    return (starts + contains).filter { it.name.lowercase() != q }.take(max)
}

/** Ubaci novu ili zamijeni postojeću stavku (isti id). */
fun MutableList<ChatItem>.upsert(item: ChatItem) {
    val i = indexOfFirst { it.id == item.id }
    if (i >= 0) this[i] = item else add(item)
}

/**
 * Razgovor sa AI agentom kao u VS Code-u: poruke, alati koje agent koristi, pitanja agenta.
 * Chat je pogled na agenta koji radi u terminalu (tmux) na računaru: ista sesija se vidi i
 * u terminalu, a poruke i /komande se tamo „otkucaju“.
 */
@Composable
fun AgentChatView(remote: Remote, agent: String, agentName: String, path: String, onBack: () -> Unit, onTerminal: () -> Unit) {
    val runner = rememberActionRunner()
    val items = remember { mutableStateListOf<ChatItem>() }
    var state by remember { mutableStateOf("stopped") }
    var question by remember { mutableStateOf<AgentPrompt?>(null) }
    var activity by remember { mutableStateOf("") }
    var footer by remember { mutableStateOf("") }
    var commands by remember { mutableStateOf<List<SlashCommand>?>(null) }
    var commandsLoading by remember { mutableStateOf(false) }
    var chatId by remember { mutableStateOf<String?>(null) }
    var seq by remember { mutableStateOf(-1) }
    var loaded by remember { mutableStateOf(false) }
    var input by rememberSaveable { mutableStateOf("") }
    var confirmNew by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val base = arrayOf<Pair<String, Any?>>("agent" to agent, "path" to path)

    fun errorText(e: Exception) = (e as? RemoteException)?.message ?: e.message ?: e.javaClass.simpleName

    fun applySnapshot(r: JsonObject) {
        chatId = r.string("chat")
        seq = r.int("seq") ?: 0
        state = r.string("state") ?: "idle"
        question = prompt(r)
        activity = r.string("activity").orEmpty()
        footer = r.string("footer").orEmpty()
        items.clear()
        (r["items"] as? JsonArray)?.mapNotNull { it as? JsonObject }?.forEach { items.add(chatItem(it)) }
        loaded = true
    }

    suspend fun open() {
        try {
            applySnapshot(remote.call("chat.open", jsonArgs(*base), timeoutMs = 20_000))
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            runner.showError(errorText(e))
        }
    }

    // Događaji sa računara; preskočen seq = nešto je propalo, pa cijelo stanje iznova.
    LaunchedEffect(remote) {
        remote.events.collect { ev ->
            if (ev.name != "chat.event" || ev.data.string("chat") != chatId || chatId == null) return@collect
            val next = ev.data.int("seq") ?: return@collect
            if (next != seq + 1) {
                launch { open() }
                return@collect
            }
            seq = next
            state = ev.data.string("state") ?: state
            question = prompt(ev.data)
            activity = ev.data.string("activity").orEmpty()
            footer = ev.data.string("footer").orEmpty()
            (ev.data["item"] as? JsonObject)?.let { items.upsert(chatItem(it)) }
        }
    }
    LaunchedEffect(remote) { remote.connections.collect { open() } }
    DisposableEffect(remote, agent, path) {
        onDispose { CoroutineScope(Dispatchers.IO).launch { runCatching { remote.call("chat.leave", jsonArgs(*base)) } } }
    }
    // Na dno kad stigne nešto novo (i kad se pojavi traka za odobrenje).
    LaunchedEffect(items.size, items.lastOrNull(), question) {
        if (items.isNotEmpty()) listState.animateScrollToItem(items.size - 1)
    }

    fun send() {
        val text = input.trim()
        if (text.isEmpty()) return
        runner.run {
            remote.call("chat.send", jsonArgs(*base, "text" to text), timeoutMs = 30_000)
            input = ""
        }
    }

    // /komande se učitaju kad se prvi put otkuca „/“.
    LaunchedEffect(input.startsWith("/")) {
        if (input.startsWith("/") && commands == null && !commandsLoading) {
            commandsLoading = true
            try {
                val r = remote.call("chat.commands", jsonArgs(*base), timeoutMs = 30_000)
                commands = (r["commands"] as? JsonArray)?.mapNotNull { it as? JsonObject }?.map {
                    SlashCommand(it.string("name").orEmpty(), it.string("description").orEmpty(), it.string("hint").orEmpty())
                }.orEmpty()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                commands = emptyList()
            } finally {
                commandsLoading = false
            }
        }
    }
    val suggestions = slashSuggestions(input, commands.orEmpty())

    if (confirmNew) {
        AlertDialog(
            onDismissRequest = { confirmNew = false },
            title = { Text(t("Novi razgovor?", "New conversation?")) },
            text = { Text(t("$agentName počinje iz početka (${if (agent == "codex") "/new" else "/clear"}).", "$agentName starts fresh (${if (agent == "codex") "/new" else "/clear"}).")) },
            confirmButton = {
                TextButton(onClick = {
                    confirmNew = false
                    runner.run { applySnapshot(remote.call("chat.new", jsonArgs(*base), timeoutMs = 20_000)) }
                }) { Text(t("Novi", "New")) }
            },
            dismissButton = { TextButton(onClick = { confirmNew = false }) { Text(t("Odustani", "Cancel")) } },
        )
    }

    FeatureScaffold(
        title = "$agentName · ${path.substringAfterLast('/')}",
        onBack = onBack,
        actions = {
            IconButton(onClick = { confirmNew = true }) { Icon(Icons.Filled.AddComment, contentDescription = t("Novi razgovor", "New conversation")) }
            IconButton(onClick = onTerminal) { Icon(Icons.Filled.Terminal, contentDescription = t("Terminal", "Terminal")) }
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).imePadding()) {
            Box(Modifier.weight(1f).fillMaxWidth()) {
                LazyColumn(
                    state = listState,
                    contentPadding = PaddingValues(12.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    items(items, key = { it.id }) { item -> ChatRow(item) }
                }
                if (!loaded) {
                    CircularProgressIndicator(Modifier.align(Alignment.Center))
                } else if (items.isEmpty() && question == null) {
                    Text(
                        when (state) {
                            "stopped" -> t(
                                "$agentName ne radi u ovom folderu. Prva poruka ga pokreće (u terminalu, pa se vidi i tamo).",
                                "$agentName is not running in this folder. The first message starts it (in the terminal, so it shows there too).",
                            )
                            "starting" -> t("Pokrećem $agentName…", "Starting $agentName…")
                            else -> t("Napiši šta $agentName treba da uradi u ovom folderu. / otvara komande.", "Tell $agentName what to do in this folder. / opens commands.")
                        },
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.align(Alignment.Center).padding(32.dp),
                    )
                }
            }

            question?.let { q ->
                PromptBar(agentName, q, onChoose = { i -> runner.run { remote.call("chat.choose", jsonArgs(*base, "index" to i)) } })
            }

            if (state == "working" || state == "starting") {
                Row(Modifier.fillMaxWidth().padding(horizontal = 12.dp), verticalAlignment = Alignment.CenterVertically) {
                    Column(Modifier.weight(1f)) {
                        LinearProgressIndicator(Modifier.fillMaxWidth())
                        if (activity.isNotBlank()) {
                            Text(activity, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        }
                    }
                    if (state == "working" && question == null) {
                        TextButton(onClick = { runner.run { remote.call("chat.interrupt", jsonArgs(*base)) } }) {
                            Icon(Icons.Filled.Stop, contentDescription = null)
                            Text(t("Zaustavi", "Stop"))
                        }
                    }
                }
            }

            if (suggestions.isNotEmpty()) {
                Surface(
                    color = MaterialTheme.colorScheme.surfaceContainerHigh,
                    shape = MaterialTheme.shapes.medium,
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 8.dp).heightIn(max = 260.dp),
                ) {
                    LazyColumn {
                        items(suggestions, key = { it.name }) { c ->
                            Column(
                                Modifier.fillMaxWidth().clickable { input = c.name + " " }.padding(horizontal = 12.dp, vertical = 8.dp),
                            ) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    Text(c.name, fontFamily = FontFamily.Monospace, fontWeight = FontWeight.SemiBold)
                                    if (c.hint.isNotBlank()) {
                                        Spacer(Modifier.size(8.dp))
                                        Text(c.hint, fontFamily = FontFamily.Monospace, fontSize = 11.sp, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1, overflow = TextOverflow.Ellipsis)
                                    }
                                }
                                if (c.description.isNotBlank()) {
                                    Text(c.description, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 2, overflow = TextOverflow.Ellipsis)
                                }
                            }
                        }
                    }
                }
            } else if (input.startsWith("/") && !input.contains(' ') && commandsLoading) {
                LinearProgressIndicator(Modifier.fillMaxWidth().padding(horizontal = 8.dp))
            }

            Row(Modifier.fillMaxWidth().padding(8.dp), verticalAlignment = Alignment.Bottom) {
                OutlinedTextField(
                    value = input,
                    onValueChange = { input = it },
                    placeholder = { Text(t("Poruka ili /komanda", "Message or /command")) },
                    maxLines = 6,
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.size(8.dp))
                FilledIconButton(onClick = { send() }, enabled = question == null && state != "starting" && input.isNotBlank() && loaded) {
                    Icon(Icons.AutoMirrored.Filled.Send, contentDescription = t("Pošalji", "Send"))
                }
            }
            if (footer.isNotBlank()) {
                // Režim rada agenta; kod Claude Code-a dodir mijenja režim (kao Shift+Tab).
                Text(
                    footer,
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.fillMaxWidth()
                        .clickable(enabled = agent == "claude") { runner.run { remote.call("chat.key", jsonArgs(*base, "key" to "mode")) } }
                        .padding(start = 16.dp, end = 16.dp, bottom = 8.dp),
                )
            }
        }
    }
}

@Composable
private fun ChatRow(item: ChatItem) {
    when (item.kind) {
        "user" -> Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End) {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer,
                shape = RoundedCornerShape(16.dp, 16.dp, 4.dp, 16.dp),
                modifier = Modifier.widthIn(max = 320.dp),
            ) {
                SelectionContainer { Text(item.text, modifier = Modifier.padding(12.dp)) }
            }
        }
        "text" -> SelectionContainer { MarkdownText(item.text) }
        "tool" -> ToolRow(item)
        "error" -> Surface(color = MaterialTheme.colorScheme.errorContainer, shape = MaterialTheme.shapes.medium) {
            SelectionContainer { Text(item.text, color = MaterialTheme.colorScheme.onErrorContainer, modifier = Modifier.padding(12.dp)) }
        }
        else -> Text(item.text, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun ToolRow(item: ChatItem) {
    var open by rememberSaveable(item.id) { mutableStateOf(false) }
    Surface(
        color = MaterialTheme.colorScheme.surfaceContainerHigh,
        shape = MaterialTheme.shapes.medium,
        modifier = Modifier.fillMaxWidth().animateContentSize().clickable(enabled = item.output.isNotEmpty()) { open = !open },
    ) {
        Column(Modifier.padding(horizontal = 12.dp, vertical = 8.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                when (item.status) {
                    "running" -> CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp)
                    "error" -> Icon(Icons.Filled.Error, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.error)
                    "denied" -> Icon(Icons.Filled.Block, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.error)
                    else -> Icon(Icons.Filled.CheckCircle, null, Modifier.size(18.dp), tint = MaterialTheme.colorScheme.primary)
                }
                Spacer(Modifier.size(8.dp))
                Text(item.name, style = MaterialTheme.typography.labelLarge, fontWeight = FontWeight.SemiBold)
                Spacer(Modifier.size(8.dp))
                Text(
                    item.summary,
                    fontFamily = FontFamily.Monospace,
                    fontSize = 12.sp,
                    maxLines = if (open) 10 else 1,
                    overflow = TextOverflow.Ellipsis,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }
            if (open && item.output.isNotEmpty()) {
                SelectionContainer {
                    Text(
                        item.output,
                        fontFamily = FontFamily.Monospace,
                        fontSize = 11.sp,
                        modifier = Modifier.padding(top = 6.dp).heightIn(max = 320.dp).verticalScroll(rememberScrollState()).horizontalScroll(rememberScrollState()),
                    )
                }
            }
        }
    }
}

@Composable
private fun PromptBar(agentName: String, q: AgentPrompt, onChoose: (Int) -> Unit) {
    Surface(
        color = MaterialTheme.colorScheme.tertiaryContainer,
        shape = MaterialTheme.shapes.large,
        modifier = Modifier.fillMaxWidth().padding(8.dp),
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(t("$agentName pita", "$agentName asks"), style = MaterialTheme.typography.titleSmall)
            if (q.text.isNotBlank()) {
                Surface(color = MaterialTheme.colorScheme.surface, shape = MaterialTheme.shapes.small) {
                    Text(
                        q.text,
                        fontFamily = FontFamily.Monospace,
                        fontSize = 11.sp,
                        modifier = Modifier.fillMaxWidth().heightIn(max = 180.dp).verticalScroll(rememberScrollState()).padding(8.dp),
                    )
                }
            }
            q.options.forEachIndexed { i, option ->
                val modifier = Modifier.fillMaxWidth()
                if (i == q.selected) {
                    Button(onClick = { onChoose(i) }, modifier = modifier) { Text("${i + 1}. $option", maxLines = 3, overflow = TextOverflow.Ellipsis) }
                } else {
                    OutlinedButton(onClick = { onChoose(i) }, modifier = modifier) { Text("${i + 1}. $option", maxLines = 3, overflow = TextOverflow.Ellipsis) }
                }
            }
        }
    }
}

// --- jednostavan markdown: blokovi koda, naslovi, **podebljano**, `kod` ---------------

sealed interface MdBlock {
    data class Code(val text: String) : MdBlock
    data class Para(val text: String) : MdBlock
}

/** Tekst agenta podijeljen na blokove koda (```) i ostalo. */
fun markdownBlocks(text: String): List<MdBlock> {
    val out = mutableListOf<MdBlock>()
    val buf = StringBuilder()
    var inCode = false
    fun flush() {
        val s = buf.toString().trim('\n')
        if (s.isNotBlank()) out += if (inCode) MdBlock.Code(s) else MdBlock.Para(s)
        buf.clear()
    }
    for (line in text.lines()) {
        if (line.trimStart().startsWith("```")) {
            flush()
            inCode = !inCode
        } else {
            buf.appendLine(line)
        }
    }
    flush()
    return out
}

/** **podebljano**, `kod` i naslovi (#) u jednom pasusu. */
fun inlineMarkdown(text: String, codeBackground: androidx.compose.ui.graphics.Color): AnnotatedString = buildAnnotatedString {
    text.lines().forEachIndexed { n, raw ->
        if (n > 0) append('\n')
        val heading = raw.trimStart().startsWith("#")
        val line = if (heading) raw.trimStart().trimStart('#').trimStart() else raw
        val start = length
        var i = 0
        while (i < line.length) {
            when {
                line.startsWith("**", i) && line.indexOf("**", i + 2) > i + 2 -> {
                    val end = line.indexOf("**", i + 2)
                    pushStyle(SpanStyle(fontWeight = FontWeight.Bold))
                    append(line.substring(i + 2, end))
                    pop()
                    i = end + 2
                }
                line[i] == '`' && line.indexOf('`', i + 1) > i + 1 -> {
                    val end = line.indexOf('`', i + 1)
                    pushStyle(SpanStyle(fontFamily = FontFamily.Monospace, background = codeBackground))
                    append(line.substring(i + 1, end))
                    pop()
                    i = end + 1
                }
                else -> {
                    append(line[i])
                    i++
                }
            }
        }
        if (heading) addStyle(SpanStyle(fontWeight = FontWeight.Bold), start, length)
    }
}

@Composable
private fun MarkdownText(text: String) {
    val codeBg = MaterialTheme.colorScheme.surfaceContainerHighest
    Column(verticalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
        for (block in markdownBlocks(text)) {
            when (block) {
                is MdBlock.Code -> Text(
                    block.text,
                    fontFamily = FontFamily.Monospace,
                    fontSize = 12.sp,
                    modifier = Modifier.fillMaxWidth().background(codeBg, MaterialTheme.shapes.small)
                        .horizontalScroll(rememberScrollState()).padding(8.dp),
                )
                is MdBlock.Para -> Text(inlineMarkdown(block.text, codeBg), style = MaterialTheme.typography.bodyMedium)
            }
        }
    }
}
