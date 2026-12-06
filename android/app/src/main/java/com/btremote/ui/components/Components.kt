package com.btremote.ui.components

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.unit.dp
import com.btremote.protocol.RemoteException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.launch

/** Globalni snackbar za poruke o greškama (postavlja ga MainActivity). */
val LocalSnackbar = staticCompositionLocalOf<SnackbarHostState> { error("LocalSnackbar nije postavljen") }

/** Pokreće akciju na PC-u; greška se prikaže u snackbar-u. Vraća false ako nije uspjela. */
class ActionRunner(private val scope: CoroutineScope, private val snackbar: SnackbarHostState) {
    fun run(block: suspend () -> Unit) {
        scope.launch { runNow(block) }
    }

    suspend fun runNow(block: suspend () -> Unit): Boolean = try {
        block()
        true
    } catch (e: CancellationException) {
        throw e
    } catch (e: RemoteException) {
        showError(e.message ?: e.code)
        false
    } catch (e: Exception) {
        showError(e.message ?: e.javaClass.simpleName)
        false
    }

    fun showError(message: String) {
        scope.launch {
            snackbar.currentSnackbarData?.dismiss()
            snackbar.showSnackbar(message)
        }
    }
}

@Composable
fun rememberActionRunner(): ActionRunner {
    val scope = rememberCoroutineScope()
    val snackbar = LocalSnackbar.current
    return remember(scope, snackbar) { ActionRunner(scope, snackbar) }
}

/**
 * Dugme koje šalje akciju na PC: vibrira, dok traje prikazuje krug, i (ako
 * allowRepeat=false) ne može se pritisnuti ponovo dok prethodni poziv ne završi.
 */
@Composable
fun RemoteButton(
    text: String,
    onClick: suspend () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
    enabled: Boolean = true,
    allowRepeat: Boolean = true,
    tonal: Boolean = false,
    contentPadding: PaddingValues = ButtonDefaults.ContentPadding,
) {
    val runner = rememberActionRunner()
    val haptic = LocalHapticFeedback.current
    var busy by remember { mutableStateOf(false) }
    val click: () -> Unit = {
        haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
        if (allowRepeat || !busy) {
            busy = true
            runner.run {
                try {
                    onClick()
                } finally {
                    busy = false
                }
            }
        }
    }
    val content: @Composable () -> Unit = {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.size(20.dp), contentAlignment = Alignment.Center) {
                when {
                    busy && !allowRepeat -> CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp)
                    icon != null -> Icon(icon, contentDescription = null)
                }
            }
            if (text.isNotEmpty()) Text(text)
        }
    }
    val isEnabled = enabled && (allowRepeat || !busy)
    if (tonal) {
        FilledTonalButton(click, modifier, enabled = isEnabled, contentPadding = contentPadding) { content() }
    } else {
        Button(click, modifier, enabled = isEnabled, contentPadding = contentPadding) { content() }
    }
}

/** Okruglo dugme sa ikonicom za kontrole (pauza, premotavanje, +/-). */
@Composable
fun RemoteIconButton(
    icon: ImageVector,
    contentDescription: String,
    onClick: suspend () -> Unit,
    modifier: Modifier = Modifier,
    size: androidx.compose.ui.unit.Dp = 64.dp,
    primary: Boolean = false,
    enabled: Boolean = true,
) {
    val runner = rememberActionRunner()
    val haptic = LocalHapticFeedback.current
    val colors = if (primary) {
        androidx.compose.material3.IconButtonDefaults.filledIconButtonColors()
    } else {
        androidx.compose.material3.IconButtonDefaults.filledTonalIconButtonColors()
    }
    androidx.compose.material3.FilledIconButton(
        onClick = {
            haptic.performHapticFeedback(HapticFeedbackType.TextHandleMove)
            runner.run { onClick() }
        },
        modifier = modifier.size(size),
        enabled = enabled,
        colors = colors,
    ) {
        Icon(icon, contentDescription = contentDescription, modifier = Modifier.size(size * 0.5f))
    }
}

/** Mali naslov sekcije unutar ekrana. */
@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(
        text,
        style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = modifier.padding(top = 8.dp, bottom = 4.dp),
    )
}

@Composable
fun ConfirmDialog(
    title: String,
    text: String,
    confirmText: String,
    onConfirm: () -> Unit,
    onDismiss: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = { Text(text) },
        confirmButton = {
            TextButton(onClick = { onDismiss(); onConfirm() }) { Text(confirmText) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(t("Odustani", "Cancel")) } },
    )
}

/** Standardni okvir ekrana funkcionalnosti: naslov i dugme nazad. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun FeatureScaffold(
    title: String,
    onBack: () -> Unit,
    actions: @Composable androidx.compose.foundation.layout.RowScope.() -> Unit = {},
    content: @Composable (PaddingValues) -> Unit,
) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(title) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = t("Nazad", "Back"))
                    }
                },
                actions = actions,
            )
        },
        content = content,
    )
}

/** Privremeni sadržaj ekrana koji se pravi u sljedećem tasku. */
@Composable
fun ComingSoon(title: String, onBack: () -> Unit) {
    FeatureScaffold(title, onBack) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text(t("Ovaj ekran stiže u sljedećem koraku.", "This screen is coming soon."), style = MaterialTheme.typography.bodyLarge)
        }
    }
}
