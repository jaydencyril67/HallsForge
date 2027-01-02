plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

val hallsForgeVersionCode = providers.gradleProperty("hallsforgeVersionCode")
    .orNull?.toIntOrNull() ?: 10
val hallsForgeVersionName = providers.gradleProperty("hallsforgeVersionName")
    .orNull ?: "0.20.0"

val releaseKeystorePath = System.getenv("ANDROID_RELEASE_KEYSTORE_PATH").orEmpty()
val releaseKeystorePassword = System.getenv("ANDROID_RELEASE_KEYSTORE_PASSWORD").orEmpty()
val releaseKeyAlias = System.getenv("ANDROID_RELEASE_KEY_ALIAS").orEmpty()
val releaseKeyPassword = System.getenv("ANDROID_RELEASE_KEY_PASSWORD").orEmpty()
    .ifBlank { releaseKeystorePassword }

android {
    namespace = "com.hallsforge.app"
    compileSdk = 37

    defaultConfig {
        applicationId = "com.hallsforge.app"
        minSdk = 29
        targetSdk = 36
        versionCode = hallsForgeVersionCode
        versionName = hallsForgeVersionName
    }

    signingConfigs {
        create("release") {
            if (releaseKeystorePath.isNotBlank()) {
                storeFile = file(releaseKeystorePath)
            }
            storePassword = releaseKeystorePassword
            keyAlias = releaseKeyAlias
            keyPassword = releaseKeyPassword
        }
    }

    buildTypes {
        getByName("release") {
            signingConfig = signingConfigs.getByName("release")
            isMinifyEnabled = false
        }
    }

    buildFeatures {
        compose = true
    }

    packaging {
        resources {
            excludes += "/META-INF/{AL2.0,LGPL2.1}"
        }
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.09.00"))
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.core:core-splashscreen:1.2.0")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.webkit:webkit:1.14.0")
    implementation("androidx.work:work-runtime-ktx:2.10.5")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.2")
    debugImplementation("androidx.compose.ui:ui-tooling")
}
