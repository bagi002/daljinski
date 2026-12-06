package com.btremote.connection

import com.btremote.i18n.t
import android.Manifest
import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothClass
import android.bluetooth.BluetoothManager
import android.content.Context
import android.content.pm.PackageManager
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.os.Build
import com.btremote.bluetooth.RfcommTransport
import com.btremote.protocol.Protocol
import com.btremote.protocol.Transport
import com.btremote.wifi.TlsTransport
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

    private val connectivity = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager

    /** Wi-Fi (ili Ethernet) mreža telefona, i kad Android za internet koristi mobilne podatke. */
    private fun wifiNetwork(): Network? = try {
        @Suppress("DEPRECATION")
        connectivity.allNetworks.firstOrNull { n ->
            connectivity.getNetworkCapabilities(n)?.let {
                it.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) || it.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET)
            } == true
        }
    } catch (_: SecurityException) {
        null
    }

    override fun onWifi(): Boolean = wifiNetwork() != null

    override suspend fun connectWifi(host: String, port: Int, certSha256: String): Transport {
        val network = wifiNetwork() ?: throw IOException(t("telefon nije na Wi-Fi mreži", "the phone is not on Wi-Fi"))
        return TlsTransport.connect(host, port, certSha256, network.socketFactory)
    }

    override suspend fun connect(address: String): Transport {
        val a = adapter ?: throw IOException(t("telefon nema Bluetooth", "the phone has no Bluetooth"))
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

    /**
     * Ponovo pita upareni računare koje servise nude (SDP). Lista servisa koju Android
     * pamti zna biti stara, npr. ako je računar uparen prije instalacije daljinskog.
     * Rezultat stiže kao BluetoothDevice.ACTION_UUID.
     */
    @SuppressLint("MissingPermission")
    fun refreshServices() {
        val a = adapter ?: return
        if (!hasPermission()) return
        a.bondedDevices.orEmpty()
            .filter { it.bluetoothClass?.majorDeviceClass == BluetoothClass.Device.Major.COMPUTER }
            .filter { d -> d.uuids.orEmpty().none { it.uuid == Protocol.SERVICE_UUID } }
            .forEach { runCatching { it.fetchUuidsWithSdp() } }
    }
}

class PrefsDeviceStore(context: Context) : DeviceStore {
    private val prefs = context.getSharedPreferences("connection", Context.MODE_PRIVATE)
    override var address: String?
        get() = prefs.getString("device_address", null)
        set(value) = prefs.edit().putString("device_address", value).apply()

    override fun wifiInfo(address: String): WifiInfo? = WifiInfo.fromJson(prefs.getString("wifi_$address", null))

    override fun saveWifiInfo(address: String, info: WifiInfo?) {
        prefs.edit().apply { if (info == null) remove("wifi_$address") else putString("wifi_$address", info.toJson()) }.apply()
    }
}
