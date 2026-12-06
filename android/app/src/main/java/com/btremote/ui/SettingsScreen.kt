package com.btremote.ui

import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.OpenInNew
import androidx.compose.material.icons.filled.BugReport
import androidx.compose.material.icons.filled.Computer
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.btremote.App
import com.btremote.BuildConfig
import com.btremote.ThemeMode
import com.btremote.connection.ConnectionState
import com.btremote.i18n.Language
import com.btremote.i18n.t
import com.btremote.update.AppUpdater
import com.btremote.update.GITHUB_REPO
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.SectionTitle

/** Podešavanja: tema, jezik, dugmad za jačinu, ažuriranja, računar i podaci o aplikaciji. */
@Composable
fun SettingsScreen(app: App, onChooseDevice: () -> Unit, onReport: () -> Unit, onBack: () -> Unit) {
    val settings = app.settings
    val theme by settings.theme.collectAsStateWithLifecycle()
    val dynamicColor by settings.dynamicColor.collectAsStateWithLifecycle()
    val language by settings.language.collectAsStateWithLifecycle()
    val hwKeys by settings.hardwareVolumeKeys.collectAsStateWithLifecycle()
    val state by app.connection.state.collectAsStateWithLifecycle()
    val available by app.updater.available.collectAsStateWithLifecycle()
    val check by app.updater.check.collectAsStateWithLifecycle()
    val context = LocalContext.current

    FeatureScaffold(t("Podešavanja", "Settings"), onBack) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            SectionTitle(t("Tema", "Theme"))
            Choice(
                listOf(ThemeMode.SYSTEM to t("Kao telefon", "System"), ThemeMode.LIGHT to t("Svijetla", "Light"), ThemeMode.DARK to t("Tamna", "Dark")),
                theme,
                settings::setTheme,
            )
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
                Toggle(
                    t("Boje iz pozadine telefona", "Colors from wallpaper"),
                    t("Isključeno: plave boje RCLin-a", "Off: RCLin's own blue colors"),
                    dynamicColor,
                    settings::setDynamicColor,
                )
            }

            SectionTitle(t("Jezik", "Language"))
            Choice(
                listOf(Language.SYSTEM to t("Kao telefon", "System"), Language.SR to "Srpski", Language.EN to "English"),
                language,
                settings::setLanguage,
            )

            SectionTitle(t("Upravljanje", "Controls"))
            Toggle(
                t("Dugmad za jačinu na telefonu", "Phone volume buttons"),
                t("Dok je aplikacija otvorena, mijenjaju zvuk računara", "While the app is open, they change the computer's volume"),
                hwKeys,
                settings::setHardwareVolumeKeys,
            )

            SectionTitle(t("Računar", "Computer"))
            val s = state
            Info(
                if (s is ConnectionState.Connected) s.hostname else t("Nije spojen", "Not connected"),
                if (s is ConnectionState.Connected) {
                    if (s.wifi) t("Spojeno preko Wi‑Fi-ja", "Connected over Wi‑Fi") else t("Spojeno preko Bluetooth-a", "Connected over Bluetooth")
                } else {
                    null
                },
            )
            val wifiProblem by app.connection.wifiProblem.collectAsStateWithLifecycle()
            if (s is ConnectionState.Connected && !s.wifi && wifiProblem != null) {
                Info(t("Zašto nije Wi‑Fi", "Why not Wi‑Fi"), wifiProblem)
            }
            OutlinedButton(onClick = onChooseDevice) {
                Icon(Icons.Filled.Computer, contentDescription = null)
                Text("  " + t("Promijeni računar", "Change computer"))
            }

            SectionTitle(t("Ažuriranja", "Updates"))
            val a = available
            Info(
                t("Verzija aplikacije: ", "App version: ") + BuildConfig.VERSION_NAME,
                when {
                    a != null -> t("Dostupna je nova verzija ${a.version} (traka na početnom ekranu).", "Version ${a.version} is available (see the home screen).")
                    check == AppUpdater.Check.UpToDate -> t("Imaš najnoviju verziju.", "You have the latest version.")
                    check == AppUpdater.Check.Failed -> t("Provjera nije uspjela. Ima li telefon internet?", "Check failed. Is the phone online?")
                    else -> t("Provjerava se sama, najviše jednom na sat.", "Checked automatically, at most once an hour.")
                },
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (a != null) {
                    Button(onClick = { app.updater.downloadAndInstall() }) { Text(t("Preuzmi ${a.version}", "Download ${a.version}")) }
                } else {
                    OutlinedButton(onClick = { app.updater.checkIfDue(force = true) }, enabled = check != AppUpdater.Check.Running) {
                        if (check == AppUpdater.Check.Running) {
                            CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                        } else {
                            Icon(Icons.Filled.Refresh, contentDescription = null)
                        }
                        Text("  " + t("Provjeri sada", "Check now"))
                    }
                }
            }

            SectionTitle(t("Prijava i prijedlozi", "Report & suggest"))
            Info(
                t("Našao si grešku ili imaš ideju?", "Found a bug or have an idea?"),
                t("Pošalji je pravo na GitHub, uz logove ako treba.", "Send it straight to GitHub, with logs if needed."),
            )
            OutlinedButton(onClick = onReport) {
                Icon(Icons.Filled.BugReport, contentDescription = null)
                Text("  " + t("Prijavi grešku ili predloži", "Report a bug or suggest"))
            }

            SectionTitle(t("O aplikaciji", "About"))
            Info(
                "RCLin ${BuildConfig.VERSION_NAME}",
                t("Upravljanje računarom sa telefona preko Bluetooth-a i Wi‑Fi-ja.", "Control your computer from your phone over Bluetooth and Wi‑Fi."),
            )
            OutlinedButton(onClick = {
                runCatching {
                    context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://github.com/$GITHUB_REPO")))
                }
            }) {
                Icon(Icons.AutoMirrored.Filled.OpenInNew, contentDescription = null)
                Text("  GitHub")
            }
        }
    }
}

@Composable
private fun <T> Choice(options: List<Pair<T, String>>, selected: T, onSelect: (T) -> Unit) {
    SingleChoiceSegmentedButtonRow(Modifier.fillMaxWidth()) {
        options.forEachIndexed { i, (value, label) ->
            SegmentedButton(
                selected = value == selected,
                onClick = { onSelect(value) },
                shape = SegmentedButtonDefaults.itemShape(i, options.size),
            ) { Text(label, maxLines = 1) }
        }
    }
}

@Composable
private fun Toggle(title: String, subtitle: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    ListItem(
        colors = ListItemDefaults.colors(containerColor = Color.Transparent),
        headlineContent = { Text(title) },
        supportingContent = { Text(subtitle) },
        trailingContent = { Switch(checked = checked, onCheckedChange = onChange) },
    )
}

@Composable
private fun Info(title: String, subtitle: String?) {
    Column(Modifier.padding(vertical = 4.dp)) {
        Text(title, style = MaterialTheme.typography.bodyLarge)
        if (subtitle != null) {
            Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
