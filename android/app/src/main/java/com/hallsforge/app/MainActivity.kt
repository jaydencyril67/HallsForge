package com.hallsforge.app

import android.content.ContentValues
import android.content.Context
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.weight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Divider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.webkit.WebViewAssetLoader
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

private val Ink = Color(0xFF0B1016)
private val Panel = Color(0xFF151D27)
private val PanelInner = Color(0xFF0F1721)
private val Accent = Color(0xFF48D7C2)
private val Muted = Color(0xFF91A0B2)
private const val PREFS = "hallsforge_settings"
private const val APP_ASSET_ORIGIN = "https://appassets.androidplatform.net"

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.rgb(11, 16, 22)
        window.navigationBarColor = android.graphics.Color.rgb(11, 16, 22)
        setContent { HallsForgeApp() }
    }
}

@Composable
private fun HallsForgeApp() {
    val context = LocalContext.current
    val preferences = remember { context.getSharedPreferences(PREFS, Context.MODE_PRIVATE) }
    var serverUrl by remember { mutableStateOf(preferences.getString("server_url", "") ?: "") }
    var apiToken by remember { mutableStateOf(SecureTokenStore.read(context)) }
    var showSettings by remember { mutableStateOf(serverUrl.isBlank() || apiToken.isBlank()) }
    var script by remember { mutableStateOf(SAMPLE_SCRIPT) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("Ready for a script") }
    var progress by remember { mutableStateOf(0) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var jobId by remember { mutableStateOf<String?>(null) }
    var previewFile by remember { mutableStateOf<File?>(null) }
    var exportMessage by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Accent,
            onPrimary = Ink,
            background = Ink,
            surface = Panel,
            onSurface = Color(0xFFEAF1F7),
            secondary = Muted,
        )
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = Ink) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(horizontal = 16.dp, vertical = 14.dp),
                verticalArrangement = Arrangement.spacedBy(14.dp),
            ) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text("HALLSFORGE", fontSize = 22.sp, fontWeight = FontWeight.Black, letterSpacing = 2.sp)
                        Text("REMOTE 3D GENERATOR", color = Muted, fontSize = 10.sp, letterSpacing = 2.sp)
                    }
                    OutlinedButton(
                        onClick = { showSettings = true },
                        border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF344354)),
                        shape = RoundedCornerShape(12.dp),
                    ) { Text("SERVER", color = Accent, fontSize = 12.sp) }
                }

                Card(
                    colors = CardDefaults.cardColors(containerColor = Panel),
                    shape = RoundedCornerShape(18.dp),
                ) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("SCRIPT INPUT", fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.4.sp)
                            Text("PYTHON · HALLSFORGE 0.9", color = Muted, fontSize = 9.sp)
                        }
                        Box(
                            Modifier
                                .fillMaxWidth()
                                .height(224.dp)
                                .background(PanelInner, RoundedCornerShape(12.dp))
                                .border(1.dp, Color(0xFF273646), RoundedCornerShape(12.dp))
                                .padding(12.dp)
                        ) {
                            if (script.isEmpty()) {
                                Text("Paste your HallsForge Python script here…", color = Muted, fontSize = 13.sp)
                            }
                            BasicTextField(
                                value = script,
                                onValueChange = { script = it; errorMessage = null },
                                modifier = Modifier.fillMaxSize(),
                                textStyle = TextStyle(
                                    color = Color(0xFFDDE8F2),
                                    fontSize = 12.sp,
                                    lineHeight = 18.sp,
                                    fontFamily = FontFamily.Monospace,
                                ),
                                cursorBrush = Brush.verticalGradient(listOf(Accent, Accent)),
                            )
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(
                                onClick = { script = SAMPLE_SCRIPT; errorMessage = null },
                                border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF344354)),
                                shape = RoundedCornerShape(10.dp),
                            ) { Text("LOAD SAMPLE", fontSize = 10.sp, color = Muted) }
                            OutlinedButton(
                                onClick = { script = ""; errorMessage = null },
                                border = androidx.compose.foundation.BorderStroke(1.dp, Color(0xFF344354)),
                                shape = RoundedCornerShape(10.dp),
                            ) { Text("CLEAR", fontSize = 10.sp, color = Muted) }
                            Spacer(Modifier.weight(1f))
                            Text("${script.length} chars", color = Muted, fontSize = 10.sp)
                        }
                        Button(
                            onClick = {
                                busy = true
                                progress = 2
                                stage = "Connecting to generation server"
                                errorMessage = null
                                exportMessage = null
                                previewFile = null
                                jobId = null
                                scope.launch {
                                    try {
                                        val base = serverUrl.trim().trimEnd('/')
                                        val token = apiToken
                                        if (!base.startsWith("https://")) {
                                            throw IllegalStateException("Set an HTTPS server URL in Server settings.")
                                        }
                                        if (token.isBlank()) throw IllegalStateException("Add your server access token in Server settings.")
                                        if (script.isBlank()) throw IllegalStateException("Paste a HallsForge script first.")
                                        val created = withContext(Dispatchers.IO) {
                                            ApiClient.createGeneration(base, token, script)
                                        }
                                        val id = created.getString("id")
                                        jobId = id
                                        var finished = false
                                        var attempts = 0
                                        while (!finished && attempts < 900) {
                                            delay(1200)
                                            val status = withContext(Dispatchers.IO) {
                                                ApiClient.getStatus(base, token, id)
                                            }
                                            progress = status.optInt("progress", progress).coerceIn(0, 100)
                                            stage = status.optString("stage", "Generating asset")
                                            when (status.optString("status")) {
                                                "completed" -> finished = true
                                                "failed" -> throw IllegalStateException(
                                                    status.optString("error", "Generation failed. Check the server logs.")
                                                )
                                            }
                                            attempts++
                                        }
                                        if (!finished) throw IllegalStateException("Generation timed out while waiting for the server.")
                                        val file = File(context.cacheDir, "preview.glb")
                                        withContext(Dispatchers.IO) { ApiClient.downloadAsset(base, token, id, file) }
                                        previewFile = file
                                        progress = 100
                                        stage = "Generation complete"
                                    } catch (exception: Exception) {
                                        errorMessage = exception.message ?: "Something went wrong."
                                        stage = "Generation failed"
                                    } finally {
                                        busy = false
                                    }
                                }
                            },
                            enabled = !busy,
                            modifier = Modifier.fillMaxWidth().height(52.dp),
                            shape = RoundedCornerShape(13.dp),
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Accent,
                                contentColor = Ink,
                                disabledContainerColor = Color(0xFF38534F),
                            ),
                        ) {
                            if (busy) {
                                CircularProgressIndicator(
                                    modifier = Modifier.size(18.dp),
                                    strokeWidth = 2.dp,
                                    color = Ink,
                                )
                                Spacer(Modifier.width(10.dp))
                                Text("GENERATING…", fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
                            } else {
                                Text("GENERATE ASSET", fontWeight = FontWeight.ExtraBold, letterSpacing = 1.2.sp)
                            }
                        }
                    }
                }

                Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(
                            Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text("GENERATION ACTIVITY", fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.2.sp)
                            Text(if (busy) "PROCESSING" else if (previewFile != null) "READY" else "IDLE",
                                color = if (previewFile != null) Accent else Muted, fontSize = 10.sp)
                        }
                        Text(stage, color = Color(0xFFDDE8F2), fontSize = 13.sp)
                        Box(
                            Modifier.fillMaxWidth().height(8.dp)
                                .background(Color(0xFF293543), RoundedCornerShape(10.dp))
                                .border(0.5.dp, Color(0xFF344354), RoundedCornerShape(10.dp))
                        ) {
                            Box(
                                Modifier.fillMaxWidth(progress.coerceIn(0, 100) / 100f)
                                    .height(8.dp)
                                    .background(Accent, RoundedCornerShape(10.dp))
                            )
                            if (busy) ShimmerSweep()
                        }
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text(if (busy) "Server is building geometry" else "Stage-based server progress", color = Muted, fontSize = 10.sp)
                            Text("$progress%", color = Accent, fontSize = 11.sp, fontWeight = FontWeight.Bold)
                        }
                        errorMessage?.let {
                            Text(it, color = Color(0xFFFF8D8D), fontSize = 12.sp)
                        }
                    }
                }

                Card(colors = CardDefaults.cardColors(containerColor = Panel), shape = RoundedCornerShape(18.dp)) {
                    Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text("LIVE 3D PREVIEW", fontSize = 12.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.2.sp)
                            Text(if (previewFile != null) "GLB LOADED" else "AWAITING MODEL", color = Muted, fontSize = 9.sp)
                        }
                        Box(
                            Modifier.fillMaxWidth().height(280.dp)
                                .background(Color(0xFF0D141D), RoundedCornerShape(14.dp))
                                .border(1.dp, Color(0xFF2B3948), RoundedCornerShape(14.dp)),
                            contentAlignment = Alignment.Center,
                        ) {
                            if (previewFile != null) {
                                ModelPreview(revision = jobId ?: "preview")
                            } else {
                                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                    Text("◇", color = Accent, fontSize = 42.sp)
                                    Text("Your generated model appears here", color = Muted, fontSize = 12.sp)
                                    Text("Rotate · Zoom · Inspect", color = Color(0xFF68798C), fontSize = 10.sp)
                                }
                            }
                        }
                        Button(
                            onClick = {
                                val file = previewFile
                                if (file != null) {
                                    scope.launch {
                                        try {
                                            val saved = withContext(Dispatchers.IO) {
                                                saveToDownloads(context, file, "hallsforge-${(jobId ?: "asset").take(8)}.glb")
                                            }
                                            exportMessage = "Saved to Downloads/HallsForge"
                                        } catch (exception: Exception) {
                                            exportMessage = exception.message ?: "Export failed."
                                        }
                                    }
                                }
                            },
                            enabled = previewFile != null && !busy,
                            modifier = Modifier.fillMaxWidth().height(50.dp),
                            shape = RoundedCornerShape(13.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = Color(0xFF253645), contentColor = Color(0xFFEAF1F7)),
                        ) {
                            Text("↓   EXPORT / DOWNLOAD GLB", fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
                        }
                        exportMessage?.let { Text(it, color = Accent, fontSize = 11.sp) }
                    }
                }

                Text(
                    "Remote engine · Secure worker execution · GLB export",
                    color = Color(0xFF66778A),
                    fontSize = 10.sp,
                    modifier = Modifier.align(Alignment.CenterHorizontally).padding(bottom = 10.dp),
                )
            }
        }
    }

    if (showSettings) {
        ServerSettingsDialog(
            initialUrl = serverUrl,
            initialToken = apiToken,
            onDismiss = { showSettings = false },
            onSave = { url, token ->
                serverUrl = url.trim().trimEnd('/')
                apiToken = token.trim()
                preferences.edit().putString("server_url", serverUrl).apply()
                SecureTokenStore.write(context, apiToken)
                showSettings = false
            },
        )
    }
}

