package com.btremote

import android.app.Application
import androidx.lifecycle.DefaultLifecycleObserver
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.ProcessLifecycleOwner
import com.btremote.connection.AndroidBluetooth
import com.btremote.connection.ConnectionManager
import com.btremote.connection.PrefsDeviceStore
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/** Ručni DI: jedan ConnectionManager za cijelu aplikaciju. */
class App : Application() {
    val appScope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    lateinit var bluetooth: AndroidBluetooth
        private set
    lateinit var connection: ConnectionManager
        private set
    lateinit var settings: AppSettings
        private set
    lateinit var updater: com.btremote.update.AppUpdater
        private set

    private var pendingStop: Job? = null

    override fun onCreate() {
        super.onCreate()
        AppLog.installCrashHandler(this)
        settings = AppSettings(this)
        updater = com.btremote.update.AppUpdater(this, BuildConfig.VERSION_NAME, appScope)
        bluetooth = AndroidBluetooth(this)
        connection = ConnectionManager(bluetooth, PrefsDeviceStore(this), appScope, BuildConfig.VERSION_NAME)
        holdLowLatencyWifiWhileConnected()
        com.btremote.update.UpdateWatcher(connection, updater, appScope).start()
        appScope.launch {
            connection.state.collect { s ->
                AppLog.add(
                    "veza: " + when (s) {
                        is com.btremote.connection.ConnectionState.Connected -> "spojeno (${if (s.wifi) "Wi-Fi" else "Bluetooth"}, servis: ${s.modules.keys.sorted().joinToString(",")})"
                        is com.btremote.connection.ConnectionState.Connecting -> "spajam se (pokušaj ${s.attempt})"
                        is com.btremote.connection.ConnectionState.Waiting -> "nije uspjelo, novi pokušaj za ${s.retryInS} s: ${s.error}"
                        else -> s.javaClass.simpleName
                    },
                )
            }
        }
        appScope.launch { connection.wifiProblem.collect { if (it != null) AppLog.add("Wi-Fi: $it") } }

        // Veza radi dok je aplikacija u prvom planu, i još 30 s nakon što ode u pozadinu.
        ProcessLifecycleOwner.get().lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                pendingStop?.cancel()
                connection.start()
                updater.checkIfDue()
            }

            override fun onStop(owner: LifecycleOwner) {
                pendingStop = appScope.launch {
                    delay(BACKGROUND_GRACE_MS)
                    connection.stop()
                }
            }
        })
    }

    /**
     * Android u štednji energije zadržava Wi-Fi pakete i do nekoliko stotina ms, pa miš
     * trza, a pokušaj prelaska sa Bluetooth-a na Wi-Fi ne uspije. Dok se spajamo ili smo
     * spojeni (bilo kako), držimo Wi-Fi u režimu niskog kašnjenja (sistem ga ionako poštuje samo dok je
     * aplikacija u prvom planu).
     */
    private fun holdLowLatencyWifiWhileConnected() {
        val wifi = applicationContext.getSystemService(android.content.Context.WIFI_SERVICE) as android.net.wifi.WifiManager
        val mode = if (android.os.Build.VERSION.SDK_INT >= android.os.Build.VERSION_CODES.Q) {
            android.net.wifi.WifiManager.WIFI_MODE_FULL_LOW_LATENCY
        } else {
            @Suppress("DEPRECATION")
            android.net.wifi.WifiManager.WIFI_MODE_FULL_HIGH_PERF
        }
        val lock = wifi.createWifiLock(mode, "daljinski:niska-latencija").apply { setReferenceCounted(false) }
        appScope.launch {
            connection.state.collect { s ->
                // i dok se tek spajamo: prvi pokušaj ide preko Wi-Fi-ja, a uspavan Wi-Fi ga obori
                val active = s is com.btremote.connection.ConnectionState.Connected ||
                    s is com.btremote.connection.ConnectionState.Connecting ||
                    s is com.btremote.connection.ConnectionState.Waiting
                runCatching { if (active) lock.acquire() else if (lock.isHeld) lock.release() }
            }
        }
    }

    companion object {
        const val BACKGROUND_GRACE_MS = 30_000L
    }
}
