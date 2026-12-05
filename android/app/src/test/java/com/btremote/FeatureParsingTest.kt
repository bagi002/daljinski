package com.btremote

import com.btremote.features.input.TypingDiff
import com.btremote.features.input.chunkCount
import com.btremote.features.input.chunkText
import com.btremote.features.input.pointerDelta
import com.btremote.features.input.typingDiff
import com.btremote.features.power.PowerTimer
import com.btremote.features.power.minutesLabel
import com.btremote.features.power.parsePowerTimer
import com.btremote.features.youtube.YoutubeStore
import com.btremote.features.youtube.YtLink
import com.btremote.features.youtube.parseYoutubeLink
import com.btremote.features.youtube.YtQualities
import com.btremote.features.youtube.YtQuality
import com.btremote.features.youtube.YtPlayer
import com.btremote.features.youtube.YtResult
import com.btremote.ui.formatTime
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FeatureParsingTest {
    private fun obj(s: String) = Json.parseToJsonElement(s).jsonObject

    @Test
    fun parsesSearchResultsFromPc() {
        // Format kao u bt_remote/modules/youtube.py (convert_results)
        val data = obj(
            """{"query":"lofi","results":[
              {"id":"0S_SnT1ah7M","title":"Lofi Zen","channel":"Lofi Zen","duration_s":12067,"live":false,
               "thumbnail":"https://i.ytimg.com/vi/0S_SnT1ah7M/mqdefault.jpg"},
              {"id":"rFZHOHl-L8A","title":"radio","channel":"Lofi Girl","duration_s":null,"live":true},
              {"title":"bez id-a"}, 5]}""",
        )
        assertEquals(
            listOf(
                YtResult("0S_SnT1ah7M", "Lofi Zen", "Lofi Zen", 12067, false, "https://i.ytimg.com/vi/0S_SnT1ah7M/mqdefault.jpg"),
                YtResult("rFZHOHl-L8A", "radio", "Lofi Girl", null, true, "https://i.ytimg.com/vi/rFZHOHl-L8A/mqdefault.jpg"),
            ),
            YoutubeStore.parseResults(data),
        )
    }

    @Test
    fun parsesPlayerState() {
        val p = YoutubeStore.parsePlayer(
            obj(
                """{"video_id":"edlJaN2Xwhg","title":"Lofi Café","position_s":63.2,"duration_s":8406.6,
                   "paused":false,"ended":false,"fullscreen":true,"ad":true}""",
            ),
        )
        assertEquals(YtPlayer("edlJaN2Xwhg", "Lofi Café", 63.2, 8406.6, false, false, true, true), p)
        assertNull(YoutubeStore.parsePlayer(obj("""{"video_id":null}""")))
        assertEquals(null, YoutubeStore.parsePlayer(obj("""{"video_id":"x","duration_s":null}"""))?.durationS)
    }

    @Test
    fun parsesQualitiesAndPlayerQuality() {
        val q = YoutubeStore.parseQualities(
            obj(
                """{"current":"hd720","current_label":"720p","preferred":"auto",
                   "available":[{"id":"hd1080","label":"1080p60"},{"id":"tiny"},{"label":"bez id"}]}""",
            ),
        )
        assertEquals(YtQualities("auto", "720p", listOf(YtQuality("hd1080", "1080p60"), YtQuality("tiny", "tiny"))), q)
        assertEquals("720p", YoutubeStore.parsePlayer(obj("""{"video_id":"x","quality":"720p"}"""))?.quality)
    }

    @Test
    fun parsesPowerTimer() {
        assertEquals(PowerTimer("shutdown", 1_000L + 1_800_000L), parsePowerTimer(obj("""{"pending":"shutdown","remaining_s":1800}"""), 1_000L))
        assertNull(parsePowerTimer(obj("""{"pending":null,"remaining_s":null}"""), 0L))
        assertEquals("45 min", minutesLabel(45))
        assertEquals("2 h", minutesLabel(120))
        assertEquals("1 h 30 min", minutesLabel(90))
    }

    @Test
    fun typingDiffSendsOnlyTheChange() {
        assertEquals(TypingDiff(0, "b"), typingDiff("a", "ab"))
        assertEquals(TypingDiff(1, ""), typingDiff("ab", "a"))
        assertEquals(TypingDiff(0, ""), typingDiff("ab", "ab"))
        // autokorekcija: "teh " -> "the "
        assertEquals(TypingDiff(3, "he "), typingDiff("teh ", "the "))
        assertEquals(TypingDiff(3, ""), typingDiff("čao", ""))
        // emoji (dva Java znaka) se briše jednim Backspace-om
        assertEquals(TypingDiff(1, ""), typingDiff("a\uD83D\uDE00", "a"))
        assertEquals(TypingDiff(1, "\uD83D\uDE01"), typingDiff("\uD83D\uDE00", "\uD83D\uDE01"))
    }

    @Test
    fun longTypingIsSplitIntoChunks() {
        assertEquals(listOf(200, 200, 50), chunkCount(450, 200))
        assertEquals(emptyList<Int>(), chunkCount(0, 200))
        assertEquals(listOf("abc", "de"), chunkText("abcde", 3))
        // emoji se ne cijepa između dva dijela
        assertEquals(listOf("a", "\uD83D\uDE00", "b"), chunkText("a\uD83D\uDE00b", 2))
        assertEquals("č".repeat(450), chunkText("č".repeat(450), 150).joinToString(""))
    }

    @Test
    fun pointerAcceleratesFastMoves() {
        assertEquals(2.16f, pointerDelta(2f, 0f).first, 0.001f)
        assertEquals(0f, pointerDelta(2f, 0f).second, 0.001f)
        val slow = pointerDelta(5f, 0f).first / 5f
        val fast = pointerDelta(100f, 0f).first / 100f
        assert(fast > slow)
        assertEquals(3f, fast, 0.001f)
    }

    @Test
    fun recognizesYoutubeLinks() {
        val id = "dQw4w9WgXcQ"
        for (link in listOf(
            "https://www.youtube.com/watch?v=$id",
            "https://m.youtube.com/watch?feature=share&v=$id",
            "youtube.com/watch?v=$id&list=PL123",
            "https://youtu.be/$id?si=abcDEF",
            "https://www.youtube.com/shorts/$id",
            "https://youtube.com/live/$id?feature=share",
            "https://music.youtube.com/watch?v=$id",
            "Pogledaj ovo: https://youtu.be/$id super je",
        )) {
            assertEquals(link, YtLink(id), parseYoutubeLink(link))
        }
        assertEquals(YtLink(id, 90), parseYoutubeLink("https://youtu.be/$id?t=90"))
        assertEquals(YtLink(id, 3723), parseYoutubeLink("https://www.youtube.com/watch?v=$id&t=1h2m3s"))
        assertEquals(YtLink(id, 75), parseYoutubeLink("https://youtu.be/$id?t=75s"))
        assertNull(parseYoutubeLink("lofi muzika"))
        assertNull(parseYoutubeLink("https://www.youtube.com/@LofiGirl"))
        assertNull(parseYoutubeLink("https://www.youtube.com/watch?v=kratak"))
        assertNull(parseYoutubeLink("https://example.com/watch?v=$id"))
    }

    @Test
    fun formatsTime() {
        assertEquals("0:00", formatTime(0.0))
        assertEquals("1:15", formatTime(75.9))
        assertEquals("1:02:05", formatTime(3725.0))
        assertEquals("--:--", formatTime(null))
        assertEquals("--:--", formatTime(-1.0))
    }
}
