package com.btremote.update

import com.btremote.i18n.t
import android.app.DownloadManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.net.Uri
import android.os.Environment
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.net.HttpURLConnection
import java.net.URL

const val GITHUB_REPO = "bagi002/daljinski"
const val APK_ASSET = "RCLin.apk"
/** Ime APK-a prije RCLin-a; izdanja ga i dalje nose da bi se starije verzije mogle ažurirati. */
const val LEGACY_APK_ASSET = "Daljinski.apk"

/** Najnovije izdanje sa GitHub-a. */
data class Release(val version: String, val apkUrl: String?, val notes: String)

/** "v0.9.0" -> (0, 9, 0); null ako nije verzija. */
fun parseVersion(text: String): Triple<Int, Int, Int>? {
    val m = Regex("""^v?(\d+)\.(\d+)\.(\d+)$""").find(text.trim()) ?: return null
    val (a, b, c) = m.destructured
    return Triple(a.toInt(), b.toInt(), c.toInt())
}

fun isNewer(latest: String, current: String): Boolean {
    val a = parseVersion(latest) ?: return false
    val b = parseVersion(current) ?: return false
    return compareValuesBy(a, b, { it.first }, { it.second }, { it.third }) > 0
}

/** Odgovor GitHub API-ja /releases/latest -> Release. */
fun parseRelease(json: String): Release? {
    val obj = runCatching { Json.parseToJsonElement(json) as? JsonObject }.getOrNull() ?: return null
    val tag = runCatching { obj["tag_name"]?.jsonPrimitive?.content }.getOrNull() ?: return null
    if (parseVersion(tag) == null) return null
    val assets = (obj["assets"] as? JsonArray)?.mapNotNull { it as? JsonObject }.orEmpty()
    fun asset(name: String) = assets.firstOrNull { runCatching { it["name"]?.jsonPrimitive?.content }.getOrNull() == name }
    val apk = asset(APK_ASSET) ?: asset(LEGACY_APK_ASSET)
    val url = apk?.let { runCatching { it["browser_download_url"]?.jsonPrimitive?.content }.getOrNull() }
        ?.takeIf { it.startsWith("https://github.com/$GITHUB_REPO/") }
    val notes = runCatching { obj["body"]?.jsonPrimitive?.content }.getOrNull().orEmpty()
    return Release(tag.removePrefix("v"), url, notes)
}

/**
 * Provjerava ima li nova verzija aplikacije na GitHub-u (najviše jednom u CHECK_EVERY_MS),
 * preuzima je i otvara Android-ov instaler.
 */
class AppUpdater(private val context: Context, private val currentVersion: String, private val scope: CoroutineScope) {
    sealed interface Download {
        data object Idle : Download
        data object Running : Download
        data class Failed(val message: String) : Download
    }

    private val prefs = context.getSharedPreferences("update", Context.MODE_PRIVATE)
    private val _available = MutableStateFlow(savedRelease())
    /** Novija verzija aplikacije, ili null. */
    val available: StateFlow<Release?> = _available.asStateFlow()
    private val _download = MutableStateFlow<Download>(Download.Idle)
    val download: StateFlow<Download> = _download.asStateFlow()
    private var downloadId = -1L

    private fun savedRelease(): Release? {
        val v = prefs.getString(KEY_VERSION, null) ?: return null
        if (!isNewer(v, currentVersion)) return null
        return Release(v, prefs.getString(KEY_URL, null), prefs.getString(KEY_NOTES, "").orEmpty())
    }

    /** Rezultat ručne provjere iz podešavanja. */
    sealed interface Check {
        data object None : Check
        data object Running : Check
        data object UpToDate : Check
        data object Failed : Check
    }

    private val _check = MutableStateFlow<Check>(Check.None)
    val check: StateFlow<Check> = _check.asStateFlow()

    fun checkIfDue(force: Boolean = false) {
        val last = prefs.getLong(KEY_CHECKED_AT, 0)
        if (!force && System.currentTimeMillis() - last < CHECK_EVERY_MS) return
        if (_check.value == Check.Running) return
        if (force) _check.value = Check.Running
        scope.launch {
            val release = withContext(Dispatchers.IO) { runCatching { fetchLatest() }.getOrNull() }
            if (release == null) {
                if (force) _check.value = Check.Failed
                return@launch
            }
            if (force) _check.value = if (isNewer(release.version, currentVersion)) Check.None else Check.UpToDate
            prefs.edit()
                .putLong(KEY_CHECKED_AT, System.currentTimeMillis())
                .putString(KEY_VERSION, release.version)
                .putString(KEY_URL, release.apkUrl)
                .putString(KEY_NOTES, release.notes.take(2000))
                .apply()
            _available.value = release.takeIf { isNewer(it.version, currentVersion) }
        }
    }

