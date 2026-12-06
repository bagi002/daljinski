package com.btremote

import com.btremote.features.terminal.TermKeys
import com.btremote.features.terminal.TermRun
import com.btremote.features.terminal.TermState
import com.btremote.features.terminal.applyScreen
import com.btremote.features.terminal.terminalSize
import com.btremote.features.terminal.terminalTyping
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class TerminalLogicTest {
    private fun ev(s: String) = Json.parseToJsonElement(s).jsonObject

    @Test
    fun fullScreenThenDiff() {
        val (s1, missed1) = applyScreen(
            TermState(),
            ev("""{"seq":1,"full":true,"cols":10,"rows":3,"lines":[[0,[["$ ls","","",0]]],[1,[]],[2,[]]],"history":[],"cursor":[4,0],"cursor_visible":true,"app_cursor":false,"title":"","alive":true}"""),
        )
        assertFalse(missed1)
        assertTrue(s1.loaded)
        assertEquals(listOf(TermRun("$ ls")), s1.lines[0])
        val (s2, missed2) = applyScreen(
            s1,
            ev("""{"seq":2,"full":false,"cols":10,"rows":3,"lines":[[1,[["a","cc0000","",1],["b","","010203",8]]]],"history":[[["stari","","",0]]],"cursor":[0,2],"alive":true}"""),
        )
        assertFalse(missed2)
        assertEquals(s1.lines[0], s2.lines[0])
        assertEquals(listOf(TermRun("a", 0xCC0000, null, 1), TermRun("b", null, 0x010203, 8)), s2.lines[1])
        assertTrue(s2.lines[1][0].bold && s2.lines[1][1].reverse)
        assertEquals(listOf(listOf(TermRun("stari"))), s2.history)
        assertEquals(2, s2.cursorY)
    }

    @Test
    fun skippedEventAsksForRefresh() {
        val (s1, _) = applyScreen(TermState(), ev("""{"seq":5,"full":true,"cols":10,"rows":2,"lines":[]}"""))
        assertTrue(applyScreen(s1, ev("""{"seq":7,"full":false,"cols":10,"rows":2,"lines":[]}""")).second)
        assertFalse(applyScreen(s1, ev("""{"seq":6,"full":false,"cols":10,"rows":2,"lines":[]}""")).second)
        // diff prije prvog cijelog ekrana (npr. poslije povratka na ekran) -> refresh
        assertTrue(applyScreen(TermState(), ev("""{"seq":9,"full":false,"cols":10,"rows":2,"lines":[]}""")).second)
    }

    @Test
    fun historyIsCapped() {
        var s = applyScreen(TermState(), ev("""{"seq":1,"full":true,"cols":10,"rows":2,"lines":[]}""")).first
        val hist = (1..1200).joinToString(",") { """[["r$it","","",0]]""" }
        s = applyScreen(s, ev("""{"seq":2,"full":false,"cols":10,"rows":2,"lines":[],"history":[$hist]}""")).first
        assertEquals(1000, s.history.size)
        assertEquals("r1200", s.history.last()[0].text)
    }

    @Test
    fun typing() {
        assertEquals("ls", terminalTyping(" ", " ls"))
        assertEquals("\u007f", terminalTyping(" ls", " l"))
        assertEquals("\u007f", terminalTyping(" ", "")) // Backspace u praznom polju
        assertEquals("\u0003", terminalTyping(" ", " c", ctrl = true))
        assertEquals("\u0003", terminalTyping(" ", " C", ctrl = true))
        assertEquals("a\r", terminalTyping(" ", " a\n"))
        assertEquals("\u007f\u007fčć", terminalTyping(" ab", " čć"))
    }

    @Test
    fun keys() {
        assertEquals("\u001b[A", TermKeys.cursor('A', false))
        assertEquals("\u001bOA", TermKeys.cursor('A', true))
        assertEquals("\u001b", TermKeys.ctrl('['))
        assertEquals(null, TermKeys.ctrl('č'))
    }

    @Test
    fun sizeFitsScreen() {
        assertEquals(45 to 30, terminalSize(1080f, 1500f, 24f, 50f))
        assertEquals(20 to 5, terminalSize(10f, 10f, 24f, 50f))
    }
}
