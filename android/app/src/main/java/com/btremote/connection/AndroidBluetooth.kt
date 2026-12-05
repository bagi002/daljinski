package com.btremote.connection

import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import com.btremote.bluetooth.RfcommTransport
import com.btremote.protocol.Protocol
import com.btremote.protocol.Transport
import java.io.IOException

/** Upareni uređaj za listu na ekranu "Izaberi računar". */
data class PairedDevice(val address: String, val name: String, val hasRemoteService: Boolean)

/** Pravi Android Bluetooth (implementacija BluetoothEnv). */
class AndroidBluetooth(private val context: Context) : BluetoothEnv {
    private val adapter: BluetoothAdapter? =
        (context.getSystemService(Context.BLUETOOTH_SERVICE) as BluetoothManager).adapter

    override fun hasPermission(): Boolean =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.S ||
            context.checkSelfPermission(Manifest.permission.BLUETOOTH_CONNECT) == PackageManager.PERMISSION_GRANTED

    override fun isEnabled(): Boolean = adapter?.isEnabled == true

    @SuppressLint("MissingPermission")
    override fun deviceName(address: String): String =
        if (hasPermission()) adapter?.getRemoteDevice(address)?.name ?: address else address

    override suspend fun connect(address: String): Transport {
        val a = adapter ?: throw IOException("telefon nema Bluetooth")
        return RfcommTransport.connect(a, a.getRemoteDevice(address))
    }

    /** Upareni uređaji; oni koji (po zadnjem SDP-u) imaju naš servis idu prvi. */
    @SuppressLint("MissingPermission")
    fun pairedDevices(): List<PairedDevice> {
        val a = adapter ?: return emptyList()
        if (!hasPermission()) return emptyList()
        return a.bondedDevices.orEmpty().map { d ->
            val hasService = d.uuids.orEmpty().any { it.uuid == Protocol.SERVICE_UUID }
            PairedDevice(d.address, d.name ?: d.address, hasService)
        }.sortedWith(compareByDescending<PairedDevice> { it.hasRemoteService }.thenBy { it.name.lowercase() })
    }
}

class PrefsDeviceStore(context: Context) : DeviceStore {
    private val prefs = context.getSharedPreferences("connection", Context.MODE_PRIVATE)
    override var address: String?
        get() = prefs.getString("device_address", null)
        set(value) = prefs.edit().putString("device_address", value).apply()
}
