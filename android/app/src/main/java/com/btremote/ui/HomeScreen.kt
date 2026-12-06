package com.btremote.ui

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
import androidx.compose.material.icons.filled.Lock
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
import com.btremote.features.RemoteFeature

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(
    state: ConnectionState,
    remote: com.btremote.connection.Remote,
    onOpenFeature: (RemoteFeature) -> Unit,
    onChooseDevice: () -> Unit,
    onRequestPermission: () -> Unit,
    onEnableBluetooth: () -> Unit,
    onRetry: () -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("Daljinski") },
                actions = {
                    IconButton(onClick = onChooseDevice) {
                        Icon(Icons.Filled.Computer, contentDescription = "Izaberi računar")
                    }
                },
            )
        },
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            com.btremote.update.AppUpdateBanner()
            when (state) {
                is ConnectionState.Connected -> {
                    ConnectedBanner(state)
                    if ("update" in state.modules) com.btremote.update.PcUpdateBanner(remote)
                    if ("volume" in state.modules) {
                        com.btremote.features.volume.QuickVolumeBar(remote, Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
                    }
                    FeatureGrid(FeatureRegistry.available(state.modules), onOpenFeature)
                }
                ConnectionState.Stopped -> Status(null, "Pokrećem…", progress = true)
                ConnectionState.NeedsPermission -> Status(
                    Icons.Filled.Lock,
                    "Aplikaciji treba dozvola za Bluetooth da bi se spojila na računar.",
                ) { Button(onClick = onRequestPermission) { Text("Dozvoli Bluetooth") } }
                ConnectionState.BluetoothOff -> Status(Icons.Filled.BluetoothDisabled, "Bluetooth je isključen.") {
                    Button(onClick = onEnableBluetooth) { Text("Uključi Bluetooth") }
                }
                ConnectionState.NoDevice -> Status(Icons.Filled.Computer, "Izaberi računar kojim želiš upravljati.") {
                    Button(onClick = onChooseDevice) { Text("Izaberi računar") }
                }
                is ConnectionState.Connecting -> Status(
                    null,
                    if (state.attempt == 1) "Spajam se na ${state.deviceName}…"
                    else "Spajam se na ${state.deviceName}… (pokušaj ${state.attempt})",
                    progress = true,
                )
                is ConnectionState.Waiting -> Status(
                    Icons.Filled.SyncProblem,
                    "Nije uspjelo spajanje na ${state.deviceName}:\n${state.error}\n\nNovi pokušaj za ${state.retryInS} s.",
                ) {
                    Button(onClick = onRetry) { Text("Pokušaj sada") }
                    OutlinedButton(onClick = onChooseDevice) { Text("Promijeni računar") }
                }
            }
        }
    }
}

@Composable
private fun ConnectedBanner(state: ConnectionState.Connected) {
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
                Text(if (state.wifi) "Spojeno preko Wi‑Fi-ja" else "Spojeno preko Bluetooth-a", style = MaterialTheme.typography.labelMedium)
                Text(state.hostname, style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

@Composable
private fun FeatureGrid(features: List<RemoteFeature>, onOpen: (RemoteFeature) -> Unit) {
    if (features.isEmpty()) {
        Status(null, "Računar ne nudi nijednu funkcionalnost koju ova aplikacija zna.")
        return
    }
    val haptic = LocalHapticFeedback.current
    LazyVerticalGrid(
        columns = GridCells.Fixed(2),
        contentPadding = PaddingValues(16.dp),
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        items(features, key = { it.id }) { feature ->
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
