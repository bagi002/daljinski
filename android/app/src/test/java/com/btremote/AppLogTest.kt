package com.btremote

import org.junit.Assert.assertEquals
import org.junit.Test

class AppLogTest {
    @Test
    fun noiseIsRemoved() {
        val log = """
            12-06 14:59:14.711 27878 27878 W InsetsSource: Has no intersection
            12-06 14:59:14.718 27878 27878 D ViewRootImplStubImpl: onAnimationUpdate, value: 0.74
            12-06 14:59:14.720 27878 27900 I RemoteClient: terminal.open ok
            12-06 14:59:14.721 27878 27900 E AndroidRuntime: FATAL EXCEPTION
        """.trimIndent()
        assertEquals(
            "12-06 14:59:14.720 27878 27900 I RemoteClient: terminal.open ok\n12-06 14:59:14.721 27878 27900 E AndroidRuntime: FATAL EXCEPTION",
            AppLog.cleanLogcat(log),
        )
        assertEquals("c", AppLog.cleanLogcat("a\nb\nc", max = 1))
    }
}
