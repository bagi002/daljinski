package com.btremote.features.terminal

import com.btremote.i18n.t
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.Keyboard
import androidx.compose.material.icons.filled.Terminal
import androidx.compose.material.icons.filled.TextDecrease
import androidx.compose.material.icons.filled.TextIncrease
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SmallFloatingActionButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshotFlow
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.protocol.RemoteException
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.rememberActionRunner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

/** Zadnji ekran svakog terminala (po sid-u): ostaje dok se vraćaš na početni ekran i nazad. */
object TerminalStore {
    private val states = mutableMapOf<String, TermState>()
    fun get(sid: String): TermState = synchronized(states) { states[sid] ?: TermState() }
    fun put(sid: String, state: TermState) = synchronized(states) { states[sid] = state }
}

/** Osnovni terminal (ljuska); ostali (AI agenti) imaju svoj sid. */
const val SHELL_SID = "shell"

private val TERM_BG = Color(0xFF1E1E1E)
private val TERM_FG = Color(0xFFD3D7CF)
private val CURSOR = Color(0xFFE0E0E0)

/** Polje za kucanje uvijek počinje ovim znakom, da bi i Backspace u praznom polju stigao. */
private const val SENTINEL = " "
private const val MAX_WRITE = 4000

private fun emptyField() = TextFieldValue(SENTINEL, TextRange(SENTINEL.length))

object TerminalFeature : RemoteFeature {
    override val id = "terminal"
    override val title = "Terminal"
    override val icon: ImageVector = Icons.Filled.Terminal
    override val accent = Color(0xFF455A64)
    override val requiredModule = "terminal"
    override val section = com.btremote.features.FeatureSection.DEVELOPER

    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) = TerminalView(remote, onBack)
}

/**
 * Ekran jednog terminala na računaru. [sid] razlikuje terminale (ljuska, agent u folderu...),
 * [openArgs] idu uz terminal.open (npr. cwd i agent).
 */
