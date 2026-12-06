package com.btremote.features.youtube

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountCircle
import androidx.compose.material.icons.filled.Visibility
import androidx.compose.material.icons.filled.VisibilityOff
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.i18n.t
import com.btremote.protocol.RemoteException
import com.btremote.protocol.bool
import com.btremote.protocol.jsonArgs
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Traka „Nisi prijavljen na Google nalog“ na YouTube ekranu. Prijava se radi u Chrome-u
 * daljinskog na računaru, a e-mail i lozinka se kucaju sa telefona; ostaje zapamćena u profilu.
 */
@Composable
fun GoogleAccountBar(remote: Remote, modifier: Modifier = Modifier) {
    var signedIn by remember { mutableStateOf<Boolean?>(null) }
    var dialog by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    suspend fun check(): Boolean? = try {
        remote.call("youtube.account").bool("signed_in")
    } catch (e: CancellationException) {
        throw e
    } catch (e: Exception) {
        null // stariji servis bez ove akcije: bez trake
    }

    LaunchedEffect(remote) { signedIn = check() }

    if (signedIn == false) {
        Surface(
            color = MaterialTheme.colorScheme.secondaryContainer,
            shape = MaterialTheme.shapes.large,
            modifier = modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp),
        ) {
            Row(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Filled.AccountCircle, contentDescription = null)
                Spacer(Modifier.size(12.dp))
                Column(Modifier.weight(1f)) {
                    Text(t("YouTube na računaru nije prijavljen", "YouTube on the computer is not signed in"), style = MaterialTheme.typography.titleSmall)
                    Text(
                        error ?: t("Prijavi se na Google nalog jednom; ostaje zapamćeno.", "Sign in to your Google account once; it's remembered."),
                        style = MaterialTheme.typography.bodySmall,
                        color = if (error != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSecondaryContainer,
                    )
                }
                TextButton(onClick = {
                    error = null
                    scope.launch {
                        try {
                            remote.call("youtube.sign_in", timeoutMs = 30_000)
                            dialog = true
                        } catch (e: CancellationException) {
                            throw e
                        } catch (e: Exception) {
                            error = (e as? RemoteException)?.message ?: e.message
                        }
                    }
                }) { Text(t("Prijavi se", "Sign in")) }
            }
        }
    }

    if (dialog) {
        SignInDialog(
            remote,
            onSignedIn = {
                dialog = false
                signedIn = true
                scope.launch { runCatching { remote.call("youtube.open", timeoutMs = 30_000) } }
            },
            onDismiss = {
                dialog = false
                scope.launch { signedIn = check() }
            },
            check = { check() },
        )
    }
}

@Composable
private fun SignInDialog(remote: Remote, onSignedIn: () -> Unit, onDismiss: () -> Unit, check: suspend () -> Boolean?) {
    var text by remember { mutableStateOf("") }
    var secret by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun send() {
        if (busy) return
        busy = true
        message = null
        val value = text
        scope.launch {
            try {
                if (value.isNotEmpty()) remote.call("browser.type", jsonArgs("text" to value))
                remote.call("browser.key", jsonArgs("key" to "Enter"))
                text = ""
                secret = true // poslije e-maila Google traži lozinku
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                message = (e as? RemoteException)?.message ?: e.message
            } finally {
                busy = false
            }
        }
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(t("Google prijava na računaru", "Google sign-in on the computer")) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    t(
                        "Na računaru je otvorena Google prijava. Upiši e-mail i pritisni Pošalji, pa isto za lozinku. " +
                            "Ako Google traži potvrdu na telefonu, potvrdi je. Na kraju pritisni Gotovo.",
                        "Google sign-in is open on the computer. Type your e-mail and tap Send, then the same for the password. " +
                            "If Google asks you to confirm on your phone, confirm it. Then tap Done.",
                    ),
                    style = MaterialTheme.typography.bodyMedium,
                )
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it },
                    singleLine = true,
                    label = { Text(if (secret) t("Lozinka (ili kod)", "Password (or code)") else t("E-mail", "E-mail")) },
                    visualTransformation = if (secret) PasswordVisualTransformation() else VisualTransformation.None,
                    keyboardOptions = KeyboardOptions(
                        keyboardType = if (secret) KeyboardType.Password else KeyboardType.Email,
                        imeAction = ImeAction.Send,
                    ),
                    keyboardActions = KeyboardActions(onSend = { send() }),
                    trailingIcon = {
                        IconButton(onClick = { secret = !secret }) {
                            Icon(
                                if (secret) Icons.Filled.Visibility else Icons.Filled.VisibilityOff,
                                contentDescription = if (secret) t("Prikaži", "Show") else t("Sakrij", "Hide"),
                            )
                        }
                    },
                    modifier = Modifier.fillMaxWidth(),
                )
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { send() }, enabled = !busy) { Text(t("Pošalji", "Send")) }
                }
                message?.let { Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodySmall) }
            }
        },
        confirmButton = {
            TextButton(onClick = {
                scope.launch {
                    busy = true
                    // YouTube kolačići stignu tek kad se stranica vrati na YouTube.
                    var ok = check() == true
                    repeat(3) {
                        if (!ok) {
                            delay(1_500)
                            ok = check() == true
                        }
                    }
                    busy = false
                    if (ok) onSignedIn() else message = t("Još nisi prijavljen. Završi prijavu na računaru.", "Not signed in yet. Finish signing in on the computer.")
                }
            }, enabled = !busy) { Text(t("Gotovo", "Done")) }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text(t("Odustani", "Cancel")) } },
    )
}
