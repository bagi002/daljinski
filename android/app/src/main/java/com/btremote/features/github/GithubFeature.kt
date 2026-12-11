package com.btremote.features.github

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountTree
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Code
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.OpenInBrowser
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Card
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.features.FeatureSection
import com.btremote.features.RemoteFeature
import com.btremote.i18n.t
import com.btremote.protocol.bool
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.RemoteButton
import com.btremote.ui.components.SectionTitle
import com.btremote.ui.components.rememberActionRunner
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

data class Repo(
    val fullName: String,
    val description: String,
    val stars: Int,
    val language: String,
    val private: Boolean,
)

data class CloneJob(
    val id: String,
    val repo: String,
    val path: String,
    val state: String,
    val progress: String,
    val percent: Int?,
    val error: String,
)

fun cloneJob(o: JsonObject) = CloneJob(
    id = o.string("id").orEmpty(),
    repo = o.string("repo").orEmpty(),
    path = o.string("path").orEmpty(),
    state = o.string("state").orEmpty(),
    progress = o.string("progress").orEmpty(),
    percent = o.int("percent"),
    error = o.string("error").orEmpty(),
)

private fun repo(o: JsonObject) = Repo(
    o.string("full_name").orEmpty(),
    o.string("description").orEmpty(),
    o.int("stars") ?: 0,
    o.string("language").orEmpty(),
    o.bool("private") == true,
)

/** Upisano je ime repozitorija (vlasnik/repo) ili njegova adresa, a ne riječi za pretragu. */
fun looksLikeRepo(text: String): Boolean {
    val s = text.trim()
    if (s.isEmpty() || s.contains(' ')) return false
    if (s.startsWith("https://") || s.startsWith("git@") || s.startsWith("github.com/")) return true
    return Regex("^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$").matches(s)
}

/** Kratko: 1234 -> 1.2k */
fun shortCount(n: Int): String = if (n >= 1000) "%.1fk".format(java.util.Locale.ROOT, n / 1000.0).replace(".0k", "k") else n.toString()

/**
 * GitHub: otvaranje GitHub-a u pregledaču na računaru, pretraga repozitorija i kloniranje
 * na radnu površinu računara (pa se otvori u VS Code-u ili u Projektima).
 */
object GithubFeature : RemoteFeature {
    override val id = "github"
    override val title = "GitHub"
    override val icon: ImageVector = Icons.Filled.AccountTree
    override val accent = Color(0xFF24292F)
    override val requiredModule = "github"
    override val section = FeatureSection.DEVELOPER

    private const val SLOW_MS = 30_000L

    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val keyboard = LocalSoftwareKeyboardController.current
        var query by rememberSaveable { mutableStateOf("") }
        var results by remember { mutableStateOf<List<Repo>?>(null) }
        var resultsTitle by remember { mutableStateOf("") }
        var searching by remember { mutableStateOf(false) }
        var confirm by remember { mutableStateOf<String?>(null) }
        var desktop by remember { mutableStateOf("") }
        val jobs = remember { mutableStateListOf<CloneJob>() }

        fun upsert(job: CloneJob) {
            val i = jobs.indexOfFirst { it.id == job.id }
            if (i >= 0) jobs[i] = job else jobs.add(0, job)
        }

        LaunchedEffect(remote) {
            remote.connections.collect {
                runner.runNow {
                    val r = remote.call("github.clones")
                    desktop = r.string("desktop").orEmpty()
                    jobs.clear()
                    (r["clones"] as? JsonArray)?.mapNotNull { it as? JsonObject }?.reversed()?.forEach { jobs.add(cloneJob(it)) }
                }
            }
        }
        LaunchedEffect(remote) {
            remote.events.collect { ev -> if (ev.name == "github.clone") upsert(cloneJob(ev.data)) }
        }

