package com.btremote

import com.btremote.update.Release
import com.btremote.update.isNewer
import com.btremote.update.parseRelease
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class UpdateTest {
    @Test
    fun versions() {
        assertTrue(isNewer("v0.9.0", "0.8.1"))
        assertTrue(isNewer("0.10.0", "0.9.9"))
        assertTrue(isNewer("1.0.0", "0.99.0"))
        assertFalse(isNewer("v0.8.1", "0.8.1"))
        assertFalse(isNewer("0.8.0", "0.8.1"))
        assertFalse(isNewer("najnovije", "0.8.1"))
    }

    @Test
    fun parsesGithubRelease() {
        val json = """{"tag_name":"v0.9.0","body":"novo","assets":[
            {"name":"drugo.zip","browser_download_url":"https://github.com/bagi002/daljinski/releases/download/v0.9.0/drugo.zip"},
            {"name":"Daljinski.apk","browser_download_url":"https://github.com/bagi002/daljinski/releases/download/v0.9.0/Daljinski.apk"}]}"""
        assertEquals(
            Release("0.9.0", "https://github.com/bagi002/daljinski/releases/download/v0.9.0/Daljinski.apk", "novo"),
            parseRelease(json),
        )
    }

    @Test
    fun prefersRclinApk() {
        val base = "https://github.com/bagi002/daljinski/releases/download/v0.10.0/"
        val json = """{"tag_name":"v0.10.0","assets":[
            {"name":"Daljinski.apk","browser_download_url":"${base}Daljinski.apk"},
            {"name":"RCLin.apk","browser_download_url":"${base}RCLin.apk"}]}"""
        assertEquals(base + "RCLin.apk", parseRelease(json)!!.apkUrl)
    }

    @Test
    fun ignoresForeignApkUrlAndBadTag() {
        val foreign = """{"tag_name":"v0.9.0","assets":[{"name":"Daljinski.apk","browser_download_url":"https://zlo.example/Daljinski.apk"}]}"""
        assertNull(parseRelease(foreign)!!.apkUrl)
        assertNull(parseRelease("""{"tag_name":"nightly"}"""))
        assertNull(parseRelease("nije json"))
    }
}
