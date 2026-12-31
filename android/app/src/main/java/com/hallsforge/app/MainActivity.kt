package com.hallsforge.app

import android.content.ClipData
import android.content.ClipboardManager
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
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectHorizontalDragGestures
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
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
import java.util.UUID
import java.util.zip.ZipInputStream
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

private val Ink = Color(0xFF101116)
private val Panel = Color(0xFF191B22)
private val PanelInner = Color(0xFF14161C)
private val Accent = Color(0xFFB7A3E3)
private val AccentSoft = Color(0xFFE7E0F5)
private val Muted = Color(0xFFA1A4AE)
private val Bright = Color(0xFFF3F3F5)
private val Hairline = Color(0xFF2A2D35)
private const val PREFS = "hallsforge_settings"
private const val APP_ASSET_ORIGIN = "https://appassets.androidplatform.net"

private enum class ForgeScreen(val label: String, val eyebrow: String, val title: String, val subtitle: String) {
    SCRIPT("CREATE", "01 / CREATE", "Create something precise.", "Paste your HallsForge Python script and send it to the geometry engine."),
    GENERATING("GENERATE", "02 / GENERATE", "Geometry is in motion.", "Your script is running in an isolated HallsForge worker."),
    PREVIEW("PREVIEW", "03 / INSPECT", "Your model is ready.", "Inspect the generated geometry before exporting it."),
    EXPORT("EXPORT", "04 / DELIVER", "Take your asset with you.", "Your GLB is ready to save on this device."),
    FAILURE("ERROR", "GENERATION ERROR", "Your script needs a fix.", "The HallsForge engine returned an error while running your script.")
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.rgb(16, 17, 22)
        window.navigationBarColor = android.graphics.Color.rgb(16, 17, 22)
        window.decorView.systemUiVisibility = 0
        setContent { HallsForgeApp() }
    }
}

@Composable
private fun HallsForgeApp() {
    var showBrandSplash by remember { mutableStateOf(true) }
    LaunchedEffect(Unit) {
        delay(3000)
        showBrandSplash = false
    }
    val context = LocalContext.current
    var githubToken by remember { mutableStateOf(SecureTokenStore.read(context)) }
    var connectionOnline by remember { mutableStateOf(false) }
    var showSettings by remember { mutableStateOf(githubToken.isBlank()) }
    var script by remember { mutableStateOf(SAMPLE_SCRIPT) }
    var screen by remember { mutableStateOf(ForgeScreen.SCRIPT) }
    var highestScreen by remember { mutableStateOf(ForgeScreen.SCRIPT.ordinal) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("Ready for a script") }
    var progress by remember { mutableStateOf(0) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var scriptError by remember { mutableStateOf<String?>(null) }
    var jobId by remember { mutableStateOf<String?>(null) }
    var previewFile by remember { mutableStateOf<File?>(null) }
    var exportMessage by remember { mutableStateOf<String?>(null) }
    var exporting by remember { mutableStateOf(false) }
    var exported by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

    LaunchedEffect(githubToken) {
        connectionOnline = false
        if (githubToken.isNotBlank()) {
            while (true) {
                val token = githubToken
                connectionOnline = withContext(Dispatchers.IO) {
                    runCatching { GitHubActionsClient.checkConnection(token); true }.getOrDefault(false)
                }
                delay(30_000)
            }
        }
    }

    val startGeneration: () -> Unit = {
        if (githubToken.isBlank()) {
            showSettings = true
        } else if (script.isBlank()) {
            errorMessage = "Paste a HallsForge script before generating."
            screen = ForgeScreen.SCRIPT
        } else if (script.toByteArray(Charsets.UTF_8).size > GitHubActionsClient.MAX_SCRIPT_BYTES) {
            errorMessage = "This script exceeds the 48 KB generation input limit."
            screen = ForgeScreen.SCRIPT
        } else {
            val submittedScript = script
            val token = githubToken
            busy = true
            screen = ForgeScreen.GENERATING
            highestScreen = maxOf(highestScreen, ForgeScreen.GENERATING.ordinal)
            progress = 2
            stage = "Connecting to GitHub Actions"
            errorMessage = null
            scriptError = null
            exportMessage = null
            exported = false
            previewFile = null
            jobId = null
            scope.launch {
                try {
                    val id = UUID.randomUUID().toString().replace("-", "")
                    jobId = id
                    val runId = withContext(Dispatchers.IO) {
                        GitHubActionsClient.dispatchGeneration(token, id, submittedScript)
                    }
                    stage = "Waiting for a GitHub Actions runner"
                    progress = 5

                    var finished = false
                    var attempts = 0
                    while (!finished && attempts < 360) {
                        delay(4000)
                        val update = withContext(Dispatchers.IO) {
                            GitHubActionsClient.getGenerationProgress(token, runId)
                        }
                        progress = update.progress.coerceIn(2, 96)
                        stage = update.stage

                        if (update.status == "completed") {
                            if (update.conclusion != "success") {
                                val detectedError = withContext(Dispatchers.IO) {
                                    runCatching {
                                        GitHubActionsClient.getScriptError(token, runId)
                                    }.getOrNull()
                                }
                                if (detectedError != null) {
                                    scriptError = detectedError
                                    errorMessage = null
                                    stage = "Script error"
                                    screen = ForgeScreen.FAILURE
                                    finished = true
                                } else {
                                    throw IllegalStateException(
                                        "Generation failed outside script execution. " +
                                            "Open the run: https://github.com/jaydencyril67/HallsForge/actions/runs/" + runId
                                    )
                                }
                            } else {
                                stage = "Downloading generated GLB"
                                progress = 97
                                val file = File(context.cacheDir, "preview.glb")
                                withContext(Dispatchers.IO) {
                                    GitHubActionsClient.downloadGeneratedAsset(token, runId, id, file)
                                }
                                previewFile = file
                                progress = 100
                                stage = "Generation complete"
                                highestScreen = ForgeScreen.PREVIEW.ordinal
                                screen = ForgeScreen.PREVIEW
                                finished = true
                            }
                        }
                        attempts++
                    }
                    if (!finished) {
                        throw IllegalStateException("Generation timed out. Check the GitHub Actions run for its status.")
                    }
                } catch (exception: Exception) {
                    errorMessage = exception.message ?: "Something went wrong."
                    stage = "Generation failed"
                    progress = progress.coerceAtMost(96)
                } finally {
                    busy = false
                }
            }
        }
    }

    val exportAsset: () -> Unit = {
        val file = previewFile
        if (file != null && !exporting && !exported) {
            exporting = true
            exportMessage = null
            scope.launch {
                try {
                    withContext(Dispatchers.IO) {
                        saveToDownloads(context, file, "hallsforge-" + (jobId ?: "asset").take(8) + ".glb")
                    }
                    exportMessage = "Saved to Downloads / HallsForge"
                    exported = true
                } catch (exception: Exception) {
                    exportMessage = exception.message ?: "Export failed."
                } finally {
                    exporting = false
                }
            }
        }
    }

    fun navigateTo(index: Int) {
        if (busy || index !in 0..ForgeScreen.EXPORT.ordinal || index > highestScreen) return
        screen = ForgeScreen.entries[index]
    }

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Accent,
            onPrimary = Ink,
            background = Ink,
            surface = Panel,
            onSurface = Bright,
            secondary = Muted,
        )
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = Ink) {
            Box(Modifier.fillMaxSize()) {
                AmbientBackdrop()
                Column(
                    modifier = Modifier
                        .fillMaxSize()
                        .imePadding()
                        .navigationBarsPadding()
                        .padding(horizontal = 22.dp, vertical = 16.dp),
                ) {
                    AppHeader(
                        connected = connectionOnline,
                        configured = githubToken.isNotBlank(),
                        onSettings = { showSettings = true },
                    )
                    Spacer(Modifier.height(17.dp))
                    if (screen != ForgeScreen.FAILURE) {
                        StepRail(
                            active = screen,
                            unlockedThrough = highestScreen,
                            busy = busy,
                            onSelect = ::navigateTo,
                        )
                        Spacer(Modifier.height(17.dp))
                    }

                    AnimatedContent(
                        targetState = screen,
                        modifier = Modifier.weight(1f).fillMaxWidth(),
                        transitionSpec = {
                            if (targetState.ordinal >= initialState.ordinal) {
                                (fadeIn(tween(230)) + slideInHorizontally(tween(260)) { it / 10 })
                                    .togetherWith(fadeOut(tween(150)) + slideOutHorizontally(tween(180)) { -it / 14 })
                            } else {
                                (fadeIn(tween(230)) + slideInHorizontally(tween(260)) { -it / 10 })
                                    .togetherWith(fadeOut(tween(150)) + slideOutHorizontally(tween(180)) { it / 14 })
                            }
                        },
                        label = "forge-process-screen",
                    ) { active ->
                        when (active) {
                            ForgeScreen.SCRIPT -> ScriptScreen(
                                script = script,
                                errorMessage = errorMessage,
                                onScriptChange = { script = it; errorMessage = null },
                                onLoadSample = { script = SAMPLE_SCRIPT; errorMessage = null },
                                onClear = { script = ""; errorMessage = null },
                                onGenerate = startGeneration,
                            )
                            ForgeScreen.GENERATING -> GenerateScreen(
                                progress = progress,
                                stage = stage,
                                busy = busy,
                                errorMessage = errorMessage,
                                jobId = jobId,
                                onEditScript = { screen = ForgeScreen.SCRIPT; errorMessage = null },
                                onRetry = startGeneration,
                            )
                            ForgeScreen.FAILURE -> ScriptFailureScreen(
                                error = scriptError ?: "The generation worker reported an unknown script error.",
                                onEditScript = {
                                    scriptError = null
                                    errorMessage = null
                                    progress = 0
                                    stage = "Ready for a script"
                                    highestScreen = ForgeScreen.SCRIPT.ordinal
                                    screen = ForgeScreen.SCRIPT
                                },
                                onRetry = startGeneration,
                            )
                            ForgeScreen.PREVIEW -> PreviewScreen(
                                previewFile = previewFile,
                                revision = jobId ?: "preview",
                                onContinue = {
                                    highestScreen = ForgeScreen.EXPORT.ordinal
                                    screen = ForgeScreen.EXPORT
                                },
                            )
                            ForgeScreen.EXPORT -> ExportScreen(
                                previewFile = previewFile,
                                exportMessage = exportMessage,
                                exporting = exporting,
                                exported = exported,
                                onDownload = exportAsset,
                                onNewAsset = {
                                    screen = ForgeScreen.SCRIPT
                                    highestScreen = ForgeScreen.SCRIPT.ordinal
                                    progress = 0
                                    stage = "Ready for a script"
                                    errorMessage = null
                                    scriptError = null
                                    jobId = null
                                    previewFile = null
                                    exportMessage = null
                                    exported = false
                                },
                            )
                        }
                    }
                }
                if (showBrandSplash) {
                    BrandSplash()
                }
            }
        }
    }

    if (showSettings) {
        GitHubSettingsDialog(
            initialToken = githubToken,
            onDismiss = { showSettings = false },
            onSave = { token ->
                githubToken = token.trim()
                SecureTokenStore.write(context, githubToken)
                showSettings = false
            },
        )
    }
}


