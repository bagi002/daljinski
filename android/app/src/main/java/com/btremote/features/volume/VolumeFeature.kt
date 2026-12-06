package com.btremote.features.volume

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.VolumeOff
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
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
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.btremote.App
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.RemoteIconButton
import com.btremote.ui.components.rememberActionRunner

object VolumeFeature : RemoteFeature {
    override val id = "volume"
    override val title: String get() = t("Zvuk", "Sound")
    override val icon: ImageVector = Icons.AutoMirrored.Filled.VolumeUp
    override val accent = Color(0xFF2E9E5B)
    override val requiredModule = "volume"
    private val BOOST_COLOR = Color(0xFFE08A1E)

    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val volume by VolumeStore.state.collectAsStateWithLifecycle()
        val settings = (LocalContext.current.applicationContext as App).settings
        val hwKeys by settings.hardwareVolumeKeys.collectAsStateWithLifecycle()
        var dragging by remember { mutableStateOf<Float?>(null) }

        LaunchedEffect(Unit) { runner.runNow { VolumeStore.refresh(remote) } }

        FeatureScaffold(title, onBack) { padding ->
            Column(
                Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(24.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                val v = volume
                val max = (v?.max ?: 100).toFloat()
                val shown = dragging ?: v?.level?.toFloat() ?: 0f
                val boosted = shown > 100f
                Spacer(Modifier.height(16.dp))
                Box(Modifier.size(180.dp), contentAlignment = Alignment.Center) {
                    CircularProgressIndicator(
                        progress = { (shown / max).coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxSize(),
                        strokeWidth = 12.dp,
                        color = when {
                            v?.muted == true -> MaterialTheme.colorScheme.outline
                            boosted -> BOOST_COLOR
                            else -> accent
                        },
                        trackColor = MaterialTheme.colorScheme.surfaceVariant,
                    )
                    Column(horizontalAlignment = Alignment.CenterHorizontally) {
                        Text(
                            if (v == null) "…" else "${dragging?.toInt() ?: v.level}%",
                            fontSize = 48.sp,
                            fontWeight = FontWeight.Bold,
                        )
                        if (v?.muted == true) {
                            Text(t("isključen", "muted"), color = MaterialTheme.colorScheme.error)
                        } else if (boosted) {
                            Text(t("pojačano", "boosted"), color = BOOST_COLOR)
                        }
                    }
                }
                Spacer(Modifier.height(24.dp))
                Slider(
                    value = shown.coerceAtMost(max),
                    onValueChange = { dragging = it },
                    onValueChangeFinished = {
                        val target = dragging?.toInt()
                        runner.run {
                            try {
                                if (target != null) VolumeStore.set(remote, target)
                            } finally {
                                dragging = null
                            }
                        }
                    },
                    valueRange = 0f..max,
                    enabled = v != null,
                    modifier = Modifier.fillMaxWidth(),
                )
                if (max > 100f) {
                    Text(
                        t("Pojačanje do ${max.toInt()}% je uključeno na računaru. Iznad 100% zvuk može krčati.", "Boost up to ${max.toInt()}% is enabled on the computer. Above 100% the sound may distort."),
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Spacer(Modifier.height(24.dp))
                Row(
                    Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RemoteIconButton(Icons.Filled.Remove, t("Tiše", "Quieter"), { VolumeStore.down(remote) }, size = 80.dp)
                    RemoteIconButton(
                        if (v?.muted == true) Icons.AutoMirrored.Filled.VolumeOff else Icons.AutoMirrored.Filled.VolumeUp,
                        if (v?.muted == true) t("Uključi zvuk", "Unmute") else t("Isključi zvuk", "Mute"),
                        { VolumeStore.toggleMute(remote) },
                        size = 64.dp,
                    )
                    RemoteIconButton(Icons.Filled.Add, t("Glasnije", "Louder"), { VolumeStore.up(remote) }, size = 80.dp, primary = true)
                }
                Spacer(Modifier.height(32.dp))
                ListItem(
                    headlineContent = { Text(t("Dugmad za jačinu na telefonu", "Phone volume buttons")) },
                    supportingContent = { Text(t("Dok je aplikacija otvorena, mijenjaju zvuk računara", "While the app is open, they change the computer's volume")) },
                    trailingContent = { Switch(checked = hwKeys, onCheckedChange = settings::setHardwareVolumeKeys) },
                )
            }
        }
    }
}
