package com.btremote

import android.content.Context
import android.os.Process
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Kratki dnevnik aplikacije za prijave grešaka: zadnjih MAX linija u memoriji
 * (promjene veze, Wi-Fi problemi…), logcat ovog procesa i zadnji pad aplikacije.
 */
object AppLog {
    private const val MAX = 400
    private val lines = ArrayDeque<String>()
    private val time = SimpleDateFormat("HH:mm:ss.SSS", Locale.ROOT)
    private var crashFile: File? = null

    @Synchronized
    fun add(message: String) {
        lines.addLast("${time.format(Date())} $message")
        while (lines.size > MAX) lines.removeFirst()
    }

    /** Pad aplikacije se zapiše u fajl, pa se vidi u prijavi i poslije ponovnog pokretanja. */
    fun installCrashHandler(context: Context) {
        val file = File(context.filesDir, "last_crash.txt").also { crashFile = it }
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, e ->
            runCatching {
                file.writeText("${Date()} (${BuildConfig.VERSION_NAME}, nit ${thread.name})\n${e.stackTraceToString()}")
            }
            previous?.uncaughtException(thread, e)
        }
    }

    /** Sve za prijavu: dnevnik, zadnji pad i logcat. Poziva se van glavne niti. */
    fun dump(): String = buildString {
        appendLine("--- dnevnik aplikacije ---")
        synchronized(this@AppLog) { lines.forEach { appendLine(it) } }
        crashFile?.takeIf { it.isFile }?.let { appendLine("--- zadnji pad aplikacije ---").appendLine(it.readText().take(8_000)) }
        appendLine("--- logcat ---")
        append(
            runCatching {
                val p = ProcessBuilder("logcat", "-d", "-t", "300", "--pid", Process.myPid().toString())
                    .redirectErrorStream(true).start()
                p.inputStream.bufferedReader().use { it.readText() }.also { p.waitFor() }
            }.getOrElse { "(logcat: ${it.message})" },
        )
    }
}