@Composable
private fun BrandSplash() {
    Box(
        modifier = Modifier.fillMaxSize().background(
            Brush.verticalGradient(listOf(Color(0xFF191B22), Ink))
        ),
        contentAlignment = Alignment.Center,
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                Modifier.size(58.dp)
                    .clip(RoundedCornerShape(17.dp))
                    .background(AccentSoft),
                contentAlignment = Alignment.Center,
            ) {
                Text("H", color = Ink, fontSize = 32.sp, fontWeight = FontWeight.Bold)
            }
            Text("HallsForge", color = Bright, fontSize = 25.sp, fontWeight = FontWeight.SemiBold)
            Text("A 3D asset studio", color = Muted, fontSize = 12.sp)
        }
    }
}


@Composable
private fun AmbientBackdrop() {
    Box(
        Modifier.fillMaxSize().background(
            Brush.verticalGradient(
                colors = listOf(Color(0xFF15171D), Ink, Ink),
            )
        )
    )
}

@Composable
private fun rememberFramePhase(periodMillis: Long): Float {
    val phase = remember { mutableFloatStateOf(0f) }
    LaunchedEffect(periodMillis) {
        val periodNanos = periodMillis * 1_000_000L
        var startedAt = 0L
        while (true) {
            withFrameNanos { frameTime ->
                if (startedAt == 0L) startedAt = frameTime
                phase.floatValue = ((frameTime - startedAt) % periodNanos).toFloat() / periodNanos
            }
        }
    }
    return phase.floatValue
}


@Composable
private fun AppHeader(connected: Boolean, configured: Boolean, onSettings: () -> Unit) {
    val pulse = rememberFramePhase(1100L)
    val ledAlpha = if (connected) 0.48f + (0.52f * (0.5f + 0.5f * kotlin.math.sin(pulse * 6.28318f))) else 1f
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Box(
                modifier = Modifier.size(42.dp)
                    .clip(RoundedCornerShape(13.dp))
                    .background(AccentSoft),
                contentAlignment = Alignment.Center,
            ) {
                Text("H", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Bold)
            }
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("HallsForge", color = Bright, fontSize = 18.sp, fontWeight = FontWeight.SemiBold)
                Text("3D asset studio", color = Muted, fontSize = 11.sp)
            }
        }
        Row(
            modifier = Modifier
                .clip(RoundedCornerShape(12.dp))
                .background(Panel)
                .clickable(onClick = onSettings)
                .padding(horizontal = 11.dp, vertical = 9.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            Box(
                Modifier.size(8.dp)
                    .background(
                        if (connected) Color(0xFF55E58A).copy(alpha = ledAlpha) else if (configured) Color(0xFFE2B77D) else Muted,
                        CircleShape,
                    )
                    .border(1.dp, if (connected) Color(0xFF9BFFC0).copy(alpha = ledAlpha) else Color.Transparent, CircleShape)
            )
            Text(
                when { connected -> "Connected"; configured -> "Offline"; else -> "Connect" },
                color = if (connected) Color(0xFF9BFFC0) else Muted,
                fontSize = 11.sp,
                fontWeight = FontWeight.Medium,
            )
        }
    }
}


