package com.btremote.connection

import com.btremote.protocol.Incoming
import com.btremote.protocol.RemoteClient
import kotlinx.coroutines.flow.Flow
import kotlinx.serialization.json.JsonObject

/** Ono što ekrani funkcionalnosti vide: pozivi akcija na PC-u i događaji sa PC-a. */
interface Remote {
    /** Baca RemoteException (npr. not_connected, timeout, bad_args, failed...). */
    suspend fun call(
        action: String,
        args: JsonObject = JsonObject(emptyMap()),
        timeoutMs: Long = RemoteClient.DEFAULT_TIMEOUT_MS,
    ): JsonObject

    /** Događaji sa PC-a (npr. youtube.state). Preživljavaju ponovno spajanje. */
    val events: Flow<Incoming.Event>

    /** Javi se odmah ako je veza tu, i opet pri svakoj novoj vezi (ponovno spajanje, prelazak na Wi-Fi). */
    val connections: Flow<Unit>
}
