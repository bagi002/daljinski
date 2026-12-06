package com.btremote.features

import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import com.btremote.connection.Remote

/**
 * Jedna funkcionalnost daljinskog (pločica na početnom ekranu + njen ekran).
 *
 * Nova funkcionalnost = novi paket u features/ sa objektom koji implementira ovaj
 * interfejs, dodan u [FeatureRegistry.all]. Pločica se prikazuje samo ako PC u
 * system.hello prijavi modul [requiredModule].
 */
enum class FeatureSection { MAIN, DEVELOPER }

interface RemoteFeature {
    /** Jedinstven id, koristi se u navigaciji ("volume"). */
    val id: String
    /** Naslov pločice i ekrana ("Zvuk"). */
    val title: String
    val icon: ImageVector
    /** Boja pločice na početnom ekranu. */
    val accent: Color
    /** Ime modula na PC-u bez kojeg funkcionalnost nema smisla. */
    val requiredModule: String
    /** Odjeljak početnog ekrana: glavne pločice ili „Developer“ ispod njih. */
    val section: FeatureSection get() = FeatureSection.MAIN

    @Composable
    fun Screen(remote: Remote, onBack: () -> Unit)
}
