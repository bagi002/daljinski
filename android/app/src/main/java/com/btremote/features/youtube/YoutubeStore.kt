package com.btremote.features.youtube

import com.btremote.protocol.bool
import com.btremote.protocol.double
import com.btremote.protocol.int
import com.btremote.protocol.string
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject

data class YtResult(
    val id: String,
    val title: String,
    val channel: String,
    val durationS: Int?,
    val live: Boolean,
    val thumbnail: String,
)

data class YtPlayer(
    val videoId: String,
    val title: String,
    val positionS: Double,
    val durationS: Double?,
    val paused: Boolean,
    val ended: Boolean,
    val fullscreen: Boolean,
    val ad: Boolean,
    /** Trenutni kvalitet na PC-u, npr. "720p" (null dok plejer ne javi). */
    val quality: String? = null,
)

data class YtQuality(val id: String, val label: String)

/** youtube.quality: ponuđeni kvaliteti i izabrani ("auto" ili id). */
data class YtQualities(val preferred: String, val currentLabel: String?, val available: List<YtQuality>)

/** Stanje YouTube ekrana koje preživi izlazak sa ekrana (pretraga, rezultati, plejer). */
object YoutubeStore {
    val query = MutableStateFlow("")
    val results = MutableStateFlow<List<YtResult>>(emptyList())
    /** Zadnji izvršeni upit (null = još nije bilo pretrage) i ispravka koju je YouTube ponudio. */
    val searched = MutableStateFlow<String?>(null)
    val correctedQuery = MutableStateFlow<String?>(null)
    val player = MutableStateFlow<YtPlayer?>(null)

    fun parseResults(data: JsonObject): List<YtResult> =
        (data["results"] as? JsonArray).orEmpty().mapNotNull { el ->
            val o = el as? JsonObject ?: return@mapNotNull null
            val id = o.string("id") ?: return@mapNotNull null
            YtResult(
                id = id,
                title = o.string("title").orEmpty(),
                channel = o.string("channel").orEmpty(),
                durationS = o.int("duration_s"),
                live = o.bool("live") ?: false,
                thumbnail = o.string("thumbnail") ?: "https://i.ytimg.com/vi/$id/mqdefault.jpg",
            )
        }

    /** youtube.state odgovor ili događaj; null kad video nije otvoren. */
    fun parsePlayer(data: JsonObject): YtPlayer? {
        val id = data.string("video_id") ?: return null
        return YtPlayer(
            videoId = id,
            title = data.string("title").orEmpty(),
            positionS = data.double("position_s") ?: 0.0,
            durationS = data.double("duration_s"),
            paused = data.bool("paused") ?: false,
            ended = data.bool("ended") ?: false,
            fullscreen = data.bool("fullscreen") ?: false,
            ad = data.bool("ad") ?: false,
            quality = data.string("quality"),
        )
    }

    fun parseQualities(data: JsonObject): YtQualities = YtQualities(
        preferred = data.string("preferred") ?: "auto",
        currentLabel = data.string("current_label"),
        available = (data["available"] as? JsonArray).orEmpty().mapNotNull { el ->
            val o = el as? JsonObject ?: return@mapNotNull null
            val id = o.string("id") ?: return@mapNotNull null
            YtQuality(id, o.string("label") ?: id)
        },
    )

    fun updatePlayer(data: JsonObject) {
        player.value = parsePlayer(data)
    }
}

/** YouTube link nalijepljen u pretragu: id videa i (opciono) početak u sekundama (?t=1m30s). */
data class YtLink(val id: String, val startS: Int? = null)

private val URL_RE = Regex("""(?:https?://)?(?:[\w-]+\.)*(?:youtube\.com|youtu\.be|youtube-nocookie\.com)/\S+""", RegexOption.IGNORE_CASE)
private val ID_RE = Regex("^[A-Za-z0-9_-]{11}$")
private val TIME_RE = Regex("""^(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s?)?$""")

/** Prepoznaje YouTube link (i unutar teksta, npr. "Pogledaj ovo: https://youtu.be/…"). Inače null. */
fun parseYoutubeLink(text: String): YtLink? {
    val raw = URL_RE.find(text.trim())?.value ?: return null
    val uri = runCatching { java.net.URI(if ("://" in raw) raw else "https://$raw") }.getOrNull() ?: return null
    val host = uri.host?.lowercase() ?: return null
    val segments = uri.rawPath.orEmpty().split('/').filter { it.isNotEmpty() }
    val params = uri.rawQuery.orEmpty().split('&').mapNotNull {
        val i = it.indexOf('=')
        if (i > 0) it.substring(0, i) to java.net.URLDecoder.decode(it.substring(i + 1), "UTF-8") else null
    }.toMap()
    val id = when {
        host == "youtu.be" || host.endsWith(".youtu.be") -> segments.firstOrNull()
        segments.firstOrNull() == "watch" -> params["v"]
        segments.size >= 2 && segments[0] in setOf("shorts", "live", "embed", "v", "e") -> segments[1]
        else -> params["v"]
    } ?: return null
    if (!ID_RE.matches(id)) return null
    return YtLink(id, (params["t"] ?: params["start"])?.let(::parseStart))
}

/** "90", "90s", "1m30s", "1h2m3s" -> sekunde (null ako nije ispravno ili je 0). */
private fun parseStart(t: String): Int? {
    val m = TIME_RE.matchEntire(t.lowercase()) ?: return null
    val (h, min, s) = m.destructured
    if (h.isEmpty() && min.isEmpty() && s.isEmpty()) return null
    val total = (h.toIntOrNull() ?: 0) * 3600 + (min.toIntOrNull() ?: 0) * 60 + (s.toIntOrNull() ?: 0)
    return total.takeIf { it > 0 }
}
