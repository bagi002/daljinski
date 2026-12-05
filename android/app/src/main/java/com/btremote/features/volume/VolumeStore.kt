package com.btremote.features.volume

import com.btremote.connection.Remote
import com.btremote.protocol.bool
import com.btremote.protocol.int
import com.btremote.protocol.jsonArgs
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.JsonObject

/** [max] je 150 kad je u Ubuntu-u uključeno „Pojačanje iznad 100%“, inače 100. */
data class VolumeInfo(val level: Int, val muted: Boolean, val max: Int = 100)

/**
 * Jačina zvuka na računaru, zajednička za ekran Zvuk, traku na početnom ekranu i
 * fizička dugmad telefona. Svaka akcija vraća novo stanje sa PC-a.
 */
object VolumeStore {
    const val STEP = 5

    private val _state = MutableStateFlow<VolumeInfo?>(null)
    val state: StateFlow<VolumeInfo?> = _state.asStateFlow()

    private fun update(data: JsonObject) {
        _state.value = VolumeInfo(data.int("level") ?: 0, data.bool("muted") ?: false, (data.int("max") ?: 100).coerceIn(100, 150))
    }

    suspend fun refresh(remote: Remote) = update(remote.call("volume.get"))
    suspend fun up(remote: Remote) = update(remote.call("volume.up", jsonArgs("step" to STEP)))
    suspend fun down(remote: Remote) = update(remote.call("volume.down", jsonArgs("step" to STEP)))
    suspend fun toggleMute(remote: Remote) = update(remote.call("volume.mute"))
    suspend fun set(remote: Remote, level: Int) = update(remote.call("volume.set", jsonArgs("level" to level.coerceIn(0, _state.value?.max ?: 100))))
}
