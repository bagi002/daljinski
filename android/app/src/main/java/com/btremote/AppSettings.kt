package com.btremote

import android.content.Context
import com.btremote.i18n.I18n
import com.btremote.i18n.Language
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Tema: kao telefon, uvijek svijetla ili uvijek tamna. */
enum class ThemeMode { SYSTEM, LIGHT, DARK }

/** Korisnička podešavanja aplikacije. */
class AppSettings(context: Context) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    private val _hardwareVolumeKeys = MutableStateFlow(prefs.getBoolean(KEY_HW_VOLUME, true))
    /** Fizička dugmad za jačinu na telefonu mijenjaju zvuk računara dok je aplikacija otvorena. */
    val hardwareVolumeKeys: StateFlow<Boolean> = _hardwareVolumeKeys.asStateFlow()

    private val _theme = MutableStateFlow(enumPref(KEY_THEME, ThemeMode.SYSTEM))
    val theme: StateFlow<ThemeMode> = _theme.asStateFlow()

    private val _dynamicColor = MutableStateFlow(prefs.getBoolean(KEY_DYNAMIC_COLOR, true))
    /** Boje iz pozadine telefona (Material You, Android 12+). */
    val dynamicColor: StateFlow<Boolean> = _dynamicColor.asStateFlow()

    private val _language = MutableStateFlow(enumPref(KEY_LANGUAGE, Language.SR))
    val language: StateFlow<Language> = _language.asStateFlow()

    init {
        I18n.apply(_language.value)
    }

    fun setHardwareVolumeKeys(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_HW_VOLUME, enabled).apply()
        _hardwareVolumeKeys.value = enabled
    }

    fun setTheme(mode: ThemeMode) {
        prefs.edit().putString(KEY_THEME, mode.name).apply()
        _theme.value = mode
    }

    fun setDynamicColor(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_DYNAMIC_COLOR, enabled).apply()
        _dynamicColor.value = enabled
    }

    fun setLanguage(language: Language) {
        prefs.edit().putString(KEY_LANGUAGE, language.name).apply()
        _language.value = language
        I18n.apply(language)
    }

    private inline fun <reified E : Enum<E>> enumPref(key: String, default: E): E =
        prefs.getString(key, null)?.let { name -> enumValues<E>().firstOrNull { it.name == name } } ?: default

    private companion object {
        const val KEY_HW_VOLUME = "hardware_volume_keys"
        const val KEY_THEME = "theme"
        const val KEY_DYNAMIC_COLOR = "dynamic_color"
        const val KEY_LANGUAGE = "language"
    }
}
