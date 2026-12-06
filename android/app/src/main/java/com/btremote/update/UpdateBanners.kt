package com.btremote.update

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.btremote.App
import com.btremote.connection.Remote
import com.btremote.protocol.RemoteException
import com.btremote.protocol.bool
import com.btremote.protocol.string
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch

/** Traka „Nova verzija aplikacije“ sa dugmetom za preuzimanje. */
@Composable
fun AppUpdateBanner(modifier: Modifier = Modifier) {
    val updater = (LocalContext.current.applicationContext as App).updater
    val release by updater.available.collectAsStateWithLifecycle()
    val download by updater.download.collectAsStateWithLifecycle()
    val r = release ?: return
    Banner(
        Icons.Filled.SystemUpdate,
        "Nova verzija aplikacije: ${r.version}",
        when (val d = download) {
            AppUpdater.Download.Running -> "Preuzimam… instaler se otvara sam."
            is AppUpdater.Download.Failed -> "Nije uspjelo: ${d.message}"
            AppUpdater.Download.Idle -> null
        },
        modifier,
    ) {
        if (download == AppUpdater.Download.Running) {
            CircularProgressIndicator(Modifier.size(28.dp))
        } else {
            Button(onClick = { updater.downloadAndInstall() }) { Text("Preuzmi") }
        }
    }
}

/** Stanje ažuriranja servisa na računaru (preživi ponovno spajanje i povratak na ekran). */
private object PcUpdateStore {
    /** Rezultat update.check za trenutnu vezu. */
    val check = MutableStateFlow<Pair<String, String>?>(null) // (current, latest)
    /** Na koju verziju se računar ažurira, dok ne javi da je gotov. */
    val installing = MutableStateFlow<String?>(null)
    val message = MutableStateFlow<String?>(null)
}

/**
 * Traka „Servis na računaru je zastario“ sa dugmetom koje ga ažurira sa GitHub-a.
 * Provjera se radi pri svakoj novoj vezi; poslije ažuriranja servis se restartuje,
 * telefon se sam ponovo spoji i nova provjera potvrdi verziju.
 */
@Composable
fun PcUpdateBanner(remote: Remote, modifier: Modifier = Modifier) {
    val check by PcUpdateStore.check.collectAsStateWithLifecycle()
    val installing by PcUpdateStore.installing.collectAsStateWithLifecycle()
    val message by PcUpdateStore.message.collectAsStateWithLifecycle()
    var confirm by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(remote) {
        remote.connections.collect {
            try {
                val r = remote.call("update.check", timeoutMs = 30_000)
                val current = r.string("current") ?: return@collect
                val latest = r.string("latest") ?: return@collect
                PcUpdateStore.check.value = if (r.bool("available") == true) current to latest else null
                val target = PcUpdateStore.installing.value
                if (target != null && !isNewer(target, current)) {
                    PcUpdateStore.installing.value = null
                    PcUpdateStore.message.value = "Računar je ažuriran na $current."
                }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                // bez interneta na računaru ili stariji servis: bez trake
            }
        }
    }
    // Ako se računar ne javi sa novom verzijom za par minuta, nešto nije u redu.
    LaunchedEffect(installing) {
        val target = installing ?: return@LaunchedEffect
        delay(INSTALL_TIMEOUT_MS)
        if (PcUpdateStore.installing.value == target) {
            PcUpdateStore.installing.value = null
            PcUpdateStore.message.value = "Ažuriranje računara nije završeno. Detalji su na računaru u ~/.local/share/bt-remote/update.log"
        }
    }

    if (confirm) {
        val (current, latest) = check ?: (null to null)
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("Ažurirati računar?") },
            text = {
                Text(
                    "Servis na računaru se ažurira sa $current na $latest (preuzima se sa GitHub-a). " +
                        "Traje oko minut, a veza će se za to vrijeme prekinuti i sama vratiti.",
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirm = false
                    scope.launch {
                        try {
                            val r = remote.call("update.install", timeoutMs = 120_000)
                            PcUpdateStore.message.value = null
                            PcUpdateStore.installing.value = r.string("version") ?: latest
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            PcUpdateStore.message.value = "Nije uspjelo: ${(e as? RemoteException)?.message ?: e.message}"
                        }
                    }
                }) { Text("Ažuriraj") }
            },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("Kasnije") } },
        )
    }

    val target = installing
    val c = check
    when {
        target != null -> Banner(Icons.Filled.Computer, "Ažuriram računar na $target…", "Veza će se kratko prekinuti.", modifier) {
            CircularProgressIndicator(Modifier.size(28.dp))
        }
        c != null -> Banner(Icons.Filled.Computer, "Nova verzija servisa: ${c.second}", message ?: "Na računaru je ${c.first}.", modifier) {
            Button(onClick = { confirm = true }) { Text("Ažuriraj") }
        }
        message != null -> Banner(Icons.Filled.Computer, message!!, null, modifier) {
            TextButton(onClick = { PcUpdateStore.message.value = null }) { Text("OK") }
        }
    }
}

private const val INSTALL_TIMEOUT_MS = 4 * 60 * 1000L

@Composable
private fun Banner(
    icon: ImageVector,
    title: String,
    subtitle: String?,
    modifier: Modifier,
    action: @Composable () -> Unit,
) {
    Surface(
        color = MaterialTheme.colorScheme.tertiaryContainer,
        shape = MaterialTheme.shapes.large,
        modifier = modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
    ) {
        Row(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
            Icon(icon, contentDescription = null, tint = MaterialTheme.colorScheme.onTertiaryContainer)
            Spacer(Modifier.size(12.dp))
            Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text(title, style = MaterialTheme.typography.titleSmall, color = MaterialTheme.colorScheme.onTertiaryContainer)
                if (subtitle != null) {
                    Text(subtitle, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onTertiaryContainer)
                }
            }
            Spacer(Modifier.size(8.dp))
            action()
        }
    }
}
