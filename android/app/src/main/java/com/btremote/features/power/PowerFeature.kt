package com.btremote.features.power

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.PowerSettingsNew
import androidx.compose.material.icons.filled.RestartAlt
import androidx.compose.material.icons.filled.Timer
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.ConfirmDialog
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.RemoteButton
import com.btremote.ui.components.SectionTitle
import com.btremote.ui.components.rememberActionRunner
import com.btremote.ui.formatTime
import kotlinx.coroutines.delay
import kotlinx.serialization.json.JsonObject

/** Zakazano gašenje/restart na PC-u; endAtMs je po satu telefona (za odbrojavanje). */
data class PowerTimer(val kind: String, val endAtMs: Long)

/** power.status / power.timer -> tajmer ili null kad ništa nije zakazano. */
fun parsePowerTimer(data: JsonObject, nowMs: Long): PowerTimer? {
    val kind = data.string("pending") ?: return null
    val remaining = data.int("remaining_s") ?: return null
    return PowerTimer(kind, nowMs + remaining * 1000L)
}

/** Tekst za izbor odlaganja: 30 -> "30 min", 90 -> "1 h 30 min". */
fun minutesLabel(minutes: Int): String {
    val h = minutes / 60
    val m = minutes % 60
    return when {
        h == 0 -> "$m min"
        m == 0 -> "$h h"
        else -> "$h h $m min"
    }
}

object PowerFeature : RemoteFeature {
    override val id = "power"
    override val title: String get() = t("Gašenje", "Power")
    override val icon: ImageVector = Icons.Filled.PowerSettingsNew
    override val accent = Color(0xFFE8710A)
    override val requiredModule = "power"

    private val PRESETS = listOf(15, 30, 45, 60, 90, 120)
    private const val MAX_MINUTES = 24 * 60

    private enum class Kind(val action: String) {
        SHUTDOWN("power.shutdown"),
        RESTART("power.restart");

        val label: String get() = if (this == SHUTDOWN) t("Ugasi računar", "Shut down computer") else t("Restartuj računar", "Restart computer")
        val question: String get() = if (this == SHUTDOWN) t("Ugasiti računar?", "Shut down the computer?") else t("Restartovati računar?", "Restart the computer?")
        val done: String get() = if (this == SHUTDOWN) t("Računar se gasi…", "The computer is shutting down…") else t("Računar se restartuje…", "The computer is restarting…")
    }

    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val haptic = LocalHapticFeedback.current
        var confirm by remember { mutableStateOf<Kind?>(null) }
        var busy by remember { mutableStateOf(false) }
        var done by remember { mutableStateOf<String?>(null) }
        var timer by remember { mutableStateOf<PowerTimer?>(null) }
        var now by remember { mutableStateOf(System.currentTimeMillis()) }
        var customOpen by remember { mutableStateOf(false) }

        LaunchedEffect(remote) {
            runner.runNow { timer = parsePowerTimer(remote.call("power.status"), System.currentTimeMillis()) }
        }
        LaunchedEffect(remote) {
            remote.events.collect {
                if (it.name == "power.timer") timer = parsePowerTimer(it.data, System.currentTimeMillis())
            }
        }
        // Odbrojavanje na ekranu.
        LaunchedEffect(timer) {
            while (timer != null) {
                now = System.currentTimeMillis()
                delay(1000)
            }
        }

        fun schedule(minutes: Int) {
            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
            busy = true
            runner.run {
                try {
                    val data = remote.call("power.shutdown", jsonArgs("delay_s" to minutes * 60))
                    timer = parsePowerTimer(data, System.currentTimeMillis())
                } finally {
                    busy = false
                }
            }
        }

