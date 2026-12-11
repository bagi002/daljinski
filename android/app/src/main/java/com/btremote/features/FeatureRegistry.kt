package com.btremote.features

import com.btremote.features.browser.BrowserFeature
import com.btremote.features.github.GithubFeature
import com.btremote.features.input.InputFeature
import com.btremote.features.power.PowerFeature
import com.btremote.features.projects.ProjectsFeature
import com.btremote.features.terminal.TerminalFeature
import com.btremote.features.volume.VolumeFeature
import com.btremote.features.youtube.YoutubeFeature

object FeatureRegistry {
    /** Redoslijed ovdje = redoslijed pločica na početnom ekranu. */
    val all: List<RemoteFeature> = listOf(
        YoutubeFeature,
        VolumeFeature,
        InputFeature,
        TerminalFeature,
        ProjectsFeature,
        GithubFeature,
        BrowserFeature,
        PowerFeature,
    )

    /** Funkcionalnosti čije module PC podržava (iz system.hello). */
    fun available(modules: Map<String, List<String>>, features: List<RemoteFeature> = all): List<RemoteFeature> =
        features.filter { it.requiredModule in modules }

    fun byId(id: String): RemoteFeature? = all.find { it.id == id }
}
