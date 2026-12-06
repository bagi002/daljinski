package com.btremote.i18n

import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import java.util.Locale

/** Jezik aplikacije iz podešavanja. */
enum class Language { SYSTEM, SR, EN }

/**
 * Prevod: tekst se piše na mjestu gdje se koristi, na oba jezika — t("Zvuk", "Sound").
 * Izbor jezika je Compose stanje, pa se ekrani odmah prevedu kad se promijeni.
 */
object I18n {
    var english by mutableStateOf(false)
        private set

    fun apply(language: Language) {
        english = when (language) {
            Language.SR -> false
            Language.EN -> true
            Language.SYSTEM -> Locale.getDefault().language !in SOUTH_SLAVIC
        }
    }

    /** Jezici telefona za koje je srpski razumljiviji od engleskog. */
    private val SOUTH_SLAVIC = setOf("sr", "bs", "hr", "sh", "cnr", "sl", "mk")
}

/** Tekst na trenutnom jeziku. */
fun t(sr: String, en: String): String = if (I18n.english) en else sr
