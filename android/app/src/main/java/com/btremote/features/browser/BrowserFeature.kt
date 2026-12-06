package com.btremote.features.browser

import com.btremote.i18n.t
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardReturn
import androidx.compose.material.icons.automirrored.filled.KeyboardTab
import androidx.compose.material.icons.automirrored.filled.Send
import androidx.compose.material.icons.filled.Backspace
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.KeyboardArrowDown
import androidx.compose.material.icons.filled.KeyboardArrowUp
import androidx.compose.material.icons.filled.Language
import androidx.compose.material.icons.filled.OpenInBrowser
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.IconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalSoftwareKeyboardController
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import com.btremote.connection.Remote
import com.btremote.features.RemoteFeature
import com.btremote.protocol.jsonArgs
import com.btremote.ui.components.FeatureScaffold
import com.btremote.ui.components.RemoteButton
import com.btremote.ui.components.SectionTitle
import com.btremote.ui.components.rememberActionRunner

object BrowserFeature : RemoteFeature {
    override val id = "browser"
    override val title = "Chrome"
    override val icon: ImageVector = Icons.Filled.Language
    override val accent = Color(0xFF2F6FDE)
    override val requiredModule = "browser"

    private const val CHROME_TIMEOUT_MS = 20_000L // prvo pokretanje Chrome-a zna potrajati

    @OptIn(ExperimentalLayoutApi::class)
    @Composable
    override fun Screen(remote: Remote, onBack: () -> Unit) {
        val runner = rememberActionRunner()
        val keyboard = LocalSoftwareKeyboardController.current
        var query by rememberSaveable { mutableStateOf("") }
        var text by rememberSaveable { mutableStateOf("") }

        fun search() {
            val q = query.trim()
            if (q.isEmpty()) return
            keyboard?.hide()
            runner.run { remote.call("browser.search", jsonArgs("query" to q), CHROME_TIMEOUT_MS) }
        }

        fun sendText() {
            if (text.isEmpty()) return
            val t = text
            runner.run {
                remote.call("browser.type", jsonArgs("text" to t))
                text = ""
            }
        }

        suspend fun key(k: String) {
            remote.call("browser.key", jsonArgs("key" to k))
        }

        FeatureScaffold(title, onBack) { padding ->
            Column(
                Modifier.fillMaxSize().padding(padding).imePadding().verticalScroll(rememberScrollState())
                    .padding(horizontal = 20.dp, vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                RemoteButton(
                    t("Otvori Chrome", "Open Chrome"),
                    { remote.call("browser.open", timeoutMs = CHROME_TIMEOUT_MS) },
                    icon = Icons.Filled.OpenInBrowser,
                    allowRepeat = false,
                    modifier = Modifier.fillMaxWidth(),
                )

                SectionTitle(t("Google pretraga", "Google search"))
                OutlinedTextField(
                    value = query,
                    onValueChange = { query = it },
                    modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text(t("Šta tražiš?", "What are you looking for?")) },
                    singleLine = true,
                    leadingIcon = { Icon(Icons.Filled.Search, contentDescription = null) },
                    trailingIcon = {
                        if (query.isNotEmpty()) {
                            IconButton(onClick = { query = "" }) { Icon(Icons.Filled.Close, contentDescription = t("Obriši", "Clear")) }
                        }
                    },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search),
                    keyboardActions = KeyboardActions(onSearch = { search() }),
                )
                RemoteButton(
                    t("Traži na računaru", "Search on the computer"),
                    { search() },
                    icon = Icons.Filled.Search,
                    enabled = query.isNotBlank(),
                    modifier = Modifier.fillMaxWidth(),
                )

                SectionTitle(t("Kucanje u polje na stranici", "Typing into a field on the page"))
                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it },
                    modifier = Modifier.fillMaxWidth(),
                    placeholder = { Text(t("Tekst za računar", "Text for the computer")) },
                    singleLine = true,
                    trailingIcon = {
                        IconButton(onClick = { sendText() }, enabled = text.isNotEmpty()) {
                            Icon(Icons.AutoMirrored.Filled.Send, contentDescription = t("Pošalji", "Send"))
                        }
                    },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Send),
                    keyboardActions = KeyboardActions(onSend = { sendText() }),
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    RemoteButton("Enter", { key("Enter") }, icon = Icons.AutoMirrored.Filled.KeyboardReturn, tonal = true)
                    RemoteButton(t("Briši", "Delete"), { key("Backspace") }, icon = Icons.Filled.Backspace, tonal = true)
                    RemoteButton("Tab", { key("Tab") }, icon = Icons.AutoMirrored.Filled.KeyboardTab, tonal = true)
                }

                SectionTitle(t("Stranica", "Page"))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    RemoteButton(t("Nazad", "Back"), { remote.call("browser.back") }, icon = Icons.AutoMirrored.Filled.ArrowBack, tonal = true)
                    RemoteButton(t("Gore", "Up"), { key("PageUp") }, icon = Icons.Filled.KeyboardArrowUp, tonal = true)
                    RemoteButton(t("Dolje", "Down"), { key("PageDown") }, icon = Icons.Filled.KeyboardArrowDown, tonal = true)
                }
                RemoteButton(
                    t("Zatvori Chrome", "Close Chrome"),
                    { remote.call("browser.close") },
                    icon = Icons.Filled.Close,
                    tonal = true,
                    allowRepeat = false,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
        }
    }
}