        fun load(title: String, action: String, args: JsonObject = jsonArgs()) {
            keyboard?.hide()
            searching = true
            runner.run {
                try {
                    val r = remote.call(action, args, SLOW_MS)
                    results = (r["repos"] as? JsonArray)?.mapNotNull { it as? JsonObject }?.map { repo(it) }.orEmpty()
                    resultsTitle = title
                } finally {
                    searching = false
                }
            }
        }

        fun submit() {
            val q = query.trim()
            when {
                q.isEmpty() -> return
                looksLikeRepo(q) -> confirm = q
                else -> load(t("Rezultati za „$q“", "Results for “$q”"), "github.search", jsonArgs("query" to q))
            }
        }

        confirm?.let { name ->
            AlertDialog(
                onDismissRequest = { confirm = null },
                title = { Text(t("Klonirati repozitorij?", "Clone the repository?")) },
                text = {
                    Text(
                        t("$name se klonira na radnu površinu računara", "$name is cloned to the computer's desktop") +
                            if (desktop.isNotBlank()) " ($desktop)." else ".",
                    )
                },
                confirmButton = {
                    TextButton(onClick = {
                        confirm = null
                        keyboard?.hide()
                        runner.run { upsert(cloneJob(remote.call("github.clone", jsonArgs("repo" to name)))) }
                    }) { Text(t("Kloniraj", "Clone")) }
                },
                dismissButton = { TextButton(onClick = { confirm = null }) { Text(t("Odustani", "Cancel")) } },
            )
        }

