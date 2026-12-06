package com.btremote.features.input

import com.btremote.i18n.t
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowLeft
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.automirrored.filled.KeyboardReturn
import androidx.compose.material.icons.automirrored.filled.KeyboardTab
import androidx.compose.material.icons.filled.Backspace
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Keyboard
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Mouse
import androidx.compose.material.icons.filled.PanTool
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardCapitalization
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.protocol.RemoteException
import com.btremote.protocol.jsonArgs
import com.btremote.ui.components.RemoteButton
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.rememberActionRunner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.launch
import kotlin.math.abs

object InputFeature : RemoteFeature {
    override val id = "input"
    override val title: String get() = t("Miš i tastatura", "Mouse & keyboard")
    override val icon: ImageVector = Icons.Filled.Mouse
    override val accent = Color(0xFF7B57C8)
    override val requiredModule = "input"

    private const val SCROLL_STEP_PX = 70f
    private const val TAP_MAX_MS = 250L
    private const val MAX_REPEAT = 200
    private const val TEXT_CHUNK = 150

    private val SHORTCUTS = listOf(
        "Ctrl+C" to "ctrl+c", "Ctrl+V" to "ctrl+v", "Ctrl+Z" to "ctrl+z", "Ctrl+A" to "ctrl+a",
        "Alt+Tab" to "alt+tab", "Alt+F4" to "alt+f4", "Super" to "super", "Esc" to "escape",
        "F5" to "f5", "F11" to "f11", "Delete" to "delete",
    )

    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val haptic = LocalHapticFeedback.current
        val scope = rememberCoroutineScope()
        var lastError by remember { mutableStateOf(0L) }
        val showError: (Exception) -> Unit = { e ->
            // pokreti miša mogu proizvesti mnogo grešaka zaredom; prikaži najviše jednu u 3 s
            val now = System.currentTimeMillis()
            if (now - lastError > 3000) {
                lastError = now
                runner.showError((e as? RemoteException)?.message ?: e.message ?: e.javaClass.simpleName)
            }
        }
        val motion = remember(remote) { MotionSender(remote, showError) }
        var field by remember { mutableStateOf("") }
        var sent by remember { mutableStateOf("") }
        // Tipke i tekst idu redom, jedno za drugim. Kad nešto ne uspije, računar možda nije
        // dobio sve: polje se prazni, a poslovi iz reda koji se oslanjaju na staro stanje
        // se preskaču (generacija), pa sljedeće kucanje ne nastavlja od pogrešnog teksta.
        val keyQueue = remember(remote) { Channel<Pair<Int, suspend () -> Unit>>(Channel.UNLIMITED) }
        val generation = remember { intArrayOf(0) }
        LaunchedEffect(motion) { motion.run() }
        LaunchedEffect(keyQueue) {
            for ((gen, job) in keyQueue) {
                if (gen != generation[0]) continue
                try {
                    job()
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    generation[0]++
                    field = ""
                    sent = ""
                    showError(e)
                }
            }
        }
        fun enqueue(job: suspend () -> Unit) { keyQueue.trySend(generation[0] to job) }
        fun key(k: String, repeat: Int = 1) = enqueue { remote.call("input.key", jsonArgs("key" to k, "repeat" to repeat)) }

        var dragging by remember { mutableStateOf(false) }
        var showKeyboard by remember { mutableStateOf(false) }

        fun onType(now: String) {
            val diff = typingDiff(sent, now)
            field = now
            sent = now
            chunkCount(diff.backspaces, MAX_REPEAT).forEach { key("backspace", it) }
            chunkText(diff.insert, TEXT_CHUNK).forEach { part ->
                // naša slova idu sporije (Ctrl+Shift+U), pa duži rok za duži tekst
                enqueue { remote.call("input.text", jsonArgs("text" to part), timeoutMs = 8_000L + part.length * 120L) }
            }
        }

        fun click(button: String) {
            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            scope.launch {
                try {
                    remote.call("input.click", jsonArgs("button" to button))
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    showError(e)
                }
            }
        }

        // Ako se ekran napusti dok je „Drži“ uključeno, pusti dugme na računaru.
        val draggingNow by rememberUpdatedState(dragging)
        DisposableEffect(remote) {
            onDispose {
                if (draggingNow) {
                    MainScope().launch {
                        runCatching { remote.call("input.button", jsonArgs("button" to "left", "pressed" to false)) }
                    }
                }
            }
        }
        val focus = remember { FocusRequester() }
        LaunchedEffect(showKeyboard) { if (showKeyboard) focus.requestFocus() }

        fun setDragging(on: Boolean) {
            dragging = on
            runner.run { remote.call("input.button", jsonArgs("button" to "left", "pressed" to on)) }
        }

