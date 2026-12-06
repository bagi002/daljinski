package com.btremote.ui

import com.btremote.i18n.t
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.BluetoothDisabled
import androidx.compose.material.icons.filled.Bluetooth
import androidx.compose.material.icons.filled.Wifi
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.BugReport
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.SyncProblem
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.btremote.connection.ConnectionState
import com.btremote.features.FeatureRegistry
import com.btremote.features.FeatureSection
import com.btremote.features.RemoteFeature
import com.btremote.ui.components.SectionTitle
import androidx.compose.foundation.lazy.grid.GridItemSpan

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    state: ConnectionState,
    remote: com.btremote.connection.Remote,
    onOpenFeature: (RemoteFeature) -> Unit,
    onOpenSettings: () -> Unit,
    onReport: () -> Unit,
    onChooseDevice: () -> Unit,
    onRequestPermission: () -> Unit,
    onEnableBluetooth: () -> Unit,
    onRetry: () -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("RCLin") },
                actions = {
                    IconButton(onClick = onChooseDevice) {
                        Icon(Icons.Filled.Computer, contentDescription = t("Izaberi računar", "Choose computer"))
                    }
                    IconButton(onClick = onReport) {
                        Icon(Icons.Filled.BugReport, contentDescription = t("Prijavi grešku ili predloži", "Report a bug or suggest"))
                    }
                    IconButton(onClick = onOpenSettings) {
                        Icon(Icons.Filled.Settings, contentDescription = t("Podešavanja", "Settings"))
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            com.btremote.update.AppUpdateBanner()
            when (state) {
                is ConnectionState.Connected -> {
                    val app = androidx.compose.ui.platform.LocalContext.current.applicationContext as com.btremote.App
                    val wifiProblem by app.connection.wifiProblem.collectAsStateWithLifecycle()
                    ConnectedBanner(state, if (state.wifi) null else wifiProblem)
                    if ("update" in state.modules) com.btremote.update.PcUpdateBanner(remote)
                    if ("volume" in state.modules) {
                        com.btremote.features.volume.QuickVolumeBar(remote, Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
                    }
                    FeatureGrid(FeatureRegistry.available(state.modules), onOpenFeature)
                }
                ConnectionState.Stopped -> Status(null, t("Pokrećem…", "Starting…"), progress = true)
                ConnectionState.NeedsPermission -> Status(
                    Icons.Filled.Lock,
                    t("Aplikaciji treba dozvola za Bluetooth da bi se spojila na računar.", "The app needs Bluetooth permission to connect to the computer."),
                ) { Button(onClick = onRequestPermission) { Text(t("Dozvoli Bluetooth", "Allow Bluetooth")) } }
                ConnectionState.BluetoothOff -> Status(Icons.Filled.BluetoothDisabled, t("Bluetooth je isključen.", "Bluetooth is off.")) {
                    Button(onClick = onEnableBluetooth) { Text(t("Uključi Bluetooth", "Turn on Bluetooth")) }
                }
                ConnectionState.NoDevice -> Status(Icons.Filled.Computer, t("Izaberi računar kojim želiš upravljati.", "Choose the computer you want to control.")) {
                    Button(onClick = onChooseDevice) { Text(t("Izaberi računar", "Choose computer")) }
                }
                is ConnectionState.Connecting -> Status(
                    null,
                    if (state.attempt == 1) t("Spajam se na ${state.deviceName}…", "Connecting to ${state.deviceName}…")
                    else t("Spajam se na ${state.deviceName}… (pokušaj ${state.attempt})", "Connecting to ${state.deviceName}… (attempt ${state.attempt})"),
                    progress = true,
                )
                is ConnectionState.Waiting -> Status(
                    Icons.Filled.SyncProblem,
                    t("Nije uspjelo spajanje na ${state.deviceName}:\n${state.error}\n\nNovi pokušaj za ${state.retryInS} s.", "Could not connect to ${state.deviceName}:\n${state.error}\n\nRetrying in ${state.retryInS} s."),
                ) {
                    Button(onClick = onRetry) { Text(t("Pokušaj sada", "Try now")) }
                    OutlinedButton(onClick = onChooseDevice) { Text(t("Promijeni računar", "Change computer")) }
                }
            }
        }
    }
}

@Composable
private fun ConnectedBanner(state: ConnectionState.Connected, wifiProblem: String?) {
    Surface(
        color = MaterialTheme.colorScheme.secondaryContainer,
        shape = MaterialTheme.shapes.large,
        modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp),
    ) {
        Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(
                if (state.wifi) Icons.Filled.Wifi else Icons.Filled.Bluetooth,
                contentDescription = null,
                tint = MaterialTheme.colorScheme.primary,
            )
            Spacer(Modifier.size(12.dp))
            Column {
                Text(if (state.wifi) t("Spojeno preko Wi‑Fi-ja", "Connected over Wi‑Fi") else t("Spojeno preko Bluetooth-a", "Connected over Bluetooth"), style = MaterialTheme.typography.labelMedium)
                Text(state.hostname, style = MaterialTheme.typography.titleMedium)
                if (wifiProblem != null) {
                    Text(
                        "Wi‑Fi: $wifiProblem",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
        }
    }
}

@Composable
private fun FeatureGrid(features: List<RemoteFeature>, onOpen: (RemoteFeature) -> Unit) {
    if (features.isEmpty()) {
        Status(null, t("Računar ne nudi nijednu funkcionalnost koju ova aplikacija zna.", "The computer offers no features this app knows."))
        return
    }
    val haptic = LocalHapticFeedback.current
    val main = features.filter { it.section == FeatureSection.MAIN }
    val developer = features.filter { it.section == FeatureSection.DEVELOPER }
    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        items(main, key = { it.id }) { feature -> FeatureTile(feature, haptic, onOpen) }
        if (developer.isNotEmpty()) {
            item(key = "developer-header", span = { GridItemSpan(maxLineSpan) }) {
                SectionTitle("Developer", Modifier.padding(top = 8.dp))
            }
            items(developer, key = { it.id }) { feature -> FeatureTile(feature, haptic, onOpen) }
        }
    }
}

@Composable
private fun FeatureTile(
    feature: RemoteFeature,
    haptic: androidx.compose.ui.hapticfeedback.HapticFeedback,
    onOpen: (RemoteFeature) -> Unit,
) {
    Card(
        onClick = {
            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            onOpen(feature)
        },
        modifier = Modifier.aspectRatio(1.1f),
        shape = MaterialTheme.shapes.extraLarge,
        colors = CardDefaults.cardColors(containerColor = Color.Transparent),
    ) {
        Box(
            Modifier.fillMaxSize().background(
                Brush.linearGradient(listOf(feature.accent, feature.accent.copy(alpha = 0.65f))),
            ),
        ) {
            Icon(
                feature.icon,
                contentDescription = null,
                tint = Color.White,
                modifier = Modifier.align(Alignment.Center).size(64.dp),
            )
            Text(
                feature.title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = Color.White,
                modifier = Modifier.align(Alignment.BottomStart).padding(16.dp),
            )
        }
    }
}

@Composable
private fun Status(
    icon: androidx.compose.ui.graphics.vector.ImageVector?,
    text: String,
    progress: Boolean = false,
    actions: @Composable () -> Unit = {},
) {
    Column(
        Modifier.fillMaxSize().padding(32.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (progress) CircularProgressIndicator()
        if (icon != null) Icon(icon, contentDescription = null, modifier = Modifier.size(64.dp))
        Text(text, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
        actions()
    }
}