        FeatureScaffold(title, onBack) { padding ->
            Column(
                Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                done?.let {
                    Surface(color = MaterialTheme.colorScheme.secondaryContainer, shape = MaterialTheme.shapes.large) {
                        Text(it, Modifier.padding(20.dp), style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center)
                    }
                }
                val t = timer
                val free = !busy && done == null && t == null
                if (t != null) {
                    TimerCard(t, now) {
                        runner.run { timer = parsePowerTimer(remote.call("power.cancel"), System.currentTimeMillis()) }
                    }
                }
                BigButton(Icons.Filled.PowerSettingsNew, Kind.SHUTDOWN.label, MaterialTheme.colorScheme.error, enabled = free) {
                    confirm = Kind.SHUTDOWN
                }
                BigButton(Icons.Filled.RestartAlt, Kind.RESTART.label, accent, enabled = free) {
                    confirm = Kind.RESTART
                }
                if (busy) CircularProgressIndicator()

                Column(Modifier.fillMaxWidth()) {
                    SectionTitle(t("Ugasi kasnije", "Shut down later"))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        PRESETS.forEach { m ->
                            AssistChip(
                                onClick = { schedule(m) },
                                label = { Text(minutesLabel(m)) },
                                leadingIcon = { Icon(Icons.Filled.Timer, contentDescription = null, Modifier.size(18.dp)) },
                                enabled = free,
                            )
                        }
                        AssistChip(onClick = { customOpen = true }, label = { Text(t("Drugo…", "Other…")) }, enabled = free)
                    }
                }
            }
        }

        confirm?.let { kind ->
            ConfirmDialog(
                title = kind.question,
                text = t("Nesačuvani rad na računaru može biti izgubljen.", "Unsaved work on the computer may be lost."),
                confirmText = if (kind == Kind.SHUTDOWN) t("Ugasi", "Shut down") else t("Restartuj", "Restart"),
                onConfirm = {
                    haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                    busy = true
                    runner.run {
                        try {
                            remote.call(kind.action)
                            done = kind.done
                        } finally {
                            busy = false
                        }
                    }
                },
                onDismiss = { confirm = null },
            )
        }

        if (customOpen) {
            CustomDelayDialog(onPick = { customOpen = false; schedule(it) }, onDismiss = { customOpen = false })
        }
    }

    @Composable
    private fun TimerCard(t: PowerTimer, now: Long, onCancel: () -> Unit) {
        val left = ((t.endAtMs - now) / 1000.0).coerceAtLeast(0.0)
        val what = if (t.kind == "restart") com.btremote.i18n.t("Restart računara za", "Computer restarts in") else com.btremote.i18n.t("Gašenje računara za", "Computer shuts down in")
        Surface(
            color = MaterialTheme.colorScheme.errorContainer,
            shape = MaterialTheme.shapes.extraLarge,
            modifier = Modifier.fillMaxWidth(),
        ) {
            Column(Modifier.padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.Timer, contentDescription = null)
                    Text("  $what", style = MaterialTheme.typography.titleMedium)
                }
                Text(formatTime(left), style = MaterialTheme.typography.displayMedium, modifier = Modifier.padding(vertical = 8.dp))
                RemoteButton(t("Otkaži", "Cancel"), { onCancel() }, icon = Icons.Filled.Close, tonal = true, allowRepeat = false)
            }
        }
    }

    @Composable
    private fun CustomDelayDialog(onPick: (Int) -> Unit, onDismiss: () -> Unit) {
        var text by remember { mutableStateOf("") }
        val minutes = text.toIntOrNull()?.takeIf { it in 1..MAX_MINUTES }
        AlertDialog(
            onDismissRequest = onDismiss,
            title = { Text(t("Ugasi za…", "Shut down in…")) },
            text = {
                OutlinedTextField(
                    value = text,
                    onValueChange = { v -> text = v.filter { it.isDigit() }.take(4) },
                    label = { Text(t("Minuta", "Minutes")) },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                    supportingText = { Text(minutes?.let { t("Računar se gasi za ${minutesLabel(it)}", "The computer shuts down in ${minutesLabel(it)}") } ?: t("1 do $MAX_MINUTES minuta", "1 to $MAX_MINUTES minutes")) },
                )
            },
            confirmButton = {
                TextButton(onClick = { minutes?.let(onPick) }, enabled = minutes != null) { Text(t("Zakaži", "Schedule")) }
            },
            dismissButton = { TextButton(onClick = onDismiss) { Text(t("Odustani", "Cancel")) } },
        )
    }

    @Composable
    private fun BigButton(icon: ImageVector, text: String, color: Color, enabled: Boolean, onClick: () -> Unit) {
        Button(
            onClick = onClick,
            enabled = enabled,
            modifier = Modifier.fillMaxWidth().height(96.dp),
            shape = MaterialTheme.shapes.extraLarge,
            colors = ButtonDefaults.buttonColors(containerColor = color, contentColor = Color.White),
            contentPadding = PaddingValues(horizontal = 24.dp),
        ) {
            Icon(icon, contentDescription = null, modifier = Modifier.size(36.dp))
            Text("  $text", style = MaterialTheme.typography.titleLarge)
        }
    }
}
