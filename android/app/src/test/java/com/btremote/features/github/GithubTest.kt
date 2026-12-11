package com.btremote.features.github

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GithubTest {
    @Test
    fun repoOrSearch() {
        assertTrue(looksLikeRepo("torvalds/linux"))
        assertTrue(looksLikeRepo(" bagi002/daljinski.git "))
        assertTrue(looksLikeRepo("https://github.com/a/b"))
        assertTrue(looksLikeRepo("git@github.com:a/b.git"))
        assertFalse(looksLikeRepo("linux"))
        assertFalse(looksLikeRepo("react native app"))
        assertFalse(looksLikeRepo("a/b c"))
        assertFalse(looksLikeRepo(""))
    }

    @Test
    fun starsAreShort() {
        assertEquals("950", shortCount(950))
        assertEquals("1k", shortCount(1000))
        assertEquals("105.3k", shortCount(105342))
    }
}
