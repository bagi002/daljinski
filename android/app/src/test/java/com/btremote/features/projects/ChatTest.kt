package com.btremote.features.projects

import androidx.compose.ui.graphics.Color
import org.junit.Assert.assertEquals
import org.junit.Test

class ChatTest {
    @Test
    fun codeBlocksAreSeparated() {
        val blocks = markdownBlocks("Evo:\n```kotlin\nval x = 1\n```\nGotovo.")
        assertEquals(listOf(MdBlock.Para("Evo:"), MdBlock.Code("val x = 1"), MdBlock.Para("Gotovo.")), blocks)
        // nezatvoren blok koda (tekst još stiže) ostaje kod
        assertEquals(listOf(MdBlock.Code("a\nb")), markdownBlocks("```\na\nb"))
    }

    @Test
    fun inlineMarkersAreRemoved() {
        assertEquals("Naslov\nOvo je bitno i kod.", inlineMarkdown("## Naslov\nOvo je **bitno** i `kod`.", Color.Gray).text)
        assertEquals("a ** b", inlineMarkdown("a ** b", Color.Gray).text)
    }

    @Test
    fun upsertReplacesById() {
        val list = mutableListOf(ChatItem("1", "tool", status = "running"))
        list.upsert(ChatItem("1", "tool", status = "done"))
        list.upsert(ChatItem("2", "text", text = "x"))
        assertEquals(listOf("done", ""), list.map { it.status })
    }
}
