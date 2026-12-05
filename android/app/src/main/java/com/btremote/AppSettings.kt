package com.btremote

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Korisnička podešavanja aplikacije. */
class AppSettings(context: Context) {
    private val prefs = context.getSharedPreferences("settings", Context.MODE_PRIVATE)

    private val _hardwareVolumeKeys = MutableStateFlow(prefs.getBoolean(KEY_HW_VOLUME, true))
    /** Fizička dugmad za jačinu na telefonu mijenjaju zvuk računara dok je aplikacija otvorena. */
    val hardwareVolumeKeys: StateFlow<Boolean> = _hardwareVolumeKeys.asStateFlow()

    fun setHardwareVolumeKeys(enabled: Boolean) {
        prefs.edit().putBoolean(KEY_HW_VOLUME, enabled).apply()
        _hardwareVolumeKeys.value = enabled
    }

    private companion object {
        const val KEY_HW_VOLUME = "hardware_volume_keys"
    }
}
