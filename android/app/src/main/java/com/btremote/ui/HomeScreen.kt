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
import androidx.compose.material.icons.filled.DeveloperMode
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

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    state: ConnectionState,
    remote: com.btremote.connection.Remote,
    onOpenFeature: (RemoteFeature) -> Unit,
    onOpenDeveloper: () -> Unit,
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
                    HomeGrid(FeatureRegistry.available(state.modules), onOpenFeature, onOpenDeveloper)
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

/** Boja i ikonica pločice „Developer“ koja otvara alate za programere. */
private val DEVELOPER_ACCENT = Color(0xFF37474F)

@Composable
private fun HomeGrid(features: List<RemoteFeature>, onOpen: (RemoteFeature) -> Unit, onOpenDeveloper: () -> Unit) {
    if (features.isEmpty()) {
        Status(null, t("Računar ne nudi nijednu funkcionalnost koju ova aplikacija zna.", "The computer offers no features this app knows."))
        return
    }
    val main = features.filter { it.section == FeatureSection.MAIN }
    val hasDeveloper = features.any { it.section == FeatureSection.DEVELOPER }
    FeatureGrid(main, onOpen) {
        if (hasDeveloper) {
            item(key = "developer") {
                Tile("Developer", Icons.Filled.DeveloperMode, DEVELOPER_ACCENT, onOpenDeveloper)
            }
        }
    }
}

/** Mreža pločica (početni ekran i Developer); [extra] dodaje pločice na kraj. */
@Composable
fun FeatureGrid(
    features: List<RemoteFeature>,
    onOpen: (RemoteFeature) -> Unit,
    modifier: Modifier = Modifier,
    extra: androidx.compose.foundation.lazy.grid.LazyGridScope.() -> Unit = {},
) {
    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
        modifier = modifier,
    ) {
        items(features, key = { it.id }) { feature -> Tile(feature.title, feature.icon, feature.accent) { onOpen(feature) } }
        extra()
    }
}

/** Ekran „Developer“: alati za programere (terminal, projekti...) u istoj mreži pločica. */
@Composable
fun DeveloperScreen(state: ConnectionState, onOpen: (RemoteFeature) -> Unit, onBack: () -> Unit) {
    com.btremote.ui.components.FeatureScaffold(title = "Developer", onBack = onBack) { padding ->
        val modules = (state as? ConnectionState.Connected)?.modules
        val tools = modules?.let { FeatureRegistry.available(it).filter { f -> f.section == FeatureSection.DEVELOPER } }.orEmpty()
        if (tools.isEmpty()) {
            Box(Modifier.fillMaxSize().padding(padding)) {
                Status(null, if (modules == null) t("Nisi spojen na računar", "Not connected to the computer") else t("Računar ne nudi alate za programere.", "The computer offers no developer tools."))
            }
        } else {
            FeatureGrid(tools, onOpen, Modifier.padding(padding))
        }
    }
}

@Composable
private fun Tile(
    title: String,
    icon: androidx.compose.ui.graphics.vector.ImageVector,
    accent: Color,
    onClick: () -> Unit,
) {
    val haptic = LocalHapticFeedback.current
    Card(
        onClick = {
            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            onClick()
        },
        modifier = Modifier.aspectRatio(1.1f),
        shape = MaterialTheme.shapes.extraLarge,
        colors = CardDefaults.cardColors(containerColor = Color.Transparent),
    ) {
        Box(
            Modifier.fillMaxSize().background(
                Brush.linearGradient(listOf(accent, accent.copy(alpha = 0.65f))),
            ),
        ) {
            Icon(
                icon,
                contentDescription = null,
                tint = Color.White,
                modifier = Modifier.align(Alignment.Center).size(64.dp),
            )
            Text(
                title,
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