    /**
     * Izdanje koje je javio računar (on provjerava GitHub svakih 5 minuta).
     * Link se prihvata samo sa GitHub-a ovog projekta.
     */
    fun offer(version: String, apkUrl: String?, notes: String) {
        if (!isNewer(version, currentVersion)) return
        val current = _available.value
        if (current != null && !isNewer(version, current.version) && current.apkUrl != null) return
        val url = apkUrl?.takeIf { it.startsWith("https://github.com/$GITHUB_REPO/") }
        prefs.edit()
            .putString(KEY_VERSION, version)
            .putString(KEY_URL, url)
            .putString(KEY_NOTES, notes.take(2000))
            .apply()
        _available.value = Release(version, url, notes)
    }

    private fun fetchLatest(): Release? {
        val conn = URL("https://api.github.com/repos/$GITHUB_REPO/releases/latest").openConnection() as HttpURLConnection
        try {
            conn.connectTimeout = 10_000
            conn.readTimeout = 10_000
            conn.setRequestProperty("Accept", "application/vnd.github+json")
            if (conn.responseCode != 200) return null
            return parseRelease(conn.inputStream.bufferedReader().use { it.readText() })
        } finally {
            conn.disconnect()
        }
    }

    /** Preuzme APK (vidi se i u obavještenjima) i, kad stigne, otvori instaler. */
    fun downloadAndInstall() {
        val release = _available.value ?: return
        val url = release.apkUrl ?: run {
            _download.value = Download.Failed(t("izdanje nema $APK_ASSET", "the release has no $APK_ASSET"))
            return
        }
        if (_download.value == Download.Running) return
        val dm = context.getSystemService(DownloadManager::class.java)
        val name = "RCLin-${release.version}.apk"
        context.getExternalFilesDir(Environment.DIRECTORY_DOWNLOADS)?.listFiles()?.forEach { it.delete() }
        val request = DownloadManager.Request(Uri.parse(url))
            .setTitle("RCLin ${release.version}")
            .setMimeType(APK_MIME)
            .setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED)
            .setDestinationInExternalFilesDir(context, Environment.DIRECTORY_DOWNLOADS, name)
        _download.value = Download.Running
        downloadId = dm.enqueue(request)
        ContextCompat.registerReceiver(
            context,
            object : BroadcastReceiver() {
                override fun onReceive(c: Context, intent: Intent) {
                    val id = intent.getLongExtra(DownloadManager.EXTRA_DOWNLOAD_ID, -1)
                    if (id != downloadId) return
                    context.unregisterReceiver(this)
                    finished(dm, id)
                }
            },
            IntentFilter(DownloadManager.ACTION_DOWNLOAD_COMPLETE),
            ContextCompat.RECEIVER_EXPORTED,
        )
    }

    private fun finished(dm: DownloadManager, id: Long) {
        val ok = dm.query(DownloadManager.Query().setFilterById(id)).use { c ->
            c.moveToFirst() && c.getInt(c.getColumnIndexOrThrow(DownloadManager.COLUMN_STATUS)) == DownloadManager.STATUS_SUCCESSFUL
        }
        val uri = if (ok) dm.getUriForDownloadedFile(id) else null
        if (uri == null) {
            _download.value = Download.Failed(t("preuzimanje nije uspjelo", "download failed"))
            return
        }
        _download.value = Download.Idle
        // Android sam pita za dozvolu „instaliraj iz ovog izvora“ ako je još nema.
        val install = Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, APK_MIME)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        runCatching { context.startActivity(install) }
            .onFailure { _download.value = Download.Failed(t("ne mogu otvoriti instaler: ${it.message}", "cannot open the installer: ${it.message}")) }
    }

    companion object {
        const val CHECK_EVERY_MS = 60 * 60 * 1000L
        private const val APK_MIME = "application/vnd.android.package-archive"
        private const val KEY_CHECKED_AT = "checked_at"
        private const val KEY_VERSION = "version"
        private const val KEY_URL = "url"
        private const val KEY_NOTES = "notes"
    }
}
