package com.btremote.update

import com.btremote.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.intOrNull
import kotlinx.serialization.json.jsonPrimitive
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL

/**
 * Pravljenje issue-a direktno sa telefona, ključem ugrađenim u APK (smije samo issue-e u ovom repou).
 * Koristi se kad računar nema `gh` ili telefon nije spojen na računar.
 */
object GitHubIssues {
    val available: Boolean get() = BuildConfig.REPORT_TOKEN.isNotEmpty()

    /** Vraća (link, broj) novog issue-a. */
    suspend fun create(title: String, body: String, labels: List<String>): Pair<String, Int?> = withContext(Dispatchers.IO) {
        val conn = URL("https://api.github.com/repos/$GITHUB_REPO/issues").openConnection() as HttpURLConnection
        try {
            conn.requestMethod = "POST"
            conn.connectTimeout = 15_000
            conn.readTimeout = 30_000
            conn.doOutput = true
            conn.setRequestProperty("Authorization", "Bearer ${BuildConfig.REPORT_TOKEN}")
            conn.setRequestProperty("Accept", "application/vnd.github+json")
            conn.setRequestProperty("X-GitHub-Api-Version", "2022-11-28")
            conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            val payload = JsonObject(
                mapOf(
                    "title" to JsonPrimitive(title),
                    "body" to JsonPrimitive(body),
                    "labels" to JsonArray(labels.map { JsonPrimitive(it) }),
                ),
            )
            conn.outputStream.use { it.write(payload.toString().toByteArray()) }
            val code = conn.responseCode
            if (code != 201) {
                val err = conn.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty().take(300)
                throw IOException("GitHub je odgovorio $code $err")
            }
            val obj = Json.parseToJsonElement(conn.inputStream.bufferedReader().use { it.readText() }) as JsonObject
            val url = obj["html_url"]?.jsonPrimitive?.content ?: throw IOException("GitHub nije vratio link")
            url to obj["number"]?.jsonPrimitive?.intOrNull
        } finally {
            conn.disconnect()
        }
    }

    private val MAC = Regex("""\b(?:[0-9A-Fa-f]{2}:){4}([0-9A-Fa-f]{2}:[0-9A-Fa-f]{2})\b""")

    /** Bluetooth adrese iz logova telefona (ostaju zadnja dva bajta), jer je issue javan. */
    fun redact(text: String): String = MAC.replace(text) { "XX:XX:XX:XX:" + it.groupValues[1] }
}