@Composable
private fun ShimmerSweep() {
    val transition = rememberInfiniteTransition(label = "generation-shimmer")
    val offset by transition.animateFloat(
        initialValue = -0.4f,
        targetValue = 1.2f,
        animationSpec = infiniteRepeatable(
            animation = tween(1000, easing = FastOutSlowInEasing),
            repeatMode = RepeatMode.Restart,
        ),
        label = "shimmer-offset",
    )
    Box(
        Modifier.fillMaxSize().background(
            Brush.horizontalGradient(
                colors = listOf(Color.Transparent, Color.White.copy(alpha = 0.34f), Color.Transparent),
                startX = offset * 520f,
                endX = offset * 520f + 110f,
            )
        )
    )
}

@Composable
private fun ServerSettingsDialog(
    initialUrl: String,
    initialToken: String,
    onDismiss: () -> Unit,
    onSave: (String, String) -> Unit,
) {
    var url by remember { mutableStateOf(initialUrl) }
    var token by remember { mutableStateOf(initialToken) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Generation server") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("Connect this APK to your hosted HallsForge API. Use HTTPS.", color = Muted, fontSize = 12.sp)
                OutlinedTextField(
                    value = url,
                    onValueChange = { url = it },
                    label = { Text("HTTPS server URL") },
                    placeholder = { Text("https://your-server.example") },
                    singleLine = true,
                )
                OutlinedTextField(
                    value = token,
                    onValueChange = { token = it },
                    label = { Text("Bearer access token") },
                    visualTransformation = PasswordVisualTransformation(),
                    singleLine = true,
                )
            }
        },
        confirmButton = {
            Button(onClick = { onSave(url, token) }) { Text("SAVE") }
        },
        dismissButton = {
            OutlinedButton(onClick = onDismiss) { Text("CANCEL") }
        },
        containerColor = Panel,
    )
}