@Composable
private fun StepRail(
    active: ForgeScreen,
    unlockedThrough: Int,
    busy: Boolean,
    onSelect: (Int) -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .pointerInput(active, unlockedThrough, busy) {
                var horizontalTravel = 0f
                detectHorizontalDragGestures(
                    onHorizontalDrag = { _, amount -> horizontalTravel += amount },
                    onDragEnd = {
                        if (!busy && kotlin.math.abs(horizontalTravel) > 54f) {
                            val next = active.ordinal + if (horizontalTravel < 0f) 1 else -1
                            if (next in 0..unlockedThrough) onSelect(next)
                        }
                        horizontalTravel = 0f
                    },
                    onDragCancel = { horizontalTravel = 0f },
                )
            },
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            ForgeScreen.entries.forEachIndexed { index, _ ->
                Box(
                    modifier = Modifier.weight(1f).height(3.dp)
                        .clip(CircleShape)
                        .background(
                            when {
                                index < active.ordinal -> Accent.copy(alpha = 0.72f)
                                index == active.ordinal -> Accent
                                else -> Hairline
                            }
                        ),
                )
            }
        }
        Spacer(Modifier.height(9.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            ForgeScreen.entries.forEachIndexed { index, step ->
                val available = !busy && index <= unlockedThrough
                Column(
                    modifier = Modifier.weight(1f)
                        .clip(RoundedCornerShape(8.dp))
                        .clickable(enabled = available) { onSelect(index) }
                        .padding(vertical = 4.dp),
                    verticalArrangement = Arrangement.spacedBy(3.dp),
                ) {
                    Text(
                        step.label.lowercase().replaceFirstChar { it.uppercase() },
                        color = when {
                            index == active.ordinal -> Bright
                            index < active.ordinal -> Accent
                            available -> Muted
                            else -> Muted.copy(alpha = 0.55f)
                        },
                        fontSize = 10.sp,
                        fontWeight = if (index == active.ordinal) FontWeight.SemiBold else FontWeight.Medium,
                    )
                    if (index == active.ordinal) {
                        Text("Current step", color = Muted, fontSize = 8.sp)
                    }
                }
            }
        }
    }
}


@Composable
private fun ScriptScreen(
    script: String,
    errorMessage: String?,
    onScriptChange: (String) -> Unit,
    onLoadSample: () -> Unit,
    onClear: () -> Unit,
    onGenerate: () -> Unit,
) {
    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(13.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Eyebrow("01 · Create")
            Text(
                "What are we building?",
                color = Bright,
                fontSize = 27.sp,
                lineHeight = 32.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "Add your Python instructions. HallsForge turns them into a 3D asset.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }

        Column(
            modifier = Modifier.weight(1f).fillMaxWidth()
                .clip(RoundedCornerShape(15.dp))
                .background(PanelInner)
                .border(1.dp, Hairline, RoundedCornerShape(15.dp)),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 13.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text("main.py", color = Bright, fontSize = 12.sp, fontWeight = FontWeight.Medium, fontFamily = FontFamily.Monospace)
                    Text("Python script", color = Muted, fontSize = 10.sp)
                }
                Text("HallsForge 0.9.0", color = Muted, fontSize = 10.sp)
            }
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            Box(
                modifier = Modifier.fillMaxWidth().weight(1f).padding(horizontal = 15.dp, vertical = 13.dp),
            ) {
                if (script.isEmpty()) {
                    Text(
                        "from hallsforge import Mesh, export_glb\n\n# Start building your asset…",
                        color = Muted.copy(alpha = 0.72f),
                        fontSize = 13.sp,
                        lineHeight = 21.sp,
                        fontFamily = FontFamily.Monospace,
                    )
                }
                BasicTextField(
                    value = script,
                    onValueChange = onScriptChange,
                    modifier = Modifier.fillMaxSize(),
                    textStyle = TextStyle(
                        color = Bright,
                        fontSize = 13.sp,
                        lineHeight = 21.sp,
                        fontFamily = FontFamily.Monospace,
                    ),
                    cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                )
            }
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 15.dp, vertical = 10.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("${script.length} characters", color = Muted, fontSize = 10.sp)
                Text(
                    String.format(java.util.Locale.US, "%.1f KB", script.toByteArray(Charsets.UTF_8).size / 1024.0) + " / 48 KB",
                    color = Muted,
                    fontSize = 10.sp,
                )
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                "Load sample",
                color = AccentSoft,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.clickable(onClick = onLoadSample).padding(vertical = 6.dp),
            )
            Text(
                "Clear script",
                color = Muted,
                fontSize = 12.sp,
                modifier = Modifier.clickable(onClick = onClear).padding(vertical = 6.dp),
            )
            Spacer(Modifier.weight(1f))
            Text("48 KB max", color = Muted.copy(alpha = 0.75f), fontSize = 10.sp)
        }
        errorMessage?.let {
            Text(it, color = Color(0xFFE6A3A3), fontSize = 11.sp, lineHeight = 16.sp)
        }
        GlassActionButton(
            text = "Generate asset",
            detail = "Run your script on HallsForge",
            enabled = script.isNotBlank(),
            onClick = onGenerate,
        )
    }
}


