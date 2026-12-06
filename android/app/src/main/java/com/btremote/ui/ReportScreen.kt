package com.btremote.ui

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.OpenInNew
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import com.btremote.App
import com.btremote.AppLog
import com.btremote.BuildConfig
import com.btremote.connection.ConnectionState
import com.btremote.i18n.I18n
import com.btremote.i18n.t
import com.btremote.protocol.RemoteException
import com.btremote.protocol.bool
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import com.btremote.protocol.string
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.SectionTitle
import com.btremote.update.GITHUB_REPO
import com.btremote.update.GitHubIssues
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.contentOrNull
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject

/** Vrste prijave: ime za računar (modul feedback) i naziv na ekranu. */
private enum class Kind(val id: String) {
    BUG("bug"), IMPROVEMENT("improvement"), FEATURE("feature");

    val label: String get() = when (this) {
        BUG -> t("Greška", "Bug")
        IMPROVEMENT -> t("Poboljšanje", "Improvement")
        FEATURE -> t("Nova funkcija", "Feature")
    }
}

private sealed interface Sent {
    data class Issue(val url: String, val number: Int?) : Sent
    data class Browser(val reason: String?) : Sent
}

/**
 * Prijava greške, poboljšanja ili nove funkcije: računar napravi issue na GitHub-u,
 * uz logove telefona i servisa ako je uključeno. Bez računara se otvara formular na GitHub-u.
 */
@Composable
fun ReportScreen(app: App, onBack: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var kind by rememberSaveable { mutableStateOf(Kind.BUG) }
    var title by rememberSaveable { mutableStateOf("") }
    var description by rememberSaveable { mutableStateOf("") }
    var logs by rememberSaveable { mutableStateOf(true) }
    var logsTouched by rememberSaveable { mutableStateOf(false) }
    var sending by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var sent by remember { mutableStateOf<Sent?>(null) }

    FeatureScaffold(t("Prijava i prijedlozi", "Report & suggest"), onBack) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            when (val s = sent) {
                is Sent.Issue -> {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Filled.CheckCircle, contentDescription = null, tint = MaterialTheme.colorScheme.primary)
                        Text(
                            "  " + t("Hvala! Prijava je poslana", "Thanks! Your report was sent") + (s.number?.let { " (#$it)" } ?: "") + ".",
                            style = MaterialTheme.typography.titleMedium,
                        )
                    }
                    OutlinedButton(onClick = { open(context, s.url) }) {
                        Icon(Icons.AutoMirrored.Filled.OpenInNew, contentDescription = null)
                        Text("  " + t("Otvori na GitHub-u", "Open on GitHub"))
                    }
                    Button(onClick = onBack) { Text(t("Gotovo", "Done")) }
                    return@Column
                }
                is Sent.Browser -> {
                    Text(
                        t(
                            "Računar nije mogao sam poslati prijavu, pa je otvoren formular na GitHub-u: provjeri ga i pritisni „Submit new issue“.",
                            "The computer could not send the report itself, so a GitHub form was opened: check it and tap “Submit new issue”.",
                        ) + (s.reason?.let { "\n\n($it)" } ?: ""),
                        style = MaterialTheme.typography.bodyLarge,
                    )
                    Button(onClick = onBack) { Text(t("Gotovo", "Done")) }
                    return@Column
                }
                null -> Unit
            }

            SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
                Kind.entries.forEachIndexed { i, k ->
                    SegmentedButton(
                        selected = kind == k,
                        onClick = {
                            kind = k
                            if (!logsTouched) logs = k == Kind.BUG
                        },
                        shape = SegmentedButtonDefaults.itemShape(i, Kind.entries.size),
                    ) { Text(k.label, maxLines = 1) }
                }
            }
            Text(
                when (kind) {
                    Kind.BUG -> t("Nešto ne radi kako treba. Napiši šta si radio, šta se desilo i šta si očekivao.", "Something doesn't work right. Describe what you did, what happened and what you expected.")
                    Kind.IMPROVEMENT -> t("Nešto što postoji može raditi bolje.", "Something that exists could work better.")
                    Kind.FEATURE -> t("Nešto novo što bi aplikacija trebala znati.", "Something new the app should be able to do.")
                },
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            OutlinedTextField(
                value = title,
                onValueChange = { title = it.take(200) },
                label = { Text(t("Naslov", "Title")) },
                singleLine = true,
                modifier = Modifier.fillMaxWidth(),
            )
            OutlinedTextField(
                value = description,
                onValueChange = { description = it.take(20_000) },
                label = { Text(t("Opis", "Description")) },
                modifier = Modifier.fillMaxWidth().heightIn(min = 160.dp),
            )
            ListItem(
                colors = ListItemDefaults.colors(containerColor = Color.Transparent),
                headlineContent = { Text(t("Priloži logove", "Attach logs")) },
                supportingContent = {
                    Text(t("Sa telefona i sa računara. Pomažu kod grešaka.", "From the phone and the computer. They help with bugs."))
                },
                trailingContent = {
                    Switch(checked = logs, onCheckedChange = {
                        logs = it
                        logsTouched = true
                    })
                },
            )
            SectionTitle(t("Javno na GitHub-u", "Public on GitHub"))
            Text(
                t(
                    "Prijava postaje javni issue na GitHub-u projekta. Iz logova se uklanjaju Bluetooth adrese, ime računara i korisničko ime.",
                    "The report becomes a public issue on the project's GitHub. Bluetooth addresses, the computer name and the user name are removed from the logs.",
                ),
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            Button(
                onClick = {
                    sending = true
                    error = null
                    scope.launch {
                        try {
                            sent = send(app, context, kind, title.trim(), description.trim(), logs)
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            error = t("Nije uspjelo: ", "Failed: ") + ((e as? RemoteException)?.message ?: e.message)
                        } finally {
                            sending = false
                        }
                    }
                },
                enabled = !sending && title.trim().length >= 3,
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (sending) {
                    CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                } else {
                    Icon(Icons.AutoMirrored.Filled.Send, contentDescription = null)
                }
                Text("  " + t("Pošalji", "Send"))
            }
        }
    }
}