@Composable
private fun ModelPreview(revision: String) {
    val context = LocalContext.current
    AndroidView(
        modifier = Modifier.fillMaxSize(),
        factory = { ctx ->
            val loader = WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", WebViewAssetLoader.AssetsPathHandler(ctx))
                .addPathHandler("/models/", object : WebViewAssetLoader.PathHandler {
                    override fun handle(path: String): WebResourceResponse? {
                        val root = ctx.cacheDir.canonicalFile
                        val file = File(root, path).canonicalFile
                        if (!file.path.startsWith(root.path + File.separator) || !file.isFile) return null
                        return WebResourceResponse("model/gltf-binary", "binary", FileInputStream(file))
                    }
                })
                .build()
            WebView(ctx).apply {
                setBackgroundColor(android.graphics.Color.rgb(13, 20, 29))
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.setSupportZoom(false)
                webViewClient = object : WebViewClient() {
                    override fun shouldInterceptRequest(view: WebView, request: WebResourceRequest): WebResourceResponse? {
                        return loader.shouldInterceptRequest(request.url)
                    }
                }
                tag = revision
                loadUrl("$APP_ASSET_ORIGIN/assets/model_viewer.html?model=%2Fmodels%2Fpreview.glb")
            }
        },
        update = { webView ->
            if (webView.tag != revision) {
                webView.tag = revision
                webView.reload()
            }
        },
    )
}

