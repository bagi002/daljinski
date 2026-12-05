package com.btremote.bluetooth

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothSocket
import com.btremote.protocol.Protocol
import com.btremote.protocol.Transport
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow
import kotlinx.coroutines.flow.flowOn
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader
import java.io.OutputStreamWriter

/** Bluetooth RFCOMM veza do PC servisa, po UUID-u servisa (PC ga objavljuje preko SDP-a). */
class RfcommTransport private constructor(private val socket: BluetoothSocket) : Transport {
    private val reader = BufferedReader(InputStreamReader(socket.inputStream, Charsets.UTF_8))
    private val writer = OutputStreamWriter(socket.outputStream, Charsets.UTF_8)
    private val writeLock = Mutex()

    override val incoming: Flow<String> = flow {
        while (true) {
            val line = reader.readLine() ?: break // null = PC je zatvorio vezu
            if (line.isNotBlank()) emit(line)
        }
    }.flowOn(Dispatchers.IO)

    override suspend fun send(line: String) {
        writeLock.withLock {
            withContext(Dispatchers.IO) {
                writer.write(line)
                writer.write("\n")
                writer.flush()
            }
        }
    }

    override fun close() {
        try {
            socket.close()
        } catch (_: IOException) {
        }
    }

    companion object {
        /** Spaja se (blokira do ~12 s ako PC nije dostupan). Baca IOException. */
        @SuppressLint("MissingPermission") // dozvolu provjerava ConnectionManager prije poziva
        suspend fun connect(adapter: BluetoothAdapter, device: BluetoothDevice): RfcommTransport =
            withContext(Dispatchers.IO) {
                // Aktivno traženje uređaja usporava spajanje. Prekid traženja na Android 12+
                // traži dozvolu BLUETOOTH_SCAN, koju ne tražimo (spajamo se samo na uparene
                // uređaje), pa se poziva samo ako je moguće i greška se ignoriše.
                try {
                    if (adapter.isDiscovering) adapter.cancelDiscovery()
                } catch (_: SecurityException) {
                }
                val socket = device.createRfcommSocketToServiceRecord(Protocol.SERVICE_UUID)
                try {
                    socket.connect()
                } catch (e: IOException) {
                    try {
                        socket.close()
                    } catch (_: IOException) {
                    }
                    throw e
                }
                RfcommTransport(socket)
            }
    }
}
