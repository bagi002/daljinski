package com.btremote

import com.btremote.i18n.t
import android.Manifest
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.content.BroadcastReceiver
import android.content.Context
import android.content.IntentFilter
import android.content.Intent
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.core.content.ContextCompat
import androidx.lifecycle.compose.LifecycleResumeEffect
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.btremote.connection.ConnectionState
import com.btremote.features.FeatureRegistry
import com.btremote.ui.ConnectScreen
import com.btremote.ui.HomeScreen
import com.btremote.ui.components.LocalSnackbar
import com.btremote.ui.theme.DaljinskiTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val volumeKeyBusy = java.util.concurrent.atomic.AtomicBoolean(false)

    /** Fizička dugmad za jačinu mijenjaju zvuk računara (ako je uključeno i spojeno). */
    override fun dispatchKeyEvent(event: android.view.KeyEvent): Boolean {
        val code = event.keyCode
        if (code == android.view.KeyEvent.KEYCODE_VOLUME_UP || code == android.view.KeyEvent.KEYCODE_VOLUME_DOWN) {
            val app = application as App
            val state = app.connection.state.value
            if (app.settings.hardwareVolumeKeys.value && state is ConnectionState.Connected && "volume" in state.modules) {
                // Držanje dugmeta šalje ponavljanja; novi zahtjev ide tek kad prethodni završi.
                if (event.action == android.view.KeyEvent.ACTION_DOWN && volumeKeyBusy.compareAndSet(false, true)) {
                    app.appScope.launch {
                        try {
                            if (code == android.view.KeyEvent.KEYCODE_VOLUME_UP) {
                                com.btremote.features.volume.VolumeStore.up(app.connection)
                            } else {
                                com.btremote.features.volume.VolumeStore.down(app.connection)
                            }
                        } catch (_: Exception) {
                        } finally {
                            volumeKeyBusy.set(false)
                        }
                    }
                }
                return true
            }
        }
        return super.dispatchKeyEvent(event)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val app = application as App
        setContent {
            val themeMode by app.settings.theme.collectAsStateWithLifecycle()
            val dynamicColor by app.settings.dynamicColor.collectAsStateWithLifecycle()
            val dark = com.btremote.ui.theme.isDark(themeMode)
            // Ikone u statusnoj traci prate izabranu temu, ne samo temu telefona.
            LaunchedEffect(dark) {
                val style = androidx.activity.SystemBarStyle.auto(
                    android.graphics.Color.TRANSPARENT, android.graphics.Color.TRANSPARENT,
                ) { dark }
                enableEdgeToEdge(statusBarStyle = style, navigationBarStyle = style)
            }
            DaljinskiTheme(dark = dark, dynamicColor = dynamicColor) {
                val snackbar = remember { SnackbarHostState() }
                CompositionLocalProvider(LocalSnackbar provides snackbar) {
                    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.background) {
                        Box(Modifier.fillMaxSize()) {
                            AppNavigation(app)
                            SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter).navigationBarsPadding())
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun AppNavigation(app: App) {
    val connection = app.connection
    val state by connection.state.collectAsStateWithLifecycle()
    val nav = rememberNavController()
    val context = androidx.compose.ui.platform.LocalContext.current

    val activity = context as ComponentActivity
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) {
            connection.restart()
        } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S &&
            !activity.shouldShowRequestPermissionRationale(Manifest.permission.BLUETOOTH_CONNECT)
        ) {
            // Sistem više ne prikazuje prozor (odbijeno ranije): otvori podešavanja aplikacije.
            openAppSettings(context)
        }
    }
    val enableBtLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) {
        connection.restart()
    }
    val requestPermission = {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            permissionLauncher.launch(Manifest.permission.BLUETOOTH_CONNECT)
        }
    }

    // Prvo pokretanje: odmah zatraži dozvolu; bez izabranog računara otvori izbor.
    var askedPermission by rememberSaveable { mutableStateOf(false) }
    var openedChooser by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(state) {
        if (state == ConnectionState.NeedsPermission && !askedPermission) {
            askedPermission = true
            requestPermission()
        }
        if (state == ConnectionState.NoDevice && !openedChooser) {
            openedChooser = true
            // Tačno jedan upareni računar sa daljinskim: spoji se odmah, bez biranja.
            val ready = app.bluetooth.pairedDevices().filter { it.hasRemoteService }
            if (ready.size == 1) connection.selectDevice(ready[0].address) else nav.navigate("connect")
        }
    }

    // Povratak iz podešavanja: ako je dozvola sada data, spoji se odmah.
    LifecycleResumeEffect(state) {
        if (state == ConnectionState.NeedsPermission && app.bluetooth.hasPermission()) connection.restart()
        onPauseOrDispose { }
    }

    val route = nav.currentBackStackEntryAsState().value?.destination?.route
    Column(Modifier.fillMaxSize()) {
        // Na ekranima funkcionalnosti traka upozorenja kad veza ne radi.
        AnimatedVisibility(route?.startsWith("feature/") == true && state !is ConnectionState.Connected) {
            ReconnectBanner(state)
        }
        NavHost(nav, startDestination = "home", modifier = Modifier.weight(1f)) {
            composable("home") {
                HomeScreen(
                    state = state,
                    remote = connection,
                    onOpenFeature = { nav.navigate("feature/${it.id}") },
                    onOpenDeveloper = { nav.navigate("developer") },
                    onOpenSettings = { nav.navigate("settings") },
                    onReport = { nav.navigate("report") },
                    onChooseDevice = { nav.navigate("connect") },
                    onRequestPermission = requestPermission,
                    onEnableBluetooth = { enableBtLauncher.launch(Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE)) },
                    onRetry = { connection.restart() },
                )
            }
            composable("connect") {
                var devices by remember { mutableStateOf(app.bluetooth.pairedDevices()) }
                LifecycleResumeEffect(Unit) {
                    devices = app.bluetooth.pairedDevices() // osvježi kad se vratiš iz podešavanja
                    app.bluetooth.refreshServices()
                    onPauseOrDispose { }
                }
                // Odgovori na SDP upit (refreshServices) stižu kao ACTION_UUID.
                DisposableEffect(Unit) {
                    val receiver = object : BroadcastReceiver() {
                        override fun onReceive(c: Context, intent: Intent) {
                            devices = app.bluetooth.pairedDevices()
                        }
                    }
                    ContextCompat.registerReceiver(
                        context, receiver, IntentFilter(BluetoothDevice.ACTION_UUID), ContextCompat.RECEIVER_EXPORTED,
                    )
                    onDispose { context.unregisterReceiver(receiver) }
                }
                ConnectScreen(
                    devices = devices,
                    selectedAddress = connection.selectedAddress,
                    onSelect = {
                        connection.selectDevice(it.address)
                        nav.popBackStack("home", inclusive = false)
                    },
                    onRefresh = {
                        devices = app.bluetooth.pairedDevices()
                        app.bluetooth.refreshServices()
                    },
                    onOpenBluetoothSettings = { context.startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS)) },
                    onBack = { nav.popBackStack() },
                )
            }
            composable("developer") {
                com.btremote.ui.DeveloperScreen(
                    state,
                    onOpen = { nav.navigate("feature/${it.id}") },
                    onBack = { nav.popBackStack() },
                )
            }
            composable("settings") {
                com.btremote.ui.SettingsScreen(
                    app,
                    onChooseDevice = { nav.navigate("connect") },
                    onReport = { nav.navigate("report") },
                    onBack = { nav.popBackStack() },
                )
            }
            composable("report") {
                com.btremote.ui.ReportScreen(app) { nav.popBackStack() }
            }
            composable("feature/{id}") { entry ->
                val feature = FeatureRegistry.byId(entry.arguments?.getString("id").orEmpty())
                if (feature == null) {
                    LaunchedEffect(Unit) { nav.popBackStack() }
                } else {
                    feature.Screen(connection) { nav.popBackStack() }
                }
            }
        }
    }
}

private fun openAppSettings(context: android.content.Context) {
    context.startActivity(
        Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, android.net.Uri.fromParts("package", context.packageName, null))
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
    )
}

@Composable
private fun ReconnectBanner(state: ConnectionState) {
    val text = when (state) {
        is ConnectionState.Waiting -> t("Veza prekinuta, novi pokušaj za ${state.retryInS} s", "Connection lost, retrying in ${state.retryInS} s")
        is ConnectionState.Connecting -> t("Spajam se na ${state.deviceName}…", "Connecting to ${state.deviceName}…")
        ConnectionState.BluetoothOff -> t("Bluetooth je isključen", "Bluetooth is off")
        else -> t("Nisi spojen na računar", "Not connected to the computer")
    }
    Surface(color = MaterialTheme.colorScheme.errorContainer, modifier = Modifier.fillMaxWidth()) {
        Row(
            Modifier.statusBarsPadding().padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            if (state is ConnectionState.Connecting) {
                CircularProgressIndicator(Modifier.size(16.dp).padding(end = 0.dp), strokeWidth = 2.dp)
                Text("  ")
            }
            Text(text, color = MaterialTheme.colorScheme.onErrorContainer)
        }
    }
}
