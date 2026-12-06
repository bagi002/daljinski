package com.btremote.features.youtube

import com.btremote.i18n.t
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Fullscreen
import androidx.compose.material.icons.filled.FullscreenExit
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Pause
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Replay10
import androidx.compose.material.icons.filled.Replay30
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.SmartDisplay
import androidx.compose.material.icons.filled.HighQuality
import androidx.compose.material.icons.filled.SkipNext
import androidx.compose.material.icons.filled.Forward10
import androidx.compose.material.icons.filled.Forward30
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Slider
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import coil.compose.AsyncImage
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.protocol.RemoteException
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.RemoteButton
import com.btremote.ui.components.RemoteIconButton
import com.btremote.ui.components.rememberActionRunner
import com.btremote.ui.formatTime
import kotlinx.coroutines.launch

object YoutubeFeature : RemoteFeature {
    override val id = "youtube"
    override val title = "YouTube"
    override val icon: ImageVector = Icons.Filled.SmartDisplay
    override val accent = Color(0xFFE53935)
    override val requiredModule = "youtube"

    private const val SLOW_MS = 25_000L // pretraga i puštanje (pokretanje Chrome-a, reklame)

    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val scope = rememberCoroutineScope()
        val keyboard = LocalSoftwareKeyboardController.current
        val query by YoutubeStore.query.collectAsStateWithLifecycle()
        val results by YoutubeStore.results.collectAsStateWithLifecycle()
        val player by YoutubeStore.player.collectAsStateWithLifecycle()
        val searched by YoutubeStore.searched.collectAsStateWithLifecycle()
        val corrected by YoutubeStore.correctedQuery.collectAsStateWithLifecycle()
        var searching by remember { mutableStateOf(false) }
        var loadingId by remember { mutableStateOf<String?>(null) }

        // Pri ulasku: ako ništa ne svira, otvori YouTube preko cijelog ekrana računara.
        LaunchedEffect(Unit) {
            runner.runNow {
                YoutubeStore.updatePlayer(remote.call("youtube.state"))
                if (YoutubeStore.player.value == null && YoutubeStore.results.value.isEmpty()) {
                    remote.call("youtube.open", timeoutMs = SLOW_MS)
                }
            }
        }
        // Stanje plejera stiže sa PC-a svake sekunde.
        LaunchedEffect(remote) {
            remote.events.collect { if (it.name == "youtube.state") YoutubeStore.updatePlayer(it.data) }
        }

        // Nalijepljen YouTube link: pusti taj video odmah (i premotaj na ?t= ako ga ima).
        fun playLink(link: YtLink) {
            if (loadingId != null) return
            keyboard?.hide()
            YoutubeStore.query.value = ""
            loadingId = link.id
            scope.launch {
                runner.runNow {
                    val start = link.startS
                    if (start == null) {
                        YoutubeStore.updatePlayer(remote.call("youtube.play", jsonArgs("id" to link.id), SLOW_MS))
                    } else {
                        try {
                            // Početak ide uz play, pa ga YouTube primijeni i poslije reklame.
                            YoutubeStore.updatePlayer(
                                remote.call("youtube.play", jsonArgs("id" to link.id, "start_s" to start), SLOW_MS),
                            )
                        } catch (e: RemoteException) {
                            if (e.code != "bad_args") throw e
                            // stariji PC servis bez start_s
                            YoutubeStore.updatePlayer(remote.call("youtube.play", jsonArgs("id" to link.id), SLOW_MS))
                            YoutubeStore.updatePlayer(remote.call("youtube.seek_to", jsonArgs("position_s" to start)))
                        }
                    }
                }
                loadingId = null
            }
        }

        fun search() {
            val q = query.trim()
            parseYoutubeLink(q)?.let { playLink(it); return }
            if (q.isEmpty() || searching) return
            keyboard?.hide()
            searching = true
            scope.launch {
                runner.runNow {
                    val data = remote.call("youtube.search", jsonArgs("query" to q, "limit" to 20), SLOW_MS)
                    YoutubeStore.results.value = YoutubeStore.parseResults(data)
                    YoutubeStore.correctedQuery.value = data.string("corrected_query")
                    YoutubeStore.searched.value = q
                }
                searching = false
            }
        }

