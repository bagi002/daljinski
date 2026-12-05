package com.btremote.protocol

import kotlinx.coroutines.flow.Flow

/** Spojena veza do PC-a koja prenosi linije teksta (Bluetooth RFCOMM, ili lažna u testovima). */
interface Transport {
    /** Dolazne linije. Završava se kad se veza zatvori, baca izuzetak kad pukne. Samo jedan sakupljač. */
    val incoming: Flow<String>

    /** Šalje jednu liniju (bez \n). Baca IOException ako veza ne radi. */
    suspend fun send(line: String)

    fun close()
}
