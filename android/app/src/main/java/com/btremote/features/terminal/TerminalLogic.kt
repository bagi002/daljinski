package com.btremote.features.terminal

import com.btremote.features.input.typingDiff
import com.btremote.protocol.bool
import com.btremote.protocol.int
import com.btremote.protocol.string
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.contentOrNull
import kotlinx.serialization.json.intOrNull

/** Dio reda istog stila. Boje su 0xRRGGBB, null = podrazumijevana. */
data class TermRun(val text: String, val fg: Int? = null, val bg: Int? = null, val flags: Int = 0) {
    val bold get() = flags and BOLD != 0
    val italic get() = flags and ITALIC != 0
    val underline get() = flags and UNDERLINE != 0
    val reverse get() = flags and REVERSE != 0

    companion object {
        const val BOLD = 1
        const val ITALIC = 2
        const val UNDERLINE = 4
        const val REVERSE = 8
    }
}

typealias TermLine = List<TermRun>

/** Ekran terminala kakav ga je računar zadnji put poslao. */
data class TermState(
    val cols: Int = 0,
    val rows: Int = 0,
    val lines: List<TermLine> = emptyList(),
    /** Redovi koji su otišli sa vrha ekrana (za skrolovanje unazad). */
    val history: List<TermLine> = emptyList(),
    val cursorX: Int = 0,
    val cursorY: Int = 0,
    val cursorVisible: Boolean = true,
    /** Strelice šalju ESC O A umjesto ESC [ A (vim, less...). */
    val appCursor: Boolean = false,
    val title: String = "",
    val alive: Boolean = true,
    val seq: Int = 0,
    /** Stigao je bar jedan cijeli ekran. */
    val loaded: Boolean = false,
)

const val MAX_HISTORY = 1000

/**
 * Primijeni događaj terminal.screen. Drugi dio rezultata je true kad je neki događaj
 * propušten (preskočen seq): tada treba tražiti cijeli ekran (terminal.refresh).
 */
fun applyScreen(state: TermState, data: JsonObject): Pair<TermState, Boolean> {
    val full = data.bool("full") ?: false
    val seq = data.int("seq") ?: 0
    val missed = !full && (!state.loaded || seq != state.seq + 1)
    val cols = data.int("cols") ?: state.cols
    val rows = data.int("rows") ?: state.rows
    val lines = if (full || state.lines.size != rows) MutableList<TermLine>(rows) { emptyList() } else state.lines.toMutableList()
    (data["lines"] as? JsonArray)?.forEach { entry ->
        val pair = entry as? JsonArray ?: return@forEach
        val y = (pair.getOrNull(0) as? JsonPrimitive)?.intOrNull ?: return@forEach
        if (y in 0 until rows) lines[y] = parseLine(pair.getOrNull(1))
    }
    val newHistory = (data["history"] as? JsonArray)?.map { parseLine(it) }.orEmpty()
    val history = if (newHistory.isEmpty()) state.history else (state.history + newHistory).takeLast(MAX_HISTORY)
    val cursor = data["cursor"] as? JsonArray
    return TermState(
        cols = cols,
        rows = rows,
        lines = lines,
        history = history,
        cursorX = (cursor?.getOrNull(0) as? JsonPrimitive)?.intOrNull ?: state.cursorX,
        cursorY = (cursor?.getOrNull(1) as? JsonPrimitive)?.intOrNull ?: state.cursorY,
        cursorVisible = data.bool("cursor_visible") ?: true,
        appCursor = data.bool("app_cursor") ?: false,
        title = data.string("title") ?: "",
        alive = data.bool("alive") ?: true,
        seq = seq,
        loaded = state.loaded || full,
    ) to missed
}

private fun parseLine(element: Any?): TermLine =
    (element as? JsonArray)?.mapNotNull { r ->
        val run = r as? JsonArray ?: return@mapNotNull null
        val text = (run.getOrNull(0) as? JsonPrimitive)?.contentOrNull ?: return@mapNotNull null
        TermRun(
            text,
            parseColor(run.getOrNull(1)),
            parseColor(run.getOrNull(2)),
            (run.getOrNull(3) as? JsonPrimitive)?.intOrNull ?: 0,
        )
    }.orEmpty()

private fun parseColor(element: Any?): Int? {
    val hex = (element as? JsonPrimitive)?.contentOrNull ?: return null
    if (hex.length != 6) return null
    return hex.toIntOrNull(16)
}

/** Šta tipke šalju terminalu (kao xterm). */
object TermKeys {
    const val ESC = "\u001b"
    const val TAB = "\t"
    const val ENTER = "\r"
    const val BACKSPACE = "\u007f"
    const val DELETE = "\u001b[3~"
    const val PAGE_UP = "\u001b[5~"
    const val PAGE_DOWN = "\u001b[6~"

    /** dir: 'A' gore, 'B' dolje, 'C' desno, 'D' lijevo, 'H' Home, 'F' End. */
    fun cursor(dir: Char, appCursor: Boolean) = if (appCursor) "\u001bO$dir" else "\u001b[$dir"

    /** Ctrl + znak (Ctrl+C = 0x03). null ako ta kombinacija ne postoji u terminalu. */
    fun ctrl(c: Char): String? = when (c) {
        in 'a'..'z' -> (c - 'a' + 1).toChar().toString()
        in 'A'..'Z' -> (c - 'A' + 1).toChar().toString()
        ' ', '@', '2' -> "\u0000"
        '[', '3' -> ESC
        '\\', '4' -> "\u001c"
        ']', '5' -> "\u001d"
        '^', '6' -> "\u001e"
        '_', '-', '7' -> "\u001f"
        '?', '8' -> BACKSPACE
        else -> null
    }
}

/**
 * Kucanje u terminal: polje na telefonu se poredi sa onim što je već poslato, kao kod
 * tastature, samo se brisanje šalje kao DEL (0x7f), a novi red kao Enter.
 * Kad je [ctrl] uključen i otkucan je jedan znak, šalje se Ctrl+znak.
 */
fun terminalTyping(sent: String, now: String, ctrl: Boolean = false): String {
    val diff = typingDiff(sent, now)
    val insert = diff.insert.replace("\r\n", "\r").replace('\n', '\r')
    val typed = if (ctrl && insert.length == 1) TermKeys.ctrl(insert[0]) ?: insert else insert
    return TermKeys.BACKSPACE.repeat(diff.backspaces) + typed
}

/** Koliko slova i redova staje na ekran telefona. */
fun terminalSize(widthPx: Float, heightPx: Float, cellWidthPx: Float, cellHeightPx: Float): Pair<Int, Int> {
    if (cellWidthPx <= 0f || cellHeightPx <= 0f) return 80 to 24
    val cols = (widthPx / cellWidthPx).toInt().coerceIn(MIN_COLS, MAX_COLS)
    val rows = (heightPx / cellHeightPx).toInt().coerceIn(MIN_ROWS, MAX_ROWS)
    return cols to rows
}

const val MIN_COLS = 20
const val MAX_COLS = 300
const val MIN_ROWS = 5
const val MAX_ROWS = 200
