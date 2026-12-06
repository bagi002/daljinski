package com.btremote.features.volume

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.VolumeOff
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.btremote.connection.Remote
import com.btremote.ui.components.RemoteIconButton
import com.btremote.ui.components.rememberActionRunner

/** Brze kontrole zvuka na početnom ekranu: − / mute / + i trenutni nivo. */
@Composable
fun QuickVolumeBar(remote: Remote, modifier: Modifier = Modifier) {
    val runner = rememberActionRunner()
    val volume by VolumeStore.state.collectAsStateWithLifecycle()
    LaunchedEffect(Unit) { runner.runNow { VolumeStore.refresh(remote) } }

    Surface(color = MaterialTheme.colorScheme.surfaceContainerHigh, shape = MaterialTheme.shapes.extraLarge, modifier = modifier) {
        Row(
            Modifier.fillMaxWidth().padding(12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            RemoteIconButton(Icons.Filled.Remove, t("Tiše", "Quieter"), { VolumeStore.down(remote) }, size = 52.dp)
            Column(Modifier.weight(1f)) {
                val v = volume
                Text(
                    when {
                        v == null -> t("Zvuk", "Sound")
                        v.muted -> t("Zvuk isključen (${v.level}%)", "Muted (${v.level}%)")
                        else -> t("Zvuk ${v.level}%", "Sound ${v.level}%")
                    },
                    style = MaterialTheme.typography.labelLarge,
                )
                LinearProgressIndicator(
                    progress = { ((v?.level ?: 0) / (v?.max ?: 100).toFloat()).coerceIn(0f, 1f) },
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                    color = if (v?.muted == true) MaterialTheme.colorScheme.outline else VolumeFeature.accent,
                )
            }
            RemoteIconButton(
                if (volume?.muted == true) Icons.AutoMirrored.Filled.VolumeOff else Icons.AutoMirrored.Filled.VolumeUp,
                t("Isključi/uključi zvuk", "Mute/unmute"),
                { VolumeStore.toggleMute(remote) },
                size = 44.dp,
            )
            RemoteIconButton(Icons.Filled.Add, t("Glasnije", "Louder"), { VolumeStore.up(remote) }, size = 52.dp, primary = true)
        }
    }
}
