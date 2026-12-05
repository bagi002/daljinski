package com.btremote.features.input

import com.btremote.connection.Remote
import com.btremote.protocol.jsonArgs
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlin.math.abs
import kotlin.math.roundToInt

/** Šta treba poslati računaru da tekst [sent] postane [now]: broj Backspace-ova pa novi tekst. */
data class TypingDiff(val backspaces: Int, val insert: String)

/**
 * Kucanje „uživo“: polje na telefonu se poredi sa onim što je već poslato.
 * Zajednički početak ostaje, ostatak se briše i kuca ponovo (radi i sa autokorekcijom).
 */
fun typingDiff(sent: String, now: String): TypingDiff {
    var common = 0
    val max = minOf(sent.length, now.length)
    while (common < max && sent[common] == now[common]) common++
    // ne cijepaj surogatni par (emoji)
    if (common > 0 && common < now.length && Character.isLowSurrogate(now[common])) common--
    return TypingDiff(sent.codePointCount(common, sent.length), now.substring(common))
}

/** Dijeli tekst na dijelove od najviše [max] znakova, bez cijepanja emoji-ja (surogatnih parova). */
fun chunkText(text: String, max: Int): List<String> {
    val out = mutableListOf<String>()
    var start = 0
    while (start < text.length) {
        var end = minOf(start + max, text.length)
        if (end < text.length && Character.isLowSurrogate(text[end]) && end - 1 > start) end--
        out += text.substring(start, end)
        start = end
    }
    return out
}

/** Broj Backspace-ova u dijelovima od najviše [max] (PC prima repeat do 200). */
fun chunkCount(count: Int, max: Int): List<Int> =
    if (count <= 0) emptyList() else List((count + max - 1) / max) { i -> minOf(max, count - i * max) }

/** Pokret prsta na touchpad-u -> pomak kursora na računaru (sa ubrzanjem za brze pokrete). */
fun pointerDelta(dx: Float, dy: Float, sensitivity: Float = 1f): Pair<Float, Float> {
    val speed = abs(dx) + abs(dy)
    val gain = sensitivity * (1f + minOf(speed / 25f, 2f))
    return dx * gain to dy * gain
}

/**
 * Šalje pokrete miša i skrolovanje bez zagušenja Bluetooth veze: dok jedan zahtjev
 * putuje, novi pokreti se sabiraju i šalju zajedno u sljedećem.
 */
class MotionSender(private val remote: Remote, private val onError: (Exception) -> Unit) {
    private var dx = 0f
    private var dy = 0f
    private var scroll = 0
    private val signal = Channel<Unit>(Channel.CONFLATED)

    fun move(x: Float, y: Float) {
        synchronized(this) { dx += x; dy += y }
        signal.trySend(Unit)
    }

    fun scroll(steps: Int) {
        synchronized(this) { scroll += steps }
        signal.trySend(Unit)
    }

    /**
     * Najviše MAX_IN_FLIGHT zahtjeva putuje u isto vrijeme: jedan zakašnjeli odgovor
     * (Wi-Fi zna povremeno kasniti) ne zaustavlja kursor, a veza se ipak ne zaguši.
     */
    suspend fun run() = coroutineScope {
        val slots = Semaphore(MAX_IN_FLIGHT)
        for (u in signal) {
            slots.acquire()
            val (x, y, s) = synchronized(this@MotionSender) {
                val ix = dx.roundToInt()
                val iy = dy.roundToInt()
                // ostatak ispod piksela čuvamo za sljedeći put
                dx -= ix; dy -= iy
                val st = scroll
                scroll = 0
                Triple(ix, iy, st)
            }
            if (x == 0 && y == 0 && s == 0) {
                slots.release()
                continue
            }
            launch {
                try {
                    if (x != 0 || y != 0) {
                        remote.call("input.move", jsonArgs("dx" to x.coerceIn(-2000, 2000), "dy" to y.coerceIn(-2000, 2000)))
                    }
                    if (s != 0) remote.call("input.scroll", jsonArgs("dy" to s.coerceIn(-50, 50)))
                } catch (e: CancellationException) {
                    throw e
                } catch (e: Exception) {
                    onError(e)
                } finally {
                    slots.release()
                }
            }
        }
    }

    companion object {
        const val MAX_IN_FLIGHT = 3
    }
}