private object ApiClient {
    fun createGeneration(base: String, token: String, script: String): JSONObject {
        val body = JSONObject().put("script", script).toString()
        return jsonRequest(base, token, "POST", "/v1/generations", body)
    }

    fun getStatus(base: String, token: String, id: String): JSONObject =
        jsonRequest(base, token, "GET", "/v1/generations/$id")

    private fun jsonRequest(
        base: String,
        token: String,
        method: String,
        path: String,
        body: String? = null,
    ): JSONObject {
        val connection = (URL(base + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 15000
            readTimeout = 30000
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("Accept", "application/json")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (body != null) connection.outputStream.use { it.write(body.toByteArray(Charsets.UTF_8)) }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val payload = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(payload).optString("detail") }.getOrNull()
                throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "Server request failed ($code).")
            }
            return JSONObject(payload)
        } finally {
            connection.disconnect()
        }
    }

    fun downloadAsset(base: String, token: String, id: String, destination: File) {
        val connection = (URL("$base/v1/generations/$id/asset").openConnection() as HttpURLConnection).apply {
            connectTimeout = 15000
            readTimeout = 120000
            setRequestProperty("Authorization", "Bearer $token")
            setRequestProperty("Accept", "model/gltf-binary")
        }
        try {
            if (connection.responseCode !in 200..299) {
                val detail = connection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw IllegalStateException("Could not download the GLB (${connection.responseCode}). $detail")
            }
            destination.parentFile?.mkdirs()
            connection.inputStream.use { input ->
                FileOutputStream(destination).use { output -> input.copyTo(output) }
            }
            if (destination.length() < 20 || destination.length() > 50L * 1024L * 1024L) {
                destination.delete()
                throw IllegalStateException("The server returned an invalid or oversized GLB file.")
            }
        } finally {
            connection.disconnect()
        }
    }
}

private fun saveToDownloads(context: Context, source: File, fileName: String): Uri {
    val values = ContentValues().apply {
        put(MediaStore.MediaColumns.DISPLAY_NAME, fileName)
        put(MediaStore.MediaColumns.MIME_TYPE, "model/gltf-binary")
        put(MediaStore.MediaColumns.RELATIVE_PATH, Environment.DIRECTORY_DOWNLOADS + "/HallsForge")
    }
    val uri = context.contentResolver.insert(MediaStore.Downloads.EXTERNAL_CONTENT_URI, values)
        ?: throw IllegalStateException("Android could not create the download file.")
    try {
        context.contentResolver.openOutputStream(uri)?.use { output ->
            source.inputStream().use { input -> input.copyTo(output) }
        } ?: throw IllegalStateException("Android could not open the download destination.")
        return uri
    } catch (exception: Exception) {
        context.contentResolver.delete(uri, null, null)
        throw exception
    }
}

private object SecureTokenStore {
    private const val ALIAS = "hallsforge-api-token"
    private const val PREF_KEY = "encrypted_api_token"

    fun write(context: Context, value: String) {
        if (value.isBlank()) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().remove(PREF_KEY).apply()
            return
        }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.ENCRYPT_MODE, key())
        val encrypted = cipher.iv + cipher.doFinal(value.toByteArray(Charsets.UTF_8))
        val encoded = Base64.encodeToString(encrypted, Base64.NO_WRAP)
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(PREF_KEY, encoded).apply()
    }

    fun read(context: Context): String {
        return try {
            val encoded = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getString(PREF_KEY, null)
                ?: return ""
            val bytes = Base64.decode(encoded, Base64.NO_WRAP)
            val iv = bytes.copyOfRange(0, 12)
            val encrypted = bytes.copyOfRange(12, bytes.size)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, key(), GCMParameterSpec(128, iv))
            String(cipher.doFinal(encrypted), Charsets.UTF_8)
        } catch (_: Exception) {
            ""
        }
    }

    private fun key(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val existing = store.getKey(ALIAS, null) as? SecretKey
        if (existing != null) return existing
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                ALIAS,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }
}

private const val SAMPLE_SCRIPT = """from hallsforge import Mesh, export_glb

# Build a simple test object.
mesh = Mesh.cube(size=(2.0, 1.0, 1.0))

# Every generation script must write output.glb.
export_glb(mesh, "output.glb", name="HallsForge Test Asset")
"""