@Composable
fun TerminalView(
    remote: Remote,
    onBack: () -> Unit,
    sid: String = SHELL_SID,
    title: String = "Terminal",
    openArgs: List<Pair<String, Any?>> = emptyList(),
    closeQuestion: String = t("Zatvoriti terminal?", "Close the terminal?"),
    closeText: String = t("Ugasiće se ljuska i svi programi pokrenuti u njoj.", "The shell and all programs started in it will be stopped."),
    onClosed: (() -> Unit)? = null,
) {
        // Stariji servis zna samo za jedan terminal: njemu se sid ne šalje.
        fun args(vararg pairs: Pair<String, Any?>) =
            jsonArgs(*pairs, *(if (sid == SHELL_SID) emptyArray() else arrayOf("sid" to sid)))
        val runner = rememberActionRunner()
        val scope = rememberCoroutineScope()
        var state by remember(sid) { mutableStateOf(TerminalStore.get(sid)) }
        var fontSp by rememberSaveable { mutableStateOf(12f) }
        var size by remember { mutableStateOf<Pair<Int, Int>?>(null) }
        // Kursor polja je uvijek na kraju: inače bi prvo slovo otišlo ispred SENTINEL-a,
        // pa bi se računaru poslao i taj razmak.
        var field by remember { mutableStateOf(emptyField()) }
        var sent by remember { mutableStateOf(SENTINEL) }
        var ctrl by remember { mutableStateOf(false) }
        var follow by remember { mutableStateOf(true) }
        var confirmClose by remember { mutableStateOf(false) }
        val focus = remember { FocusRequester() }
        val keyboard = LocalSoftwareKeyboardController.current
        val listState = rememberLazyListState()

        fun showError(e: Exception) = runner.showError((e as? RemoteException)?.message ?: e.message ?: e.javaClass.simpleName)

        // Ekran sa računara
        LaunchedEffect(remote) {
            remote.events.collect { ev ->
                if (ev.name != "terminal.screen" || (ev.data.string("sid") ?: SHELL_SID) != sid) return@collect
                val (next, missed) = applyScreen(state, ev.data)
                state = next
                TerminalStore.put(sid, next)
                if (missed) launch { runCatching { remote.call("terminal.refresh", args()) } }
            }
        }

        // Otvori terminal (ili se vrati u postojeći) čim znamo veličinu, i pri svakoj novoj vezi.
        val currentSize by rememberUpdatedState(size)
        suspend fun open() {
            val (cols, rows) = currentSize ?: return
            try {
                remote.call("terminal.open", args("cols" to cols, "rows" to rows, *openArgs.toTypedArray()), timeoutMs = 20_000)
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                showError(e)
            }
        }
        LaunchedEffect(remote, size != null) {
            if (size != null) remote.connections.collect { open() }
        }
        var lastSent by remember { mutableStateOf<Pair<Int, Int>?>(null) }
        LaunchedEffect(size) {
            val s = size ?: return@LaunchedEffect
            delay(250) // tastatura se još otvara/zatvara
            if (lastSent != null && lastSent != s) {
                runCatching { remote.call("terminal.resize", args("cols" to s.first, "rows" to s.second)) }
            }
            lastSent = s
        }

        // Kucanje ide redom; dok jedan zahtjev putuje, sljedeće se skuplja u jedan.
        val out = remember(remote) { Channel<String>(Channel.UNLIMITED) }
        LaunchedEffect(out) {
            for (first in out) {
                val batch = StringBuilder(first)
                while (batch.length < MAX_WRITE) batch.append(out.tryReceive().getOrNull() ?: break)
                try {
                    remote.call("terminal.write", args("data" to batch.toString()))
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    showError(e)
                }
            }
        }
        fun send(data: String) {
            if (data.isEmpty()) return
            follow = true
            out.trySend(data)
        }
        fun key(data: String) {
            send(data)
            field = emptyField()
            sent = SENTINEL
        }
        fun onType(value: TextFieldValue) {
            val now = value.text
            if (now == field.text) {
                field = value.copy(selection = TextRange(now.length))
                return
            }
            val usedCtrl = ctrl
            val data = terminalTyping(sent, now, usedCtrl)
            if (usedCtrl && data.isNotEmpty()) ctrl = false
            send(data)
            if (!now.startsWith(SENTINEL) || usedCtrl) {
                field = emptyField()
                sent = SENTINEL
            } else {
                field = value.copy(selection = TextRange(now.length))
                sent = now
            }
        }
        fun showKeyboard() {
            focus.requestFocus()
            keyboard?.show()
        }

        // Ekran napušten: računar prestaje slati ekran (terminal i dalje radi).
        DisposableEffect(remote, sid) {
            onDispose {
                CoroutineScope(Dispatchers.IO).launch { runCatching { remote.call("terminal.detach", args()) } }
            }
        }

        // Prati dno dok korisnik ne odskroluje gore.
        LaunchedEffect(listState) {
            snapshotFlow { listState.isScrollInProgress }.collect { scrolling ->
                if (!scrolling) follow = !listState.canScrollForward
            }
        }
        val total = state.history.size + state.lines.size
        LaunchedEffect(state, follow) {
            if (follow && total > 0) listState.scrollToItem(total - 1)
        }

        if (confirmClose) {
            AlertDialog(
                onDismissRequest = { confirmClose = false },
                title = { Text(closeQuestion) },
                text = { Text(closeText) },
                confirmButton = {
                    TextButton(onClick = {
                        confirmClose = false
                        scope.launch {
                            try {
                                remote.call("terminal.close", args())
                                state = TermState()
                                TerminalStore.put(sid, state)
                                if (onClosed != null) onClosed() else open()
                            } catch (e: CancellationException) {
                                throw e
                            } catch (e: Exception) {
                                showError(e)
                            }
                        }
                    }) { Text(t("Zatvori", "Close")) }
                },
                dismissButton = { TextButton(onClick = { confirmClose = false }) { Text(t("Odustani", "Cancel")) } },
            )
        }

        FeatureScaffold(
            title = state.title.ifBlank { title },
            onBack = onBack,
            actions = {
                IconButton(onClick = { fontSp = (fontSp - 1f).coerceAtLeast(8f) }) {
                    Icon(Icons.Filled.TextDecrease, contentDescription = t("Manja slova", "Smaller text"))
                }
                IconButton(onClick = { fontSp = (fontSp + 1f).coerceAtMost(22f) }) {
                    Icon(Icons.Filled.TextIncrease, contentDescription = t("Veća slova", "Larger text"))
                }
                IconButton(onClick = { confirmClose = true }) {
                    Icon(Icons.Filled.Close, contentDescription = t("Zatvori terminal", "Close terminal"))
                }
            },
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding).imePadding()) {
                val textStyle = TextStyle(
                    fontFamily = FontFamily.Monospace,
                    fontSize = fontSp.sp,
                    lineHeight = (fontSp * 1.2f).sp,
                    color = TERM_FG,
                )
                val measurer = rememberTextMeasurer()
                val density = LocalDensity.current
                val cell = remember(fontSp) {
                    val m = measurer.measure("MMMMMMMMMM", textStyle, softWrap = false)
                    m.size.width / 10f to m.size.height.toFloat()
                }
                val rowHeight = with(density) { cell.second.toDp() }

                BoxWithConstraints(
                    Modifier
                        .weight(1f)
                        .fillMaxWidth()
                        .background(TERM_BG)
                        .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null) { showKeyboard() }
                        .padding(horizontal = 2.dp),
                ) {
                    val measured = terminalSize(constraints.maxWidth.toFloat(), constraints.maxHeight.toFloat(), cell.first, cell.second)
                    LaunchedEffect(measured) { size = measured }

                    LazyColumn(state = listState, modifier = Modifier.fillMaxSize()) {
                        itemsIndexed(state.history) { _, line ->
                            Text(lineText(line, null), style = textStyle, softWrap = false, maxLines = 1, modifier = Modifier.height(rowHeight))
                        }
                        itemsIndexed(state.lines) { y, line ->
                            val cursorX = if (state.cursorVisible && y == state.cursorY) state.cursorX else null
                            Text(lineText(line, cursorX), style = textStyle, softWrap = false, maxLines = 1, modifier = Modifier.height(rowHeight))
                        }
                    }
                    if (!follow) {
                        SmallFloatingActionButton(
                            onClick = { follow = true },
                            modifier = Modifier.align(Alignment.BottomEnd).padding(8.dp),
                        ) { Icon(Icons.Filled.KeyboardArrowDown, contentDescription = t("Na dno", "To bottom")) }
                    }
                    if (state.loaded && !state.alive) {
                        Column(
                            Modifier.align(Alignment.Center).background(MaterialTheme.colorScheme.surface, MaterialTheme.shapes.large).padding(20.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                        ) {
                            Text(t("Terminal je zatvoren", "The terminal is closed"), style = MaterialTheme.typography.titleMedium)
                            Button(onClick = { scope.launch { open() } }, modifier = Modifier.padding(top = 12.dp)) {
                                Text(t("Otvori novi", "Open new"))
                            }
                        }
                    } else if (!state.loaded) {
                        Text(t("Otvaram terminal…", "Opening terminal…"), color = TERM_FG, modifier = Modifier.align(Alignment.Center))
                    }
                }

                // Nevidljivo polje koje prima tastaturu telefona.
                BasicTextField(
                    value = field,
                    onValueChange = { onType(it) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(
                        capitalization = KeyboardCapitalization.None,
                        autoCorrectEnabled = false,
                        keyboardType = KeyboardType.Ascii,
                        imeAction = ImeAction.Send,
                    ),
                    keyboardActions = KeyboardActions(onSend = { key(TermKeys.ENTER) }),
                    modifier = Modifier.size(1.dp).alpha(0f).focusRequester(focus),
                )

                KeyBar(
                    ctrl = ctrl,
                    onCtrl = { ctrl = !ctrl; showKeyboard() },
                    onKey = { key(it) },
                    appCursor = state.appCursor,
                    onKeyboard = { showKeyboard() },
                )
            }
        }
    }