@Composable
private fun GenerateScreen(
    progress: Int,
    stage: String,
    busy: Boolean,
    errorMessage: String?,
    jobId: String?,
    onEditScript: () -> Unit,
    onRetry: () -> Unit,
) {
    val runLabel = jobId?.take(10)?.uppercase() ?: "Starting"
    val spinnerPhase = rememberFramePhase(850L)
    val steps = listOf("Prepare worker", "Build geometry", "Run Python script", "Package GLB")
    val thresholds = listOf(14, 48, 88, 100)
    val active = when {
        progress < 14 -> 0
        progress < 48 -> 1
        progress < 88 -> 2
        else -> 3
    }.coerceIn(0, 3)

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Eyebrow("02 · Generate")
            Text(
                if (busy) "Building your model" else if (errorMessage != null) "Generation stopped" else "Build complete",
                color = Bright,
                fontSize = 27.sp,
                lineHeight = 32.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "Live progress from your HallsForge runner.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }

        Column(
            modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Bottom,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text("Progress", color = Muted, fontSize = 11.sp)
                    Text(
                        "${progress.coerceIn(0, 100)}%",
                        color = Bright,
                        fontSize = 38.sp,
                        lineHeight = 42.sp,
                        fontWeight = FontWeight.Light,
                    )
                }
                Column(
                    modifier = Modifier.weight(1f).padding(start = 24.dp, bottom = 4.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    Text(if (busy) "Current task" else "Last task", color = Muted, fontSize = 10.sp)
                    Text(stage, color = Bright, fontSize = 14.sp, lineHeight = 19.sp, fontWeight = FontWeight.Medium)
                    Text(
                        "Run $runLabel",
                        color = Muted,
                        fontSize = 10.sp,
                        fontFamily = FontFamily.Monospace,
                    )
                }
            }
            Box(
                Modifier.fillMaxWidth().height(6.dp).clip(CircleShape).background(Hairline),
            ) {
                Box(
                    Modifier.fillMaxWidth(progress.coerceIn(0, 100) / 100f)
                        .fillMaxHeight()
                        .clip(CircleShape)
                        .background(if (progress >= 100) Color(0xFF35C978) else Color(0xFFFFC247)),
                )
            }
        }

        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Text("Build steps", color = Bright, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
            Text("Each stage updates as the remote worker completes it.", color = Muted, fontSize = 11.sp)
        }

        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            steps.forEachIndexed { index, label ->
                val done = progress >= thresholds[index]
                val current = index == active && busy
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 7.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    Box(
                        Modifier.size(29.dp)
                            .clip(CircleShape)
                            .background(if (done) Color(0xFF173B29) else Panel)
                            .border(1.dp, if (done) Color(0xFF35C978) else if (current) Color(0xFFFFC247) else Hairline, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        when {
                            done -> Text("✓", color = Color(0xFF62E69A), fontSize = 15.sp, fontWeight = FontWeight.Bold)
                            current -> Canvas(Modifier.size(16.dp)) {
                                drawArc(color = Color(0xFFFFC247).copy(alpha = 0.22f), startAngle = 0f, sweepAngle = 360f, useCenter = false, style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round))
                                drawArc(color = Color(0xFFFFC247), startAngle = spinnerPhase * 360f, sweepAngle = 250f, useCenter = false, style = Stroke(width = 2.4.dp.toPx(), cap = StrokeCap.Round))
                            }
                            else -> Text((index + 1).toString(), color = Muted, fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                    Text(
                        label,
                        modifier = Modifier.weight(1f),
                        color = if (done) Color(0xFF75E8A4) else if (current) Color(0xFFFFD16B) else Muted,
                        fontSize = 13.sp,
                        fontWeight = if (current) FontWeight.SemiBold else FontWeight.Normal,
                    )
                    Text(
                        when {
                            done -> "Done"
                            current -> "In progress"
                            else -> "Waiting"
                        },
                        color = if (done) Color(0xFF62E69A) else if (current) Color(0xFFFFC247) else Muted,
                        fontSize = 10.sp,
                    )
                }
                if (index != steps.lastIndex) {
                    Box(Modifier.padding(start = 14.dp).width(1.dp).height(8.dp).background(Hairline))
                }
            }
        }

        Spacer(Modifier.weight(1f))
        if (busy) {
            Text(
                "You can keep this screen open while the runner works.",
                color = Muted,
                fontSize = 11.sp,
            )
        } else {
            errorMessage?.let {
                Text(it, color = Color(0xFFE6A3A3), fontSize = 11.sp, lineHeight = 16.sp)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                GhostActionButton("Edit script", Modifier.weight(1f), onEditScript)
                GlassActionButton("Try again", modifier = Modifier.weight(1.25f), onClick = onRetry)
            }
        }
    }
}