        FeatureScaffold(title, onBack) { padding ->
            LazyColumn(
                Modifier.fillMaxSize().padding(padding).imePadding(),
                contentPadding = PaddingValues(horizontal = 20.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                item {
                    RemoteButton(
                        t("Otvori GitHub na računaru", "Open GitHub on the computer"),
                        { remote.call("github.open", timeoutMs = SLOW_MS) },
                        icon = Icons.Filled.OpenInBrowser,
                        allowRepeat = false,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
                item { SectionTitle(t("Kloniraj na radnu površinu", "Clone to the desktop")) }
                item {
                    OutlinedTextField(
                        value = query,
                        onValueChange = { query = it },
                        modifier = Modifier.fillMaxWidth(),
                        placeholder = { Text(t("vlasnik/repozitorij, link ili pretraga", "owner/repo, link or search")) },
                        singleLine = true,
                        leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                        trailingIcon = {
                            if (query.isNotEmpty()) {
                                IconButton(onClick = { query = "" }) { Icon(Icons.Filled.Close, contentDescription = t("Obriši", "Clear")) }
                            }
                        },
                        keyboardOptions = KeyboardOptions(imeAction = ImeAction.Go),
                        keyboardActions = KeyboardActions(onGo = { submit() }),
                    )
                }
                item {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.fillMaxWidth()) {
                        if (looksLikeRepo(query)) {
                            FilledTonalButton(onClick = { submit() }, modifier = Modifier.weight(1f)) {
                                Icon(Icons.Filled.Download, contentDescription = null)
                                Spacer(Modifier.size(8.dp))
                                Text(t("Kloniraj", "Clone"))
                            }
                        } else {
                            FilledTonalButton(onClick = { submit() }, enabled = query.isNotBlank(), modifier = Modifier.weight(1f)) {
                                Icon(Icons.Filled.Search, contentDescription = null)
                                Spacer(Modifier.size(8.dp))
                                Text(t("Traži", "Search"))
                            }
                        }
                        OutlinedButton(onClick = { load(t("Moji repozitoriji", "My repositories"), "github.mine") }, modifier = Modifier.weight(1f)) {
                            Icon(Icons.Filled.Person, contentDescription = null)
                            Spacer(Modifier.size(8.dp))
                            Text(t("Moji", "Mine"))
                        }
                    }
                }

                if (jobs.isNotEmpty()) {
                    item { SectionTitle(t("Kloniranje", "Cloning")) }
                    items(jobs, key = { "job-" + it.id }) { job -> JobCard(job, remote, runner) }
                }

                if (searching) {
                    item { LinearProgressIndicator(Modifier.fillMaxWidth()) }
                }
                results?.let { list ->
                    item { SectionTitle(resultsTitle) }
                    if (list.isEmpty()) {
                        item { Text(t("Ništa nije pronađeno.", "Nothing found."), color = MaterialTheme.colorScheme.onSurfaceVariant) }
                    }
                    items(list, key = { "repo-" + it.fullName }) { r ->
                        RepoCard(
                            r,
                            onClone = { confirm = r.fullName },
                            onOpen = { runner.run { remote.call("github.open", jsonArgs("repo" to r.fullName), SLOW_MS) } },
                        )
                    }
                }
            }
        }
    }

    @Composable
    private fun JobCard(job: CloneJob, remote: Remote, runner: com.btremote.ui.components.ActionRunner) {
        Card(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(job.repo, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                when (job.state) {
                    "running" -> {
                        if (job.percent != null) {
                            LinearProgressIndicator(progress = { job.percent / 100f }, modifier = Modifier.fillMaxWidth())
                        } else {
                            LinearProgressIndicator(Modifier.fillMaxWidth())
                        }
                        Text(job.progress, style = MaterialTheme.typography.bodySmall, fontFamily = FontFamily.Monospace, maxLines = 1, overflow = TextOverflow.Ellipsis)
                        TextButton(onClick = { runner.run { remote.call("github.cancel", jsonArgs("id" to job.id)) } }) { Text(t("Prekini", "Cancel")) }
                    }
                    "done" -> {
                        Text(
                            (if (job.progress == "gotovo") t("Klonirano u ", "Cloned to ") else t("Već postoji: ", "Already there: ")) + job.path,
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.primary,
                        )
                        FilledTonalButton(onClick = {
                            runner.run { remote.call("projects.open_editor", jsonArgs("path" to job.path, "editor" to "code"), SLOW_MS) }
                        }) {
                            Icon(Icons.Filled.Code, contentDescription = null)
                            Spacer(Modifier.size(8.dp))
                            Text(t("Otvori u VS Code-u", "Open in VS Code"))
                        }
                        Text(
                            t("Folder je i u Developer → Projekti, za AI agente.", "The folder is also in Developer → Projects, for AI agents."),
                            style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                        )
                    }
                    "cancelled" -> Text(t("Prekinuto.", "Cancelled."), style = MaterialTheme.typography.bodySmall)
                    else -> Text(job.error.ifBlank { t("Kloniranje nije uspjelo.", "Cloning failed.") }, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
                }
            }
        }
    }

    @Composable
    private fun RepoCard(r: Repo, onClone: () -> Unit, onOpen: () -> Unit) {
        Card(onClick = onClone, modifier = Modifier.fillMaxWidth()) {
            Row(Modifier.padding(start = 16.dp, top = 12.dp, bottom = 12.dp, end = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        if (r.private) {
                            Icon(Icons.Filled.Lock, contentDescription = t("Privatan", "Private"), modifier = Modifier.size(14.dp))
                            Spacer(Modifier.size(4.dp))
                        }
                        Text(r.fullName, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                    if (r.description.isNotBlank()) {
                        Text(r.description, style = MaterialTheme.typography.bodySmall, maxLines = 2, overflow = TextOverflow.Ellipsis)
                    }
                    Text(
                        listOfNotNull("★ ${shortCount(r.stars)}", r.language.ifBlank { null }).joinToString(" · "),
                        style = MaterialTheme.typography.labelSmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                IconButton(onClick = onOpen) { Icon(Icons.Filled.OpenInBrowser, contentDescription = t("Otvori na računaru", "Open on the computer")) }
                IconButton(onClick = onClone) { Icon(Icons.Filled.Download, contentDescription = t("Kloniraj", "Clone")) }
            }
        }
    }
}
