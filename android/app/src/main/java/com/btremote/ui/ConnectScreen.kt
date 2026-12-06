package com.btremote.ui

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.ExpandLess
import androidx.compose.material.icons.filled.ExpandMore
import androidx.compose.material.icons.filled.RadioButtonChecked
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.SettingsBluetooth
import androidx.compose.material3.Card
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import com.btremote.connection.PairedDevice
import com.btremote.ui.components.FeatureScaffold

/**
 * Izbor računara: mogu se izabrati samo upareni uređaji na kojima radi daljinski servis.
 * Ostali upareni uređaji (zvučnici, telefoni…) su sakriveni ispod, bez mogućnosti izbora.
 */
@Composable
fun ConnectScreen(
    devices: List<PairedDevice>,
    selectedAddress: String?,
    onSelect: (PairedDevice) -> Unit,
    onRefresh: () -> Unit,
    onOpenBluetoothSettings: () -> Unit,
    onBack: () -> Unit,
) {
    val computers = devices.filter { it.hasRemoteService }
    val others = devices.filterNot { it.hasRemoteService }
    var showOthers by rememberSaveable { mutableStateOf(false) }

    FeatureScaffold(t("Izaberi računar", "Choose computer"), onBack, actions = {
        IconButton(onClick = onRefresh) { Icon(Icons.Filled.Refresh, contentDescription = t("Osvježi", "Refresh")) }
    }) { padding ->
        LazyColumn(
            Modifier.fillMaxSize().padding(padding),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (computers.isEmpty()) {
                item {
                    Text(
                        t("Nijedan upareni računar nema pokrenut daljinski.", "No paired computer is running Daljinski."),
                        style = MaterialTheme.typography.bodyLarge,
                        modifier = Modifier.padding(vertical = 8.dp),
                    )
                }
            }
            items(computers, key = { it.address }) { d ->
                Card(onClick = { onSelect(d) }) {
                    DeviceRow(d, selected = d.address == selectedAddress)
                }
            }
            if (others.isNotEmpty()) {
                item {
                    TextButton(onClick = { showOthers = !showOthers }) {
                        Icon(if (showOthers) Icons.Filled.ExpandLess else Icons.Filled.ExpandMore, contentDescription = null)
                        Text(t("  Ostali upareni uređaji (${others.size}): bez daljinskog", "  Other paired devices (${others.size}): without Daljinski"))
                    }
                }
                if (showOthers) {
                    items(others, key = { it.address }) { d ->
                        Card(Modifier.alpha(0.45f)) { DeviceRow(d, selected = false) }
                    }
                }
            }
            item {
                Column(Modifier.padding(top = 16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(t("Računar nije na listi?", "Computer not listed?"), style = MaterialTheme.typography.titleMedium)
                    Text(
                        t(
                            "1. Na računaru mora raditi daljinski (bt-remote servis).\n" +
                                "2. Upari telefon sa računarom u Bluetooth podešavanjima telefona " +
                                "(na računaru: bt-remote-pair --add-to-config).\n" +
                                "3. Vrati se ovdje i pritisni Osvježi.",
                            "1. The computer must be running Daljinski (the bt-remote service).\n" +
                                "2. Pair the phone with the computer in the phone's Bluetooth settings " +
                                "(on the computer: bt-remote-pair --add-to-config).\n" +
                                "3. Come back here and tap Refresh.",
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedButton(onClick = onRefresh) {
                            Icon(Icons.Filled.Refresh, contentDescription = null)
                            Text("  " + t("Osvježi", "Refresh"))
                        }
                        OutlinedButton(onClick = onOpenBluetoothSettings) {
                            Icon(Icons.Filled.SettingsBluetooth, contentDescription = null)
                            Text("  Bluetooth")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun DeviceRow(d: PairedDevice, selected: Boolean) {
    ListItem(
        colors = ListItemDefaults.colors(containerColor = Color.Transparent),
        leadingContent = {
            Icon(if (selected) Icons.Filled.RadioButtonChecked else Icons.Filled.Computer, contentDescription = null)
        },
        headlineContent = { Text(d.name) },
        supportingContent = { Text(if (selected) t("Izabran", "Selected") else d.address) },
    )
}
