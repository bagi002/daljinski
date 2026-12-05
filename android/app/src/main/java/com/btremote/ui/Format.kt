package com.btremote.ui

/** 75 -> "1:15", 3725 -> "1:02:05", null -> "--:--" */
fun formatTime(seconds: Double?): String {
    if (seconds == null || seconds.isNaN() || seconds < 0) return "--:--"
    val t = seconds.toLong()
    val h = t / 3600
    val m = (t % 3600) / 60
    val s = t % 60
    return if (h > 0) "%d:%02d:%02d".format(h, m, s) else "%d:%02d".format(m, s)
}