private suspend fun send(app: App, context: Context, kind: Kind, title: String, description: String, logs: Boolean): Sent {
    val state = app.connection.state.value
    val info = buildJsonObject {
        put("Aplikacija", JsonPrimitive(BuildConfig.VERSION_NAME))
        put("Android", JsonPrimitive("${Build.VERSION.RELEASE} (API ${Build.VERSION.SDK_INT})"))
        put("Telefon", JsonPrimitive("${Build.MANUFACTURER} ${Build.MODEL}"))
        put(
            "Veza",
            JsonPrimitive(
                when (state) {
                    is ConnectionState.Connected -> if (state.wifi) "Wi-Fi" else "Bluetooth"
                    else -> state.javaClass.simpleName
                },
            ),
        )
        app.connection.wifiProblem.value?.let { put("Zašto nije Wi-Fi", JsonPrimitive(it)) }
        put("Jezik", JsonPrimitive(if (I18n.english) "en" else "sr"))
    }
    if (state is ConnectionState.Connected && "feedback" in state.modules) {
        val log = if (logs) withContext(Dispatchers.IO) { AppLog.dump() }.takeLast(30_000) else ""
        val r = app.connection.call(
            "feedback.report",
            jsonArgs(
                "kind" to kind.id, "title" to title, "description" to description,
                "app_info" to info, "app_log" to log, "include_logs" to logs,
            ),
            timeoutMs = 60_000,
        )
        val url = r.string("url") ?: throw IllegalStateException("računar nije vratio link")
        if (r.bool("created") == true) {
            return Sent.Issue(url, r.int("number"))
        }
        // Računar nema gh: gotov opis (sa logovima računara) telefon šalje sam, svojim ključem.
        val readyTitle = r.string("title")
        val readyBody = r.string("body")
        if (GitHubIssues.available && readyTitle != null && readyBody != null) {
            val labels = (r["labels"] as? JsonArray)?.mapNotNull { (it as? JsonPrimitive)?.contentOrNull } ?: listOf(kind.id, "from-app")
            val (issueUrl, number) = GitHubIssues.create(readyTitle, readyBody, labels)
            return Sent.Issue(issueUrl, number)
        }
        open(context, url)
        return Sent.Browser(r.string("reason"))
    }
    val label = when (kind) { Kind.BUG -> "Bug"; Kind.IMPROVEMENT -> "Poboljšanje"; Kind.FEATURE -> "Nova funkcija" }
    val table = "| | |\n|---|---|\n| Vrsta | $label |\n" +
        info.entries.joinToString("\n") { (k, v) -> "| $k | ${(v as JsonPrimitive).content.replace("|", "/")} |" }
    val body = (description.ifBlank { "(bez opisa)" }) + "\n\n---\n_Prijavljeno iz aplikacije RCLin (telefon nije bio spojen na računar)._\n\n" + table
    // Bez računara: telefon šalje sam svojim ključem (uz log aplikacije ako je uključen).
    if (GitHubIssues.available) {
        val withLog = if (logs) {
            val log = GitHubIssues.redact(withContext(Dispatchers.IO) { AppLog.dump() }.takeLast(40_000)).replace("```", "'''")
            "$body\n\n<details><summary>Log aplikacije (telefon)</summary>\n\n```text\n$log\n```\n\n</details>"
        } else {
            body
        }
        val (issueUrl, number) = GitHubIssues.create("[$label] $title", withLog, listOf(kind.id, "from-app"))
        return Sent.Issue(issueUrl, number)
    }
    // Ni računar ni ključ: formular na GitHub-u (bez logova; telefon mora biti prijavljen na GitHub).
    val url = Uri.parse("https://github.com/$GITHUB_REPO/issues/new").buildUpon()
        .appendQueryParameter("title", "[$label] $title")
        .appendQueryParameter("body", body.take(6_000))
        .appendQueryParameter("labels", kind.id)
        .build().toString()
    open(context, url)
    return Sent.Browser(t("telefon nije spojen na računar", "the phone is not connected to the computer"))
}

private fun open(context: Context, url: String) {
    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
}
