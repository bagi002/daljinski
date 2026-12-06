plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
    alias(libs.plugins.kotlin.serialization)
}

android {
    namespace = "com.btremote"
    compileSdk = 36

    defaultConfig {
        applicationId = "com.btremote"
        minSdk = 26
        targetSdk = 36
        versionCode = 33
        versionName = "0.13.0"

        // Ključ koji smije samo praviti issue-e u repou (prijave iz aplikacije kad računar nema gh).
        // Ne ide u git: čita se iz ~/.config/rclin/report-token ili RCLIN_REPORT_TOKEN.
        val reportToken = System.getenv("RCLIN_REPORT_TOKEN")
            ?: File(System.getProperty("user.home"), ".config/rclin/report-token").takeIf { it.isFile }?.readText()?.trim()
            ?: ""
        require(reportToken.all { it.isLetterOrDigit() || it == '_' }) { "neispravan report-token" }
        buildConfigField("String", "REPORT_TOKEN", "\"$reportToken\"")
    }

    buildTypes {
        release {
            isMinifyEnabled = false
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.lifecycle.runtime.compose)
    implementation(libs.androidx.lifecycle.process)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons)
    implementation(libs.androidx.navigation.compose)
    implementation(libs.kotlinx.serialization.json)
    implementation(libs.coil.compose)

    testImplementation(libs.junit)
    testImplementation(libs.kotlinx.coroutines.test)

    debugImplementation(libs.androidx.compose.ui.tooling)
}
