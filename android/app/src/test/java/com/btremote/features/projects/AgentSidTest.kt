package com.btremote.features.projects

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class AgentSidTest {
    @Test
    fun sidIsStableAndValidForPc() {
        val sid = agentSid("claude", "/home/x/Moj Projekat")
        assertEquals(sid, agentSid("claude", "/home/x/Moj Projekat"))
        assertTrue(Regex("^[a-z0-9-]{1,64}$").matches(sid))
        assertNotEquals(sid, agentSid("codex", "/home/x/Moj Projekat"))
        assertNotEquals(sid, agentSid("claude", "/home/x/drugi"))
    }
}