@Composable
private fun ScriptFailureScreen(
    error: String,
    onEditScript: () -> Unit,
    onRetry: () -> Unit,
) {
    val context = LocalContext.current
    var copied by remember(error) { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Eyebrow("Generation error")
            Text(
                "Your script couldn't build this model.",
                color = Bright,
                fontSize = 25.sp,
                lineHeight = 31.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                "The engine returned this exact error. Fix the script and run it again.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }

        Column(
            modifier = Modifier.fillMaxWidth()
                .clip(RoundedCornerShape(15.dp))
                .background(PanelInner)
                .border(1.dp, Hairline, RoundedCornerShape(15.dp))
                .padding(15.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text("Error details", color = Muted, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
            Text(
                error,
                color = Color(0xFFF0C4C4),
                fontSize = 12.sp,
                lineHeight = 19.sp,
                fontFamily = FontFamily.Monospace,
            )
        }

        GlassActionButton(
            text = if (copied) "Error copied" else "Copy error",
            detail = "Copy the exact engine message",
            onClick = {
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                clipboard.setPrimaryClip(ClipData.newPlainText("HallsForge script error", error))
                copied = true
            },
        )

        Spacer(Modifier.weight(1f))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            GhostActionButton("Edit script", Modifier.weight(1f), onEditScript)
            GlassActionButton("Try again", modifier = Modifier.weight(1.25f), onClick = onRetry)
        }
    }
}


@Composable
private fun PreviewScreen(
    previewFile: File?,
    revision: String,
    onContinue: () -> Unit,
) {
    val context = LocalContext.current
    val sizeLabel = previewFile?.let {
        String.format(java.util.Locale.US, "%.1f KB", it.length() / 1024.0)
    } ?: "—"
    var previewError by remember(revision) { mutableStateOf<String?>(null) }
    var previewReady by remember(revision) { mutableStateOf(false) }
    var retryKey by remember(revision) { mutableStateOf(0) }
    var debugLines by remember(revision) {
        mutableStateOf(
            listOf(
                "Preview screen initialized",
                "File: " + (previewFile?.absolutePath ?: "missing"),
                "Exists: " + (previewFile?.isFile == true) +
                    " · bytes: " + (previewFile?.length() ?: 0L),
            )
        )
    }
    fun recordDebug(message: String) {
        debugLines = (debugLines + message).takeLast(30)
    }

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Eyebrow("03 · Preview")
            Text("Inspect your model", color = Bright, fontSize = 27.sp, lineHeight = 32.sp, fontWeight = FontWeight.SemiBold)
            Text("Drag to orbit and pinch to zoom around the finished geometry.", color = Muted, fontSize = 12.sp, lineHeight = 18.sp)
        }

        Box(
            modifier = Modifier.fillMaxWidth().weight(1f)
                .clip(RoundedCornerShape(17.dp))
                .background(Color(0xFF171A21))
                .border(1.dp, Hairline, RoundedCornerShape(17.dp)),
            contentAlignment = Alignment.Center,
        ) {
            if (previewFile != null) {
                ModelPreview(
                    revision = "$revision-$retryKey",
                    previewFile = previewFile,
                    onPreviewError = { message ->
                        previewError = message.takeIf { it.isNotBlank() }
                        if (message.isBlank()) previewReady = false
                    },
                    onPreviewReady = {
                        previewReady = true
                        recordDebug("Android: viewer reported MODEL_LOAD ready")
                    },
                    onDebug = ::recordDebug,
                )
                Row(
                    modifier = Modifier.align(Alignment.TopStart).padding(12.dp)
                        .clip(RoundedCornerShape(9.dp))
                        .background(Color(0xE6191B22))
                        .padding(horizontal = 10.dp, vertical = 7.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(7.dp),
                ) {
                    Box(
                        Modifier.size(6.dp).background(
                            if (previewError != null) Color(0xFFE6A3A3)
                            else if (previewReady) Color(0xFF8DC6A2)
                            else Muted,
                            CircleShape,
                        )
                    )
                    Text(
                        when {
                            previewError != null -> "Preview unavailable"
                            previewReady -> "Model loaded"
                            else -> "Loading model"
                        },
                        color = when { previewError != null -> Color(0xFFFF9A9A); previewReady -> Color(0xFF75E8A4); else -> Color(0xFFFFD16B) },
                        fontSize = 10.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
                Text(
                    "GLB · $sizeLabel",
                    modifier = Modifier.align(Alignment.BottomStart).padding(13.dp),
                    color = Bright.copy(alpha = 0.78f),
                    fontSize = 10.sp,
                    fontFamily = FontFamily.Monospace,
                )
                if (previewError != null) {
                    Column(
                        modifier = Modifier.align(Alignment.Center).padding(18.dp)
                            .clip(RoundedCornerShape(14.dp))
                            .background(Panel)
                            .border(1.dp, Hairline, RoundedCornerShape(14.dp))
                            .padding(16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(9.dp),
                    ) {
                        Text("The 3D preview couldn't load", color = Bright, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                        Text(previewError ?: "Try loading the model again.", color = Muted, fontSize = 11.sp, lineHeight = 16.sp)
                        GhostActionButton(
                            text = "Retry preview",
                            modifier = Modifier.fillMaxWidth(),
                            onClick = { previewError = null; previewReady = false; retryKey++ },
                        )
                    }
                }
            } else {
                Text("The generated model is missing. Generate the asset again.", color = Muted, fontSize = 12.sp)
            }
        }

        Column(
            modifier = Modifier.fillMaxWidth()
                .clip(RoundedCornerShape(12.dp))
                .background(PanelInner)
                .border(1.dp, Hairline, RoundedCornerShape(12.dp))
                .padding(horizontal = 11.dp, vertical = 9.dp),
            verticalArrangement = Arrangement.spacedBy(5.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("PREVIEW DEBUG · ${debugLines.size} EVENTS", color = AccentSoft, fontSize = 9.sp, fontWeight = FontWeight.SemiBold)
                Text(
                    "COPY LOG",
                    modifier = Modifier.clickable {
                        val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                        clipboard.setPrimaryClip(ClipData.newPlainText("HallsForge preview diagnostics", debugLines.joinToString("\\n")))
                    }.padding(horizontal = 5.dp, vertical = 2.dp),
                    color = AccentSoft,
                    fontSize = 9.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
            Text(
                debugLines.takeLast(5).joinToString("\\n"),
                color = Muted,
                fontSize = 9.sp,
                lineHeight = 13.sp,
                fontFamily = FontFamily.Monospace,
                maxLines = 5,
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Drag to orbit", color = Muted, fontSize = 10.sp)
            Text("Pinch to zoom", color = Muted, fontSize = 10.sp)
            Text("GLB ready", color = Color(0xFF75E8A4), fontSize = 10.sp, fontWeight = FontWeight.Medium)
        }
        GlassActionButton(
            text = "Continue to export",
            detail = "GLB file · Ready to save",
            enabled = previewFile?.isFile == true && previewFile.length() >= 20L,
            onClick = onContinue,
        )
    }
}


@Composable
private fun ExportScreen(
    previewFile: File?,
    exportMessage: String?,
    exporting: Boolean,
    exported: Boolean,
    onDownload: () -> Unit,
    onNewAsset: () -> Unit,
) {
    val sizeLabel = previewFile?.let {
        if (it.length() >= 1024L * 1024L) {
            String.format(java.util.Locale.US, "%.2f MB", it.length() / (1024.0 * 1024.0))
        } else {
            String.format(java.util.Locale.US, "%.0f KB", it.length() / 1024.0)
        }
    } ?: "—"

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Eyebrow("04 · Export")
            Text(
                if (exported) "Your asset is saved" else "Ready to export",
                color = Bright,
                fontSize = 27.sp,
                lineHeight = 32.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                if (exported) "The GLB file is now available in your Downloads folder."
                else "Review the file details and save the finished model to your device.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(15.dp))
                .background(Panel).padding(16.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Box(
                Modifier.size(48.dp).clip(RoundedCornerShape(12.dp)).background(AccentSoft),
                contentAlignment = Alignment.Center,
            ) {
                Text("3D", color = Ink, fontWeight = FontWeight.Bold, fontSize = 17.sp)
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("HallsForge model", color = Bright, fontSize = 14.sp, fontWeight = FontWeight.SemiBold)
                Text(previewFile?.name ?: "asset.glb", color = Muted, fontSize = 11.sp, fontFamily = FontFamily.Monospace)
                Text(
                    if (exported) "Saved on this device" else "Ready to save",
                    color = if (exported) Color(0xFF62E69A) else Color(0xFFFFD16B),
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }

        Column(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(15.dp))
                .background(Panel).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(15.dp),
        ) {
            ExportDetail("Format", "GLB · glTF 2.0")
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            ExportDetail("File size", sizeLabel)
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            ExportDetail("Destination", "Downloads / HallsForge")
        }

        if (exportMessage != null) {
            Text(
                exportMessage,
                color = if (exported) Color(0xFF62E69A) else Color(0xFFFF9A9A),
                fontSize = 11.sp,
                lineHeight = 16.sp,
            )
        }

        Spacer(Modifier.weight(1f))
        GlassActionButton(
            text = when {
                exporting -> "Saving model…"
                exported -> "Exported successfully"
                else -> "Download GLB"
            },
            detail = if (exported) "Saved to Downloads / HallsForge" else "Save model to this device",
            enabled = !exporting && !exported && previewFile != null,
            onClick = onDownload,
        )
        GhostActionButton(
            text = "Create another asset",
            modifier = Modifier.fillMaxWidth(),
            onClick = onNewAsset,
        )
    }
}


@Composable
private fun ExportDetail(label: String, value: String, alignEnd: Boolean = false) {
    Column(
        horizontalAlignment = if (alignEnd) Alignment.End else Alignment.Start,
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Text(label, color = Muted, fontSize = 11.sp)
        Text(value, color = Bright, fontSize = 13.sp, fontWeight = FontWeight.Medium)
    }
}


@Composable
private fun Eyebrow(text: String) {
    Text(
        text,
        color = AccentSoft,
        fontSize = 11.sp,
        fontWeight = FontWeight.SemiBold,
        letterSpacing = 0.2.sp,
    )
}


@Composable
private fun GlassActionButton(
    text: String,
    detail: String? = null,
    modifier: Modifier = Modifier.fillMaxWidth(),
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(13.dp)
    Box(
        modifier = modifier.height(if (detail == null) 52.dp else 60.dp)
            .clip(shape)
            .background(if (enabled) AccentSoft else Panel)
            .border(1.dp, if (enabled) Color.White.copy(alpha = 0.18f) else Hairline, shape)
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                text,
                color = if (enabled) Ink else Muted,
                fontSize = 13.sp,
                fontWeight = FontWeight.SemiBold,
            )
            detail?.let {
                Text(
                    it,
                    color = if (enabled) Ink.copy(alpha = 0.66f) else Muted,
                    fontSize = 10.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
}


@Composable
private fun GhostActionButton(
    text: String,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(13.dp)
    Box(
        modifier = modifier.height(52.dp)
            .clip(shape)
            .background(Panel)
            .border(1.dp, Hairline, shape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            text,
            color = Bright,
            fontSize = 12.sp,
            fontWeight = FontWeight.Medium,
        )
    }
}

@Composable
private fun ShimmerSweep() {
    val offset = rememberFramePhase(1050L)
    Box(
        Modifier
            .fillMaxSize()
            .background(
                Brush.horizontalGradient(
                    colors = listOf(Color.Transparent, Color.White.copy(alpha = 0.42f), Color.Transparent),
                    startX = (offset * 1.45f - 0.38f) * 700f,
                    endX = (offset * 1.45f - 0.38f) * 700f + 125f,
                ),
            ),
    )
}


@Composable
private fun GitHubSettingsDialog(
    initialToken: String,
    onDismiss: () -> Unit,
    onSave: (String) -> Unit,
) {
    var token by remember { mutableStateOf(initialToken) }
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 22.dp)
                .clip(RoundedCornerShape(20.dp))
                .background(Panel)
                .border(1.dp, Hairline, RoundedCornerShape(20.dp))
                .padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Eyebrow("Account")
            Text("Connect GitHub", color = Bright, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "Use a fine-grained token limited to jaydencyril67/HallsForge with repository Actions permission set to Read and write.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
            Text(
                "GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens. Your token is encrypted on this device with Android Keystore. Never paste it into a script or share it.",
                color = Bright.copy(alpha = 0.82f),
                fontSize = 11.sp,
                lineHeight = 17.sp,
            )
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(11.dp))
                    .background(PanelInner)
                    .border(1.dp, Hairline, RoundedCornerShape(11.dp))
                    .padding(horizontal = 13.dp, vertical = 14.dp),
            ) {
                if (token.isEmpty()) Text("Fine-grained GitHub token", color = Muted, fontSize = 12.sp)
                BasicTextField(
                    value = token,
                    onValueChange = { token = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    textStyle = TextStyle(color = Bright, fontSize = 13.sp),
                    visualTransformation = PasswordVisualTransformation(),
                    cursorBrush = Brush.verticalGradient(listOf(AccentSoft, AccentSoft)),
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                GhostActionButton("Cancel", Modifier.weight(1f), onDismiss)
                GlassActionButton("Save token", modifier = Modifier.weight(1.3f), onClick = { onSave(token) })
            }
        }
    }
}

@Composable
private fun ModelPreview(
    revision: String,
    previewFile: File,
    onPreviewError: (String) -> Unit,
    onPreviewReady: () -> Unit,
    onDebug: (String) -> Unit,
) {
    AndroidView(
        modifier = Modifier.fillMaxSize(),
        factory = { ctx ->
            val loader = WebViewAssetLoader.Builder()
                .addPathHandler("/models/", object : WebViewAssetLoader.PathHandler {
                    override fun handle(path: String): WebResourceResponse? {
                        if (path != "preview.glb") {
                            return WebResourceResponse(null, null, null).apply {
                                setStatusCodeAndReasonPhrase(404, "Not Found")
                            }
                        }
                        val file = File(ctx.cacheDir, "preview.glb")
                        if (!file.isFile || file.length() < 20L) {
                            return WebResourceResponse(null, null, null).apply {
                                setStatusCodeAndReasonPhrase(404, "Generated model missing")
                            }
                        }
                        return try {
                            WebResourceResponse("model/gltf-binary", null, FileInputStream(file)).apply {
                                responseHeaders = mapOf(
                                    "Cache-Control" to "no-store, no-cache, must-revalidate",
                                    "Access-Control-Allow-Origin" to "*",
                                )
                            }
                        } catch (_: Exception) {
                            WebResourceResponse(null, null, null).apply {
                                setStatusCodeAndReasonPhrase(500, "Could not open generated model")
                            }
                        }
                    }
                })
                .build()

            WebView(ctx).apply {
                setBackgroundColor(android.graphics.Color.rgb(23, 26, 33))
                settings.javaScriptEnabled = true
                settings.domStorageEnabled = true
                settings.allowFileAccess = false
                settings.allowContentAccess = false
                settings.setSupportZoom(false)
                settings.loadsImagesAutomatically = true
                settings.cacheMode = android.webkit.WebSettings.LOAD_NO_CACHE

                webViewClient = object : WebViewClient() {
                    override fun shouldInterceptRequest(
                        view: WebView,
                        request: WebResourceRequest,
                    ): WebResourceResponse? {
                        return loader.shouldInterceptRequest(request.url)
                    }

                    override fun onPageStarted(view: WebView, url: String?, favicon: android.graphics.Bitmap?) {
                        onDebug("Android: WebView page started · " + (url ?: "unknown URL"))
                        onPreviewError("")
                    }

                    override fun onPageFinished(view: WebView, url: String?) {
                        onDebug("Android: WebView page finished")
                        view.evaluateJavascript("window.hallsForgePreviewStart && window.hallsForgePreviewStart()", null)
                    }

                    override fun onReceivedError(
                        view: WebView,
                        request: WebResourceRequest,
                        error: android.webkit.WebResourceError,
                    ) {
                        onDebug(
                            "Android: WebView resource error " + error.errorCode +
                                " · " + error.description + " · " + request.url
                        )
                        if (request.isForMainFrame) {
                            onPreviewError("Preview page failed to open (" + error.errorCode + "). " + error.description)
                        }
                    }

                    override fun onReceivedHttpError(
                        view: WebView,
                        request: WebResourceRequest,
                        response: android.webkit.WebResourceResponse,
                    ) {
                        onDebug(
                            "Android: HTTP " + response.statusCode + " · " + request.url.host +
                                request.url.path
                        )
                        if (request.url.path == "/models/preview.glb") {
                            onPreviewError("The generated GLB could not be read from app storage (HTTP " + response.statusCode + ").")
                        }
                    }
                }

                webChromeClient = object : android.webkit.WebChromeClient() {
                    override fun onConsoleMessage(message: android.webkit.ConsoleMessage): Boolean {
                        val text = message.message()
                        if (text.startsWith("HALLSFORGE_DEBUG:")) {
                            onDebug(text.substringAfter("HALLSFORGE_DEBUG:").take(220))
                        } else if (message.messageLevel() == android.webkit.ConsoleMessage.MessageLevel.ERROR) {
                            onDebug("JS console error: " + text.take(220))
                        }
                        if (text.contains("HALLSFORGE_PREVIEW_READY")) {
                            onPreviewReady()
                        } else if (message.messageLevel() == android.webkit.ConsoleMessage.MessageLevel.ERROR &&
                            text.contains("HALLSFORGE_PREVIEW_ERROR:")
                        ) {
                            onPreviewError(text.substringAfter("HALLSFORGE_PREVIEW_ERROR:").take(180))
                        }
                        return true
                    }
                }

                tag = revision
                onDebug("Android: WebView created · JavaScript enabled")
                if (!previewFile.isFile || previewFile.length() < 20L) {
                    onDebug("Android: GLB missing or smaller than 20 bytes")
                    onPreviewError("The generated GLB is missing or incomplete in app storage.")
                } else {
                    val header = runCatching {
                        FileInputStream(previewFile).use { input ->
                            val bytes = ByteArray(12)
                            if (input.read(bytes) == 12) {
                                "magic=" + String(bytes, 0, 4, Charsets.US_ASCII) +
                                    " · version=" + java.nio.ByteBuffer.wrap(bytes, 4, 4)
                                        .order(java.nio.ByteOrder.LITTLE_ENDIAN).int +
                                    " · declaredBytes=" + java.nio.ByteBuffer.wrap(bytes, 8, 4)
                                        .order(java.nio.ByteOrder.LITTLE_ENDIAN).int
                            } else "header incomplete"
                        }
                    }.getOrElse { "header read failed: " + it.message }
                    onDebug("Android: GLB file check · " + previewFile.length() + " bytes · " + header)
                    try {
                        val html = ctx.assets.open("model_viewer.html").bufferedReader(Charsets.UTF_8).use { it.readText() }
                        onDebug("Android: viewer HTML asset found · " + html.length + " characters")
                        loadDataWithBaseURL(
                            "$APP_ASSET_ORIGIN/assets/",
                            html,
                            "text/html",
                            "UTF-8",
                            null,
                        )
                    } catch (exception: Exception) {
                        onDebug("Android: viewer HTML asset read failed · " + (exception.message ?: "unknown error"))
                        onPreviewError("The built-in 3D viewer page is missing from this app build.")
                    }
                }
            }
        },
        update = { webView ->
            if (webView.tag != revision) {
                webView.tag = revision
                webView.reload()
            }
            if (!previewFile.isFile || previewFile.length() < 20L) {
                onPreviewError("The generated GLB is missing or incomplete in app storage.")
            }
        },
    )
}

private data class GenerationProgress(
    val status: String,
    val conclusion: String,
    val progress: Int,
    val stage: String,
)

private object GitHubActionsClient {
    const val MAX_SCRIPT_BYTES = 48 * 1024
    private const val API_ROOT = "https://api.github.com"
    private const val REPOSITORY = "jaydencyril67/HallsForge"
    private const val WORKFLOW_FILE = "generate-asset.yml"
    private const val API_VERSION = "2026-03-10"
    private const val MAX_ASSET_BYTES = 50L * 1024L * 1024L

    fun checkConnection(token: String) {
        apiRequest(token, "GET", "/actions/workflows/generate-asset.yml")
    }

    fun dispatchGeneration(token: String, jobId: String, script: String): Long {
        val inputs = JSONObject()
            .put("job_id", jobId)
            .put("script", script)
        val body = JSONObject()
            .put("ref", "main")
            .put("inputs", inputs)
        val response = apiRequest(
            token,
            "POST",
            "/actions/workflows/" + WORKFLOW_FILE + "/dispatches",
            body,
        )
        val runId = runCatching {
            JSONObject(response.body).optLong("workflow_run_id", 0L)
        }.getOrDefault(0L)
        if (runId > 0L) return runId

        // Compatibility fallback for GitHub API versions that return 204 without a run ID.
        repeat(20) {
            val runs = apiRequest(
                token,
                "GET",
                "/actions/workflows/" + WORKFLOW_FILE + "/runs?event=workflow_dispatch&branch=main&per_page=20",
            ).json()
            val items = runs.optJSONArray("workflow_runs")
            if (items != null) {
                for (index in 0 until items.length()) {
                    val candidate = items.optJSONObject(index) ?: continue
                    val title = candidate.optString("display_title") + " " + candidate.optString("name")
                    if (title.contains(jobId)) {
                        val candidateId = candidate.optLong("id", 0L)
                        if (candidateId > 0L) return candidateId
                    }
                }
            }
            Thread.sleep(1000)
        }
        throw IllegalStateException("GitHub accepted the request but did not return its workflow run ID.")
    }

    fun getGenerationProgress(token: String, runId: Long): GenerationProgress {
        val run = apiRequest(token, "GET", "/actions/runs/" + runId).json()
        val status = run.optString("status", "queued")
        val conclusion = run.optString("conclusion", "")
        if (status == "completed") {
            return GenerationProgress(status, conclusion, 100, "GitHub Actions run " + conclusion)
        }

        val jobsResponse = apiRequest(
            token,
            "GET",
            "/actions/runs/" + runId + "/jobs?per_page=20",
        ).json()
        val jobs = jobsResponse.optJSONArray("jobs")
        var currentStep = ""
        var completedSteps = 0
        if (jobs != null) {
            for (jobIndex in 0 until jobs.length()) {
                val job = jobs.optJSONObject(jobIndex) ?: continue
                val steps = job.optJSONArray("steps") ?: continue
                for (stepIndex in 0 until steps.length()) {
                    val step = steps.optJSONObject(stepIndex) ?: continue
                    if (step.optString("status") == "completed") completedSteps++
                    if (step.optString("status") == "in_progress") {
                        currentStep = step.optString("name")
                        break
                    }
                }
                if (currentStep.isNotBlank()) break
            }
        }

        val lower = currentStep.lowercase()
        val percent = when {
            lower.contains("validate") -> 14
            lower.contains("build") -> 30
            lower.contains("run script") -> 62
            lower.contains("upload") -> 92
            status == "queued" -> 4
            else -> (7 + completedSteps * 7).coerceAtMost(88)
        }
        val stage = currentStep.ifBlank {
            if (status == "queued") "Waiting for a GitHub Actions runner"
            else "GitHub Actions is preparing the generation job"
        }
        return GenerationProgress(status, conclusion, percent, stage)
    }

    fun getScriptError(token: String, runId: Long): String? {
        val jobsResponse = apiRequest(
            token,
            "GET",
            "/actions/runs/" + runId + "/jobs?per_page=20",
        ).json()
        val jobs = jobsResponse.optJSONArray("jobs") ?: return null
        var failedJobId = 0L
        for (index in 0 until jobs.length()) {
            val job = jobs.optJSONObject(index) ?: continue
            if (job.optString("conclusion") == "failure") {
                failedJobId = job.optLong("id", 0L)
                if (failedJobId > 0L) break
            }
        }
        if (failedJobId <= 0L) return null

        val archive = downloadJobLogs(token, failedJobId)
        java.util.zip.ZipInputStream(java.io.ByteArrayInputStream(archive)).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                if (!entry.isDirectory) {
                    val bytes = readLimited(zip, 2 * 1024 * 1024)
                    val log = String(bytes, Charsets.UTF_8)
                    val marker = "GENERATION_ERROR:"
                    val markerIndex = log.indexOf(marker)
                    if (markerIndex >= 0) {
                        val messageStart = markerIndex + marker.length
                        val lineEnd = log.indexOf('\n', messageStart).let {
                            if (it < 0) log.length else it
                        }
                        val exactError = log.substring(messageStart, lineEnd).trimEnd('\r').trim()
                        if (exactError.isNotBlank()) return exactError
                    }
                }
                zip.closeEntry()
            }
        }
        return null
    }

    private fun downloadJobLogs(token: String, jobId: Long): ByteArray {
        val logConnection = (URL(API_ROOT + "/repos/" + REPOSITORY + "/actions/jobs/" + jobId + "/logs")
            .openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            connectTimeout = 20000
            readTimeout = 30000
            requestMethod = "GET"
            setRequestProperty("Authorization", "Bearer " + token)
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("X-GitHub-Api-Version", API_VERSION)
            setRequestProperty("User-Agent", "HallsForge-Android")
        }
        val downloadUrl = try {
            val code = logConnection.responseCode
            if (code !in 300..399) {
                val details = logConnection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw IllegalStateException("GitHub could not provide generation diagnostics (" + code + "). " + details)
            }
            logConnection.getHeaderField("Location")
                ?: throw IllegalStateException("GitHub did not provide the generation log download link.")
        } finally {
            logConnection.disconnect()
        }
        if (!downloadUrl.startsWith("https://")) {
            throw IllegalStateException("GitHub returned an insecure generation log link.")
        }

        val downloadConnection = (URL(downloadUrl).openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = true
            connectTimeout = 20000
            readTimeout = 45000
            requestMethod = "GET"
            setRequestProperty("User-Agent", "HallsForge-Android")
        }
        try {
            val code = downloadConnection.responseCode
            if (code !in 200..299) {
                throw IllegalStateException("Generation log download failed (" + code + ").")
            }
            return downloadConnection.inputStream.use { readLimited(it, 8 * 1024 * 1024) }
        } finally {
            downloadConnection.disconnect()
        }
    }

    private fun readLimited(input: java.io.InputStream, maxBytes: Int): ByteArray {
        val output = java.io.ByteArrayOutputStream()
        val buffer = ByteArray(8192)
        var total = 0
        while (true) {
            val count = input.read(buffer)
            if (count < 0) break
            total += count
            if (total > maxBytes) {
                throw IllegalStateException("Generation logs exceeded the diagnostic size limit.")
            }
            output.write(buffer, 0, count)
        }
        return output.toByteArray()
    }

    fun downloadGeneratedAsset(token: String, runId: Long, jobId: String, destination: File) {
        val artifactName = "hallsforge-" + jobId
        var artifactId = 0L
        for (attempt in 0 until 5) {
            val response = apiRequest(
                token,
                "GET",
                "/actions/runs/" + runId + "/artifacts?name=" + artifactName + "&per_page=10",
            ).json()
            val artifacts = response.optJSONArray("artifacts")
            if (artifacts != null) {
                for (index in 0 until artifacts.length()) {
                    val artifact = artifacts.optJSONObject(index) ?: continue
                    if (artifact.optString("name") == artifactName && !artifact.optBoolean("expired", true)) {
                        artifactId = artifact.optLong("id", 0L)
                        break
                    }
                }
            }
            if (artifactId > 0L) break
            if (attempt < 4) Thread.sleep(1200)
        }
        if (artifactId <= 0L) {
            throw IllegalStateException("GitHub Actions completed, but the generated GLB artifact was not found.")
        }
        downloadArtifactZip(token, artifactId, destination)
    }

    private fun downloadArtifactZip(token: String, artifactId: Long, destination: File) {
        val apiConnection = (URL(API_ROOT + "/repos/" + REPOSITORY + "/actions/artifacts/" + artifactId + "/zip")
            .openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            connectTimeout = 20000
            readTimeout = 30000
            requestMethod = "GET"
            setRequestProperty("Authorization", "Bearer " + token)
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("X-GitHub-Api-Version", API_VERSION)
            setRequestProperty("User-Agent", "HallsForge-Android")
        }
        val redirect = try {
            val code = apiConnection.responseCode
            if (code !in 300..399) {
                val details = apiConnection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                throw IllegalStateException("GitHub could not prepare the artifact download (" + code + "). " + details)
            }
            apiConnection.getHeaderField("Location")
                ?: throw IllegalStateException("GitHub did not provide the artifact download link.")
        } finally {
            apiConnection.disconnect()
        }

        // The Location is a short-lived signed URL. Do not forward the GitHub token to it.
        var downloadUrl = URL(redirect)
        var redirects = 0
        while (redirects < 4) {
            if (downloadUrl.protocol != "https") {
                throw IllegalStateException("GitHub returned an insecure artifact download link.")
            }
            val connection = (downloadUrl.openConnection() as HttpURLConnection).apply {
                instanceFollowRedirects = false
                connectTimeout = 20000
                readTimeout = 120000
                requestMethod = "GET"
            }
            val code = connection.responseCode
            if (code in 300..399) {
                val next = connection.getHeaderField("Location")
                    ?: throw IllegalStateException("Artifact download redirect was incomplete.")
                connection.disconnect()
                downloadUrl = URL(downloadUrl, next)
                redirects++
                continue
            }
            if (code !in 200..299) {
                connection.disconnect()
                throw IllegalStateException("Artifact download failed (" + code + ").")
            }
            try {
                connection.inputStream.use { input ->
                    extractGlb(input, destination)
                }
            } finally {
                connection.disconnect()
            }
            return
        }
        throw IllegalStateException("Artifact download used too many redirects.")
    }

    private fun extractGlb(archive: java.io.InputStream, destination: File) {
        val parent = destination.parentFile
            ?: throw IllegalStateException("The preview folder is unavailable.")
        if (!parent.exists() && !parent.mkdirs()) {
            throw IllegalStateException("Could not create the preview folder.")
        }
        val temporary = File(parent, destination.name + ".part")
        temporary.delete()
        var found = false
        try {
            ZipInputStream(archive).use { zip ->
                while (true) {
                    val entry = zip.nextEntry ?: break
                    if (!entry.isDirectory && entry.name.substringAfterLast('/') == "output.glb") {
                        if (found) throw IllegalStateException("The artifact contains duplicate GLB outputs.")
                        var written = 0L
                        FileOutputStream(temporary).use { output ->
                            val buffer = ByteArray(8192)
                            while (true) {
                                val count = zip.read(buffer)
                                if (count < 0) break
                                written += count
                                if (written > MAX_ASSET_BYTES) {
                                    throw IllegalStateException("Generated GLB exceeds the 50 MB limit.")
                                }
                                output.write(buffer, 0, count)
                            }
                        }
                        if (written < 20L) throw IllegalStateException("Generated GLB is incomplete.")
                        val header = ByteArray(4)
                        FileInputStream(temporary).use { file ->
                            if (file.read(header) != 4 || String(header, Charsets.US_ASCII) != "glTF") {
                                throw IllegalStateException("The generated file is not a valid GLB.")
                            }
                        }
                        found = true
                    }
                    zip.closeEntry()
                }
            }
            if (!found) throw IllegalStateException("The downloaded artifact did not contain output.glb.")
            if (destination.exists() && !destination.delete()) {
                throw IllegalStateException("Could not replace the previous preview file.")
            }
            if (!temporary.renameTo(destination)) {
                throw IllegalStateException("Could not save the generated preview file.")
            }
        } catch (exception: Exception) {
            temporary.delete()
            throw exception
        }
    }

    private data class ApiResponse(val code: Int, val body: String) {
        fun json(): JSONObject = if (body.isBlank()) JSONObject() else JSONObject(body)
    }

    private fun apiRequest(
        token: String,
        method: String,
        path: String,
        body: JSONObject? = null,
    ): ApiResponse {
        val connection = (URL(API_ROOT + "/repos/" + REPOSITORY + path)
            .openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            requestMethod = method
            connectTimeout = 20000
            readTimeout = 35000
            setRequestProperty("Authorization", "Bearer " + token)
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("X-GitHub-Api-Version", API_VERSION)
            setRequestProperty("User-Agent", "HallsForge-Android")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (body != null) {
                connection.outputStream.use { output ->
                    output.write(body.toString().toByteArray(Charsets.UTF_8))
                }
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val payload = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(payload).optString("message") }.getOrNull()
                    ?.takeIf { it.isNotBlank() }
                val message = when (code) {
                    401 -> "GitHub rejected the token. Check that it is valid and has not expired."
                    403 -> "GitHub denied access. The HallsForge token needs repository Actions permission set to Read and write."
                    404 -> "The HallsForge workflow or generation run could not be found."
                    422 -> "GitHub rejected the generation request. Check the script size and workflow inputs."
                    else -> detail ?: "GitHub API request failed (" + code + ")."
                }
                throw IllegalStateException(message)
            }
            return ApiResponse(code, payload)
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
    private const val ALIAS = "hallsforge-github-token"
    private const val PREF_KEY = "encrypted_github_token"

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
