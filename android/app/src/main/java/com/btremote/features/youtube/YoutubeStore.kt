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