@Composable
private fun KeyBar(ctrl: Boolean, onCtrl: () -> Unit, onKey: (String) -> Unit, appCursor: Boolean, onKeyboard: () -> Unit) {
        val pad = PaddingValues(horizontal = 10.dp, vertical = 0.dp)
        @Composable
        fun K(label: String, data: String) {
            FilledTonalButton(onClick = { onKey(data) }, contentPadding = pad, modifier = Modifier.heightIn(min = 40.dp)) {
                Text(label, fontFamily = FontFamily.Monospace)
            }
        }
        Row(
            Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()).padding(horizontal = 6.dp, vertical = 6.dp),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            IconButton(onClick = onKeyboard) { Icon(Icons.Filled.Keyboard, contentDescription = t("Tastatura", "Keyboard")) }
            FilterChip(selected = ctrl, onClick = onCtrl, label = { Text("Ctrl") })
            K("Esc", TermKeys.ESC)
            K("Tab", TermKeys.TAB)
            K("↑", TermKeys.cursor('A', appCursor))
            K("↓", TermKeys.cursor('B', appCursor))
            K("←", TermKeys.cursor('D', appCursor))
            K("→", TermKeys.cursor('C', appCursor))
            K("^C", "\u0003")
            K("^D", "\u0004")
            K("^Z", "\u001a")
            K("^L", "\u000c")
            K("^R", "\u0012")
            K("|", "|")
            K("~", "~")
            K("/", "/")
            K("-", "-")
            K("Home", TermKeys.cursor('H', appCursor))
            K("End", TermKeys.cursor('F', appCursor))
            K("PgUp", TermKeys.PAGE_UP)
            K("PgDn", TermKeys.PAGE_DOWN)
            K("Del", TermKeys.DELETE)
            K("⏎", TermKeys.ENTER)
        }
    }

/** Red terminala sa bojama; [cursorX] dobija kursor (obrnute boje). */
private fun lineText(line: TermLine, cursorX: Int?): AnnotatedString = buildAnnotatedString {
    for (run in line) {
        val fg = run.fg?.let { Color(0xFF000000.toInt() or it) } ?: TERM_FG
        val bg = run.bg?.let { Color(0xFF000000.toInt() or it) }
        val (f, b) = if (run.reverse) (bg ?: TERM_BG) to fg else fg to bg
        val style = SpanStyle(
            color = f,
            background = b ?: Color.Unspecified,
            fontWeight = if (run.bold) FontWeight.Bold else null,
            fontStyle = if (run.italic) FontStyle.Italic else null,
            textDecoration = if (run.underline) TextDecoration.Underline else null,
        )
        val start = length
        append(run.text)
        addStyle(style, start, length)
    }
    if (cursorX != null && cursorX >= 0) {
        while (length <= cursorX) append(' ')
        addStyle(SpanStyle(color = TERM_BG, background = CURSOR), cursorX, cursorX + 1)
    }
}