        fun play(r: YtResult) {
            if (loadingId != null) return
            loadingId = r.id
            scope.launch {
                runner.runNow { YoutubeStore.updatePlayer(remote.call("youtube.play", jsonArgs("id" to r.id), SLOW_MS)) }
                loadingId = null
            }
        }

        val closeYoutube: () -> Unit = {
            runner.run {
                remote.call("youtube.close")
                YoutubeStore.player.value = null
            }
        }

        FeatureScaffold(
            title,
            onBack,
            actions = {
                TextButton(onClick = closeYoutube) {
                    Icon(Icons.Filled.Close, contentDescription = null)
                    Text(" " + t("Zatvori", "Close"))
                }
            },
        ) { padding ->
            Column(Modifier.fillMaxSize().padding(padding)) {
                GoogleAccountBar(remote)
                OutlinedTextField(
                    value = query,
                    onValueChange = { new ->
                        val link = parseYoutubeLink(new)
                        // Link koji je upravo nalijepljen (ne onaj koji se kuca slovo po slovo).
                        if (link != null && new.length - query.length > 1) playLink(link) else YoutubeStore.query.value = new
                    },
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
                    placeholder = { Text(t("Pretraži YouTube ili nalijepi link", "Search YouTube or paste a link")) },
                    singleLine = true,
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    trailingIcon = {
                        when {
                            searching || loadingId != null -> CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp)
                            query.isNotEmpty() -> IconButton(onClick = { YoutubeStore.query.value = "" }) {
                                Icon(Icons.Filled.Close, contentDescription = t("Obriši", "Clear"))
                            }
                        }
                    },
                    shape = MaterialTheme.shapes.extraLarge,
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { search() }),
                )
                Box(Modifier.weight(1f)) {
                    if (results.isEmpty()) {
                        EmptyState(searching, searched, onHome = { runner.run { remote.call("youtube.open", timeoutMs = SLOW_MS) } })
                    } else {
                        LazyColumn(contentPadding = PaddingValues(vertical = 8.dp)) {
                            corrected?.let { c ->
                                item(key = "corrected") {
                                    Text(
                                        t("Rezultati za: $c", "Results for: $c"),
                                        style = MaterialTheme.typography.bodyMedium,
                                        color = MaterialTheme.colorScheme.primary,
                                        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                                    )
                                }
                            }
                            items(results, key = { it.id }) { r ->
                                ResultRow(r, loading = loadingId == r.id, playing = player?.videoId == r.id) { play(r) }
                            }
                        }
                    }
                }
                player?.let { PlayerPanel(it, remote) }
            }
        }
    }

    @Composable
    private fun EmptyState(searching: Boolean, searched: String?, onHome: () -> Unit) {
        Column(
            Modifier.fillMaxSize().padding(32.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp, Alignment.CenterVertically),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            if (searching) {
                CircularProgressIndicator()
                Text(t("Tražim…", "Searching…"))
            } else {
                Icon(icon, contentDescription = null, tint = accent, modifier = Modifier.size(72.dp))
                Text(
                    if (searched != null) t("Nema rezultata za „$searched“.\nProvjeri kako je napisano ili probaj drugi upit.", "No results for “$searched”.\nCheck the spelling or try another search.")
                    else t("Upiši šta želiš gledati.\nRezultati se prikažu ovdje i na računaru.", "Type what you want to watch.\nResults show here and on the computer."),
                    style = MaterialTheme.typography.bodyLarge,
                    textAlign = androidx.compose.ui.text.style.TextAlign.Center,
                )
                com.btremote.ui.components.RemoteButton(t("YouTube početna", "YouTube home"), { onHome() }, icon = Icons.Filled.Home, tonal = true)
            }
        }
    }

    @Composable
    private fun ResultRow(r: YtResult, loading: Boolean, playing: Boolean, onClick: () -> Unit) {
        Row(
            Modifier.fillMaxWidth().clickable(onClick = onClick)
                .background(if (playing) MaterialTheme.colorScheme.secondaryContainer else Color.Transparent)
                .padding(horizontal = 16.dp, vertical = 8.dp),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(Modifier.width(150.dp).aspectRatio(16f / 9f).clip(MaterialTheme.shapes.medium)) {
                AsyncImage(
                    model = r.thumbnail,
                    contentDescription = null,
                    contentScale = ContentScale.Crop,
                    modifier = Modifier.fillMaxSize().background(MaterialTheme.colorScheme.surfaceVariant),
                )
                val badge = if (r.live) t("UŽIVO", "LIVE") else r.durationS?.let { formatTime(it.toDouble()) }
                if (badge != null) {
                    Text(
                        badge,
                        color = Color.White,
                        style = MaterialTheme.typography.labelSmall,
                        modifier = Modifier.align(Alignment.BottomEnd).padding(4.dp)
                            .background(if (r.live) accent else Color(0xCC000000), MaterialTheme.shapes.extraSmall)
                            .padding(horizontal = 4.dp, vertical = 1.dp),
                    )
                }
                if (loading) {
                    Box(Modifier.fillMaxSize().background(Color(0x88000000)), contentAlignment = Alignment.Center) {
                        CircularProgressIndicator(color = Color.White)
                    }
                }
            }
            Column(Modifier.weight(1f)) {
                Text(r.title, style = MaterialTheme.typography.titleSmall, maxLines = 3, overflow = TextOverflow.Ellipsis)
                Text(
                    r.channel,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(top = 4.dp),
                )
            }
        }
    }

    @Composable
    private fun PlayerPanel(p: YtPlayer, remote: Remote) {
        val runner = rememberActionRunner()
        var dragging by remember { mutableStateOf<Float?>(null) }
        var qualities by remember { mutableStateOf<YtQualities?>(null) }
        val duration = p.durationS?.toFloat()?.takeIf { it > 0f }

        suspend fun control(action: String, vararg args: Pair<String, Any?>, timeoutMs: Long = 8_000L) {
            YoutubeStore.updatePlayer(remote.call("youtube.$action", jsonArgs(*args), timeoutMs))
        }

        Surface(
            color = MaterialTheme.colorScheme.surfaceContainerHigh,
            shape = MaterialTheme.shapes.extraLarge.copy(
                bottomStart = androidx.compose.foundation.shape.CornerSize(0),
                bottomEnd = androidx.compose.foundation.shape.CornerSize(0),
            ),
            tonalElevation = 3.dp,
        ) {
            Column(Modifier.fillMaxWidth().navigationBarsPadding().padding(horizontal = 16.dp, vertical = 12.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    if (p.ad) {
                        Text(
                            t("REKLAMA", "AD"),
                            color = Color.Black,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier.padding(end = 8.dp).background(Color(0xFFFFC107), MaterialTheme.shapes.extraSmall)
                                .padding(horizontal = 6.dp, vertical = 2.dp),
                        )
                    }
                    Text(p.title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                }
                if (p.ad) {
                    RemoteButton(
                        t("Preskoči reklamu", "Skip ad"),
                        { control("skip_ad") },
                        modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                        icon = Icons.Filled.SkipNext,
                        allowRepeat = false,
                    )
                }
                if (duration != null) {
                    Slider(
                        value = (dragging ?: p.positionS.toFloat()).coerceIn(0f, duration),
                        onValueChange = { dragging = it },
                        onValueChangeFinished = {
                            val target = dragging
                            runner.run {
                                try {
                                    if (target != null) control("seek_to", "position_s" to target.toDouble())
                                } finally {
                                    dragging = null
                                }
                            }
                        },
                        valueRange = 0f..duration,
                        enabled = !p.ad,
                    )
                } else {
                    LinearProgressIndicator(Modifier.fillMaxWidth().padding(vertical = 18.dp))
                }
                Row {
                    Text(formatTime(dragging?.toDouble() ?: p.positionS), style = MaterialTheme.typography.labelMedium)
                    Box(Modifier.weight(1f))
                    Text(formatTime(p.durationS), style = MaterialTheme.typography.labelMedium)
                }
                Row(
                    Modifier.fillMaxWidth().padding(top = 8.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RemoteIconButton(Icons.Filled.Replay30, t("Nazad 30 s", "Back 30 s"), { control("seek", "delta_s" to -30) }, size = 48.dp, enabled = !p.ad)
                    RemoteIconButton(Icons.Filled.Replay10, t("Nazad 10 s", "Back 10 s"), { control("seek", "delta_s" to -10) }, size = 56.dp, enabled = !p.ad)
                    RemoteIconButton(
                        if (p.paused || p.ended) Icons.Filled.PlayArrow else Icons.Filled.Pause,
                        if (p.paused) t("Pusti", "Play") else t("Pauza", "Pause"),
                        { control("toggle_pause") },
                        size = 76.dp,
                        primary = true,
                    )
                    RemoteIconButton(Icons.Filled.Forward10, t("Naprijed 10 s", "Forward 10 s"), { control("seek", "delta_s" to 10) }, size = 56.dp, enabled = !p.ad)
                    RemoteIconButton(Icons.Filled.Forward30, t("Naprijed 30 s", "Forward 30 s"), { control("seek", "delta_s" to 30) }, size = 48.dp, enabled = !p.ad)
                }
                Row(
                    Modifier.fillMaxWidth().padding(top = 4.dp),
                    horizontalArrangement = Arrangement.SpaceEvenly,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    IconButton(onClick = { runner.run { control("fullscreen", "on" to !p.fullscreen) } }) {
                        Icon(
                            if (p.fullscreen) Icons.Filled.FullscreenExit else Icons.Filled.Fullscreen,
                            contentDescription = if (p.fullscreen) t("Izađi iz punog ekrana", "Exit full screen") else t("Preko cijelog ekrana", "Full screen"),
                        )
                    }
                    TextButton(onClick = {
                        runner.run { qualities = YoutubeStore.parseQualities(remote.call("youtube.quality")) }
                    }) {
                        Icon(Icons.Filled.HighQuality, contentDescription = null)
                        Text(" ${p.quality ?: t("Kvalitet", "Quality")}")
                    }
                    RemoteButton(
                        t("Sljedeći", "Next"),
                        { control("next", timeoutMs = SLOW_MS) },
                        icon = Icons.Filled.SkipNext,
                        tonal = true,
                        allowRepeat = false,
                    )
                }
            }
        }

        qualities?.let { q ->
            QualityDialog(
                q,
                onPick = { id ->
                    qualities = null
                    runner.run {
                        remote.call("youtube.set_quality", jsonArgs("quality" to id))
                        YoutubeStore.updatePlayer(remote.call("youtube.state"))
                    }
                },
                onDismiss = { qualities = null },
            )
        }
    }

    @Composable
    private fun QualityDialog(q: YtQualities, onPick: (String) -> Unit, onDismiss: () -> Unit) {
        val options = listOf(YtQuality("auto", t("Automatski", "Auto") + (q.currentLabel?.let { " ($it)" } ?: ""))) + q.available
        AlertDialog(
            onDismissRequest = onDismiss,
            title = { Text(t("Kvalitet videa", "Video quality")) },
            text = {
                Column {
                    options.forEach { o ->
                        Row(
                            Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).clickable { onPick(o.id) }
                                .padding(vertical = 2.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            RadioButton(selected = q.preferred == o.id, onClick = { onPick(o.id) })
                            Text(o.label, style = MaterialTheme.typography.bodyLarge)
                        }
                    }
                }
            },
            confirmButton = { TextButton(onClick = onDismiss) { Text(t("Zatvori", "Close")) } },
        )
    }
}
