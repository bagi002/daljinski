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

    private var pendingStop: Job? = null

    override fun onCreate() {
        super.onCreate()
        settings = AppSettings(this)
        bluetooth = AndroidBluetooth(this)
        connection = ConnectionManager(bluetooth, PrefsDeviceStore(this), appScope, BuildConfig.VERSION_NAME)

        // Veza radi dok je aplikacija u prvom planu, i još 30 s nakon što ode u pozadinu.
        ProcessLifecycleOwner.get().lifecycle.addObserver(object : DefaultLifecycleObserver {
            override fun onStart(owner: LifecycleOwner) {
                pendingStop?.cancel()
                connection.start()
            }

            override fun onStop(owner: LifecycleOwner) {
                pendingStop = appScope.launch {
                    delay(BACKGROUND_GRACE_MS)
                    connection.stop()
                }
            }
        })
    }

    companion object {
        const val BACKGROUND_GRACE_MS = 30_000L
    }
}
