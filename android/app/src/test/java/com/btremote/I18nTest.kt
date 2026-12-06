package com.btremote

import com.btremote.i18n.I18n
import com.btremote.i18n.Language
import com.btremote.i18n.t
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Test
import java.util.Locale

class I18nTest {
    private val saved = Locale.getDefault()

    @After
    fun restore() {
        Locale.setDefault(saved)
        I18n.apply(Language.SR)
    }

    @Test
    fun chosenLanguage() {
        I18n.apply(Language.EN)
        assertEquals("Sound", t("Zvuk", "Sound"))
        I18n.apply(Language.SR)
        assertEquals("Zvuk", t("Zvuk", "Sound"))
    }

    @Test
    fun systemLanguage() {
        Locale.setDefault(Locale.forLanguageTag("sr-Latn-RS"))
        I18n.apply(Language.SYSTEM)
        assertEquals("Zvuk", t("Zvuk", "Sound"))
        Locale.setDefault(Locale.forLanguageTag("bs-BA"))
        I18n.apply(Language.SYSTEM)
        assertEquals("Zvuk", t("Zvuk", "Sound"))
        Locale.setDefault(Locale.forLanguageTag("de-DE"))
        I18n.apply(Language.SYSTEM)
        assertEquals("Sound", t("Zvuk", "Sound"))
    }
}
