package com.btremote.ui

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.RadioButtonChecked
import androidx.compose.material.icons.filled.SettingsBluetooth
import androidx.compose.material3.AssistChip
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.btremote.connection.PairedDevice
import com.btremote.ui.components.FeatureScaffold

@Composable
fun ConnectScreen(
    devices: List<PairedDevice>,
    selectedAddress: String?,
    onSelect: (PairedDevice) -> Unit,
    onOpenBluetoothSettings: () -> Unit,
    onBack: () -> Unit,
) {
    FeatureScaffold("Izaberi računar", onBack) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (devices.isEmpty()) {
                item { Text("Nema uparenih Bluetooth uređaja.", style = MaterialTheme.typography.bodyLarge) }
            }
            items(devices, key = { it.address }) { d ->
                Card(onClick = { onSelect(d) }) {
                    ListItem(
                        colors = ListItemDefaults.colors(containerColor = Color.Transparent),
                        leadingContent = {
                            Icon(
                                if (d.address == selectedAddress) Icons.Filled.RadioButtonChecked else Icons.Filled.Computer,
                                contentDescription = null,
                            )
                        },
                        headlineContent = { Text(d.name) },
                        supportingContent = { Text(d.address) },
                        trailingContent = if (d.hasRemoteService) {
                            { AssistChip(onClick = { onSelect(d) }, label = { Text("daljinski") }) }
                        } else {
                            null
                        },
                    )
                }
            }
            item {
                Column(Modifier.padding(top = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Računar nije na listi?", style = MaterialTheme.typography.titleMedium)
                    Text(
                        "1. Na računaru mora raditi bt-remote servis.\n" +
                            "2. Upari telefon sa računarom u Bluetooth podešavanjima telefona " +
                            "(na računaru: bt-remote-pair --add-to-config).\n" +
                            "3. Vrati se ovdje i izaberi računar.",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    OutlinedButton(onClick = onOpenBluetoothSettings) {
                        Icon(Icons.Filled.SettingsBluetooth, contentDescription = null)
                        Text("  Bluetooth podešavanja")
                    }
                }
            }
        }
    }
}