        FeatureScaffold(title, onBack, actions = {
            IconButton(onClick = { showKeyboard = !showKeyboard }) {
                Icon(if (showKeyboard) Icons.Filled.Close else Icons.Filled.Keyboard, contentDescription = t("Tastatura", "Keyboard"))
            }
        }) { padding ->
            Column(
                Modifier.fillMaxSize().padding(padding).imePadding().padding(horizontal = 16.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Touchpad(
                    modifier = Modifier.fillMaxWidth().weight(1f).heightIn(min = 140.dp),
                    onMove = { x, y -> val (px, py) = pointerDelta(x, y); motion.move(px, py) },
                    onScroll = { motion.scroll(it) },
                    onTap = { fingers -> click(if (fingers >= 2) "right" else "left") },
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    RemoteButton(t("Lijevi", "Left"), { click("left") }, Modifier.weight(1f), tonal = true)
                    FilterChip(
                        selected = dragging,
                        onClick = { setDragging(!dragging) },
                        label = { Text(t("Drži", "Hold")) },
                        leadingIcon = { Icon(Icons.Filled.PanTool, contentDescription = null) },
                        modifier = Modifier.align(Alignment.CenterVertically),
                    )
                    RemoteButton(t("Desni", "Right"), { click("right") }, Modifier.weight(1f), tonal = true)
                }

                if (showKeyboard) {
                    OutlinedTextField(
                        value = field,
                        onValueChange = { onType(it) },
                        modifier = Modifier.fillMaxWidth().focusRequester(focus),
                        placeholder = { Text(t("Kucaj: ide odmah na računar", "Type: goes straight to the computer")) },
                        singleLine = true,
                        keyboardOptions = KeyboardOptions(
                            capitalization = KeyboardCapitalization.None,
                            autoCorrectEnabled = false,
                            imeAction = ImeAction.Send,
                        ),
                        keyboardActions = KeyboardActions(onSend = {
                            key("enter")
                            field = ""
                            sent = ""
                        }),
                        trailingIcon = {
                            IconButton(onClick = { field = ""; sent = "" }) {
                                Icon(Icons.Filled.Close, contentDescription = t("Očisti polje (ne briše na računaru)", "Clear field (does not delete on the computer)"))
                            }
                        },
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp), modifier = Modifier.fillMaxWidth()) {
                    val pad = PaddingValues(horizontal = 4.dp)
                    val m = Modifier.weight(1f)
                    RemoteButton("", { key("left") }, m, icon = Icons.AutoMirrored.Filled.KeyboardArrowLeft, tonal = true, contentPadding = pad)
                    RemoteButton("", { key("up") }, m, icon = Icons.Filled.KeyboardArrowUp, tonal = true, contentPadding = pad)
                    RemoteButton("", { key("down") }, m, icon = Icons.Filled.KeyboardArrowDown, tonal = true, contentPadding = pad)
                    RemoteButton("", { key("right") }, m, icon = Icons.AutoMirrored.Filled.KeyboardArrowRight, tonal = true, contentPadding = pad)
                    RemoteButton("", { key("backspace") }, m, icon = Icons.Filled.Backspace, tonal = true, contentPadding = pad)
                    RemoteButton("", { key("enter") }, m, icon = Icons.AutoMirrored.Filled.KeyboardReturn, contentPadding = pad)
                }
                FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    RemoteButton("Tab", { key("tab") }, icon = Icons.AutoMirrored.Filled.KeyboardTab, tonal = true)
                    SHORTCUTS.forEach { (label, combo) ->
                        RemoteButton(label, { key(combo) }, tonal = true, contentPadding = PaddingValues(horizontal = 12.dp))
                    }
                }
            }
        }
    }

    /**
     * Touchpad: jedan prst pomjera kursor, dodir = lijevi klik, dodir sa dva prsta =
     * desni klik, prevlačenje sa dva prsta = skrolovanje.
     */
    @Composable
    private fun Touchpad(
        modifier: Modifier,
        onMove: (Float, Float) -> Unit,
        onScroll: (Int) -> Unit,
        onTap: (fingers: Int) -> Unit,
    ) {
        val move by rememberUpdatedState(onMove)
        val scroll by rememberUpdatedState(onScroll)
        val tap by rememberUpdatedState(onTap)
        Surface(
            modifier = modifier.pointerInput(Unit) {
                val slop = viewConfiguration.touchSlop
                awaitEachGesture {
                    val first = awaitFirstDown(requireUnconsumed = false)
                    val start = first.uptimeMillis
                    var end = start
                    var fingers = 1
                    var travelled = 0f
                    var pendingX = 0f
                    var pendingY = 0f
                    var scrollAcc = 0f
                    while (true) {
                        val event = awaitPointerEvent()
                        val pressed = event.changes.filter { it.pressed }
                        fingers = maxOf(fingers, pressed.size)
                        end = event.changes.maxOf { it.uptimeMillis }
                        if (pressed.size >= 2) {
                            val dy = pressed.map { it.position.y - it.previousPosition.y }.average().toFloat()
                            travelled += abs(dy)
                            scrollAcc += dy
                            val steps = (scrollAcc / SCROLL_STEP_PX).toInt()
                            if (steps != 0) {
                                scrollAcc -= steps * SCROLL_STEP_PX
                                scroll(-steps) // prsti gore = stranica ide dolje (kao na telefonu)
                            }
                        } else if (pressed.size == 1 && fingers == 1) {
                            val c = pressed[0]
                            val d = c.position - c.previousPosition
                            travelled += abs(d.x) + abs(d.y)
                            pendingX += d.x
                            pendingY += d.y
                            // sitni pokreti pri dodiru ne pomjeraju kursor (da klik ne promaši)
                            if (travelled > slop) {
                                move(pendingX, pendingY)
                                pendingX = 0f
                                pendingY = 0f
                            }
                        }
                        event.changes.forEach { it.consume() }
                        if (pressed.isEmpty()) break
                    }
                    if (travelled <= slop && end - start <= TAP_MAX_MS * fingers) tap(fingers)
                }
            },
            shape = MaterialTheme.shapes.extraLarge,
            color = MaterialTheme.colorScheme.surfaceVariant,
        ) {
            Box(contentAlignment = Alignment.Center) {
                Text(
                    t("Prevuci prstom za pomjeranje miša\nDodir = klik · dva prsta = desni klik\nDva prsta gore/dolje = skrolovanje", "Drag a finger to move the mouse\nTap = click · two fingers = right click\nTwo fingers up/down = scroll"),
                    style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.6f),
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}
