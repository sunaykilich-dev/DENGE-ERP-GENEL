plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

// ERP adresi derlemede gömülebilir: gradle -PerpAdresi=https://erp.ornek.com.tr
// Boşsa uygulama ilk açılışta sorar.
val erpAdresi = (findProperty("erpAdresi") as String?).orEmpty()

android {
    namespace = "tr.com.denge.mesai"
    compileSdk = 36

    defaultConfig {
        applicationId = "tr.com.denge.mesai"
        minSdk = 26
        targetSdk = 36
        versionCode = 11
        versionName = "1.1.0"
        buildConfigField("String", "ERP_ADRESI", "\"$erpAdresi\"")
    }

    buildTypes {
        // Deneme sürümü: şifresiz (http) yerel deneme sunucusuna da bağlanır.
        debug {
            applicationIdSuffix = ".deneme"
            versionNameSuffix = "-deneme"
        }
        // Asıl sürüm yalnız https kabul eder. İmza anahtarı depoya konmaz.
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "kurallar.pro")
        }
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
}

kotlin { compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) } }

dependencies {
    implementation(platform("androidx.compose:compose-bom:2025.06.01"))
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.1")
    implementation("androidx.core:core-ktx:1.16.0")
    val camerax = "1.4.2"
    implementation("androidx.camera:camera-camera2:$camerax")
    implementation("androidx.camera:camera-lifecycle:$camerax")
    implementation("androidx.camera:camera-view:$camerax")
    // Varsa Google'ın birleşik konumu da kullanılır (bina içinde daha hızlı);
    // Google Play Hizmetleri olmayan cihazda Android'in kendi kaynakları yeter.
    implementation("com.google.android.gms:play-services-location:21.3.0")
    // QR çözümü telefonda yapılır. Asıl çözücü makine koduyla çalışan zxing-cpp;
    // zayıf işlemcili el terminalinde Java sürümü kare başına ~0,27 sn tutuyordu. O yedektir.
    implementation("io.github.zxing-cpp:android:2.3.0")
    implementation("com.google.zxing:core:3.5.3")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
