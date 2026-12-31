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

private val Ink = Color(0xFF08060D)
private val Panel = Color(0xFF171321)
private val PanelInner = Color(0xFF0D0A14)
private val Accent = Color(0xFFB78CFF)
private val AccentSoft = Color(0xFFE6D5FF)
private val Muted = Color(0xFF9B91AA)
private val Bright = Color(0xFFF4F0FA)
private val Hairline = Color(0xFF352944)
private const val PREFS = "hallsforge_settings"
private const val APP_ASSET_ORIGIN = "https://appassets.androidplatform.net"

private enum class ForgeScreen(val label: String, val eyebrow: String, val title: String, val subtitle: String) {
    SCRIPT("CREATE", "01 / CREATE", "Create something precise.", "Paste your HallsForge Python script and send it to the geometry engine."),
    GENERATING("GENERATE", "02 / GENERATE", "Geometry is in motion.", "Your script is running in an isolated HallsForge worker."),
    PREVIEW("PREVIEW", "03 / INSPECT", "Your model is ready.", "Inspect the generated geometry before exporting it."),
    EXPORT("EXPORT", "04 / DELIVER", "Take your asset with you.", "Your GLB is ready to save on this device.")
}

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.rgb(7, 7, 13)
        window.navigationBarColor = android.graphics.Color.rgb(7, 7, 13)
        window.decorView.systemUiVisibility = 0
        setContent { HallsForgeApp() }
    }
}

@Composable
private fun HallsForgeApp() {
    var showBrandSplash by remember { mutableStateOf(true) }
    LaunchedEffect(Unit) {
        delay(1650)
        showBrandSplash = false
    }
    val context = LocalContext.current
    var githubToken by remember { mutableStateOf(SecureTokenStore.read(context)) }
    var showSettings by remember { mutableStateOf(githubToken.isBlank()) }
    var script by remember { mutableStateOf(SAMPLE_SCRIPT) }
    var screen by remember { mutableStateOf(ForgeScreen.SCRIPT) }
    var highestScreen by remember { mutableStateOf(ForgeScreen.SCRIPT.ordinal) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("Ready for a script") }
    var progress by remember { mutableStateOf(0) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var jobId by remember { mutableStateOf<String?>(null) }
    var previewFile by remember { mutableStateOf<File?>(null) }
    var exportMessage by remember { mutableStateOf<String?>(null) }
    var exporting by remember { mutableStateOf(false) }
    var exported by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()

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
                                throw IllegalStateException(
                                    "GitHub Actions finished with " + update.conclusion +
                                        ". Open the run: https://github.com/jaydencyril67/HallsForge/actions/runs/" + runId
                                )
                            }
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
        if (busy || index !in ForgeScreen.entries.indices || index > highestScreen) return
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
                        .padding(horizontal = 18.dp, vertical = 12.dp),
                ) {
                    AppHeader(
                        connected = githubToken.isNotBlank(),
                        onSettings = { showSettings = true },
                    )
                    Spacer(Modifier.height(17.dp))
                    StepRail(
                        active = screen,
                        unlockedThrough = highestScreen,
                        busy = busy,
                        onSelect = ::navigateTo,
                    )
                    Spacer(Modifier.height(17.dp))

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
    val pulse by androidx.compose.animation.core.animateFloatAsState(
        targetValue = 1f,
        animationSpec = tween(durationMillis = 1100),
        label = "brand-splash-pulse",
    )
    Box(
        modifier = Modifier.fillMaxSize().background(
            Brush.radialGradient(
                colors = listOf(Color(0xFF211039), Color(0xFF0D0A16), Color(0xFF08060D)),
                radius = 1050f,
            )
        ),
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.fillMaxSize()) {
            val center = Offset(size.width / 2f, size.height * 0.43f)
            val radius = size.minDimension * 0.30f
            drawCircle(Color(0x333F1B70), radius * 1.32f, center)
            drawCircle(
                brush = Brush.sweepGradient(
                    listOf(Color(0xFF9D65FF), Color(0xFF442078), Color(0xFFE1C8FF), Color(0xFF9D65FF)),
                    center,
                ),
                radius = radius,
                center = center,
                style = Stroke(width = 5.dp.toPx()),
            )
            drawCircle(
                Color(0xFFB98BFF),
                radius * 0.92f,
                center,
                style = Stroke(width = 1.2.dp.toPx()),
            )
            val h = Path().apply {
                moveTo(center.x - radius * .38f, center.y - radius * .55f)
                lineTo(center.x - radius * .17f, center.y - radius * .55f)
                lineTo(center.x - radius * .17f, center.y - radius * .10f)
                lineTo(center.x + radius * .17f, center.y - radius * .10f)
                lineTo(center.x + radius * .17f, center.y - radius * .55f)
                lineTo(center.x + radius * .38f, center.y - radius * .55f)
                lineTo(center.x + radius * .38f, center.y + radius * .55f)
                lineTo(center.x + radius * .17f, center.y + radius * .55f)
                lineTo(center.x + radius * .17f, center.y + radius * .10f)
                lineTo(center.x - radius * .17f, center.y + radius * .10f)
                lineTo(center.x - radius * .17f, center.y + radius * .55f)
                lineTo(center.x - radius * .38f, center.y + radius * .55f)
                close()
            }
            drawPath(h, Brush.linearGradient(
                listOf(Color(0xFFFFFFFF), Color(0xFF9FA9BC), Color(0xFFECE8F5)),
                Offset(center.x - radius, center.y - radius),
                Offset(center.x + radius, center.y + radius),
            ))
        }
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            modifier = Modifier.padding(top = 250.dp),
        ) {
            Text(
                "HALLSFORGE",
                color = Color(0xFFF5F1FF),
                fontSize = 27.sp,
                fontWeight = FontWeight.Black,
                letterSpacing = 5.sp,
            )
            Spacer(Modifier.height(9.dp))
            Text(
                "GEOMETRY, FORGED.",
                color = Color(0xFFB58AEF),
                fontSize = 9.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 2.8.sp,
            )
            Spacer(Modifier.height(28.dp))
            Box(
                Modifier.width(92.dp).height(2.dp)
                    .background(Color(0xFF332347), RoundedCornerShape(2.dp))
            ) {
                Box(
                    Modifier.fillMaxWidth(pulse).height(2.dp)
                        .background(
                            Brush.horizontalGradient(listOf(Color(0xFF6335A0), Color(0xFFD8B8FF))),
                            RoundedCornerShape(2.dp),
                        )
                )
            }
        }
    }
}

@Composable
private fun AmbientBackdrop() {
    val phase = rememberFramePhase(18000L)
    Canvas(Modifier.fillMaxSize()) {
        val radius = size.minDimension * 0.85f
        val firstCenter = Offset(
            x = size.width * (0.10f + phase * 0.58f),
            y = size.height * 0.08f,
        )
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(Accent.copy(alpha = 0.13f), Color.Transparent),
                center = firstCenter,
                radius = radius,
            ),
            radius = radius,
            center = firstCenter,
        )
        val secondCenter = Offset(size.width * 0.96f, size.height * 0.78f)
        drawCircle(
            brush = Brush.radialGradient(
                colors = listOf(Color(0xFF59377D).copy(alpha = 0.13f), Color.Transparent),
                center = secondCenter,
                radius = radius * 0.72f,
            ),
            radius = radius * 0.72f,
            center = secondCenter,
        )
    }
}

/**
 * Frame-clock driven motion deliberately avoids the platform animator-duration scale.
 * Ambient movement and generation shimmer therefore continue even when Android's
 * system animation setting is reduced or disabled.
 */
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
private fun AppHeader(connected: Boolean, onSettings: () -> Unit) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
            Box(
                modifier = Modifier
                    .size(39.dp)
                    .clip(RoundedCornerShape(13.dp))
                    .background(Brush.linearGradient(listOf(Color(0xFFEBDFFF), Color(0xFFC49AFF), Color(0xFF6840A0))))
                    .border(1.dp, Color.White.copy(alpha = 0.22f), RoundedCornerShape(13.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Text("H", color = Ink, fontSize = 23.sp, fontWeight = FontWeight.Black)
            }
            Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                Text("HALLSFORGE", color = Bright, fontSize = 16.sp, fontWeight = FontWeight.Black, letterSpacing = 2.1.sp)
                Text("3D ASSET GENERATOR", color = Muted, fontSize = 8.sp, letterSpacing = 1.65.sp)
            }
        }
        Row(
            modifier = Modifier
                .clip(CircleShape)
                .background(Color.White.copy(alpha = 0.035f))
                .border(1.dp, Color.White.copy(alpha = 0.09f), CircleShape)
                .clickable(onClick = onSettings)
                .padding(horizontal = 12.dp, vertical = 9.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            Box(Modifier.size(6.dp).background(if (connected) Accent else Color(0xFFFFC477), CircleShape))
            Text(if (connected) "CONNECTED" else "CONNECT", color = if (connected) Accent else Bright, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.9.sp)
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
            verticalAlignment = Alignment.CenterVertically,
        ) {
            ForgeScreen.entries.forEachIndexed { index, step ->
                Box(
                    modifier = Modifier
                        .weight(1f)
                        .height(3.dp)
                        .clip(CircleShape)
                        .background(if (index <= active.ordinal) Accent else Color.White.copy(alpha = 0.10f)),
                )
            }
        }
        Spacer(Modifier.height(10.dp))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
            ForgeScreen.entries.forEachIndexed { index, step ->
                val available = !busy && index <= unlockedThrough
                Column(
                    modifier = Modifier
                        .weight(1f)
                        .clip(RoundedCornerShape(7.dp))
                        .clickable(enabled = available) { onSelect(index) }
                        .padding(vertical = 3.dp),
                    horizontalAlignment = Alignment.Start,
                ) {
                    Text(
                        step.label,
                        color = if (index == active.ordinal) Accent else if (available) Bright.copy(alpha = 0.75f) else Muted.copy(alpha = 0.55f),
                        fontSize = 8.sp,
                        fontWeight = if (index == active.ordinal) FontWeight.Bold else FontWeight.Medium,
                        letterSpacing = 0.7.sp,
                    )
                }
            }
        }
        Spacer(Modifier.height(5.dp))
        Text("SWIPE HERE TO MOVE  ·  TAP UNLOCKED STEPS", color = Muted.copy(alpha = 0.65f), fontSize = 7.sp, letterSpacing = 0.75.sp)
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
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.weight(1f)) {
                Eyebrow("01 / CREATE")
                Text("Start with a script.", color = Bright, fontSize = 25.sp, lineHeight = 30.sp, fontWeight = FontWeight.SemiBold)
                Text("Write the geometry instructions. HallsForge builds the asset.", color = Muted, fontSize = 11.sp, lineHeight = 16.sp)
            }
            Text("PYTHON", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.1.sp)
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                Box(Modifier.size(7.dp).background(Accent, CircleShape))
                Text("main.py", color = Bright, fontSize = 10.sp, fontWeight = FontWeight.SemiBold, fontFamily = FontFamily.Monospace)
            }
            Text("HALLSFORGE 0.9", color = Muted, fontSize = 8.sp, letterSpacing = 0.9.sp)
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .heightIn(min = 155.dp)
                .clip(RoundedCornerShape(17.dp))
                .background(Brush.linearGradient(listOf(Color(0xE51A1424), Color(0xD10B0811))))
                .border(1.dp, Color.White.copy(alpha = 0.12f), RoundedCornerShape(17.dp)),
        ) {
            Column(Modifier.fillMaxSize()) {
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 10.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                        Box(Modifier.size(6.dp).background(Color(0xFFFF7777), CircleShape))
                        Box(Modifier.size(6.dp).background(Color(0xFFFFC66B), CircleShape))
                        Box(Modifier.size(6.dp).background(Accent, CircleShape))
                    }
                    Text("SCRIPT EDITOR", color = Muted, fontSize = 8.sp, letterSpacing = 1.1.sp)
                    Text("EDITABLE", color = Accent.copy(alpha = 0.9f), fontSize = 8.sp, letterSpacing = 0.8.sp)
                }
                Box(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .padding(horizontal = 14.dp, vertical = 8.dp),
                ) {
                    if (script.isEmpty()) {
                        Text(
                            "from hallsforge import Mesh, export_glb\n\n# Start building your asset…",
                            color = Muted.copy(alpha = 0.68f),
                            fontSize = 12.sp,
                            lineHeight = 20.sp,
                            fontFamily = FontFamily.Monospace,
                        )
                    }
                    BasicTextField(
                        value = script,
                        onValueChange = onScriptChange,
                        modifier = Modifier.fillMaxSize(),
                        textStyle = TextStyle(
                            color = Color(0xFFF0EAF8),
                            fontSize = 12.sp,
                            lineHeight = 19.sp,
                            fontFamily = FontFamily.Monospace,
                        ),
                        cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                    )
                }
                Box(Modifier.fillMaxWidth().height(1.dp).background(Color.White.copy(alpha = 0.07f)))
                Row(
                    modifier = Modifier.fillMaxWidth().padding(horizontal = 14.dp, vertical = 9.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(script.length.toString() + " CHARACTERS", color = Muted, fontSize = 8.sp, letterSpacing = 0.75.sp)
                    Text(
                        String.format(java.util.Locale.US, "%.1f KB", script.toByteArray(Charsets.UTF_8).size / 1024.0) + " / 48 KB",
                        color = Muted,
                        fontSize = 8.sp,
                    )
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("LOAD SAMPLE", color = Accent, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.7.sp, modifier = Modifier.clickable(onClick = onLoadSample).padding(vertical = 5.dp))
            Text("CLEAR", color = Muted, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.7.sp, modifier = Modifier.clickable(onClick = onClear).padding(vertical = 5.dp))
            Spacer(Modifier.weight(1f))
            Text("48 KB MAX", color = Muted.copy(alpha = 0.7f), fontSize = 8.sp, letterSpacing = 0.6.sp)
        }
        errorMessage?.let {
            Text(it, color = Color(0xFFFF9292), fontSize = 10.sp, lineHeight = 15.sp)
        }
        GlassActionButton(
            text = "GENERATE MODEL",
            detail = "SEND SCRIPT TO HALLSFORGE",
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
    val steps = listOf("PREPARE WORKER", "BUILD GEOMETRY", "RUN PYTHON SCRIPT", "PACKAGE GLB")
    val thresholds = listOf(14, 48, 88, 100)
    val active = when {
        progress < 14 -> 0
        progress < 48 -> 1
        progress < 88 -> 2
        else -> 3
    }.coerceIn(0, 3)

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(13.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Eyebrow("02 / GENERATE")
            Text("Build in progress.", color = Bright, fontSize = 25.sp, lineHeight = 30.sp, fontWeight = FontWeight.SemiBold)
            Text("Live activity from the remote HallsForge runner.", color = Muted, fontSize = 11.sp)
        }

        Row(
            modifier = Modifier.fillMaxWidth().weight(1f, fill = false),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(18.dp),
        ) {
            Box(contentAlignment = Alignment.Center, modifier = Modifier.size(142.dp)) {
                Canvas(Modifier.fillMaxSize()) {
                    drawArc(
                        color = Color.White.copy(alpha = 0.075f),
                        startAngle = -90f,
                        sweepAngle = 360f,
                        useCenter = false,
                        style = Stroke(width = 8.dp.toPx(), cap = StrokeCap.Round),
                    )
                    drawArc(
                        brush = Brush.sweepGradient(listOf(Color(0xFF7546B5).copy(alpha = 0.55f), AccentSoft, Accent)),
                        startAngle = -90f,
                        sweepAngle = 360f * progress.coerceIn(0, 100) / 100f,
                        useCenter = false,
                        style = Stroke(width = 8.dp.toPx(), cap = StrokeCap.Round),
                    )
                }
                Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(1.dp)) {
                    Text(progress.toString() + "%", color = Bright, fontSize = 35.sp, fontWeight = FontWeight.Light)
                    Text(if (busy) "RUNNING" else "STOPPED", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.4.sp)
                }
            }
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text(if (busy) "CURRENT OPERATION" else "LAST OPERATION", color = Muted, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
                Text(stage, color = Bright, fontSize = 15.sp, lineHeight = 19.sp, fontWeight = FontWeight.SemiBold)
                Text("RUN  ·  " + (jobId?.take(10)?.uppercase() ?: "STARTING"), color = Muted, fontSize = 8.sp, letterSpacing = 0.8.sp, fontFamily = FontFamily.Monospace)
            }
        }

        Column(verticalArrangement = Arrangement.spacedBy(11.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("PROCESS PIPELINE", color = Bright, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.05.sp)
                Text(progress.toString() + "%", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold)
            }
            steps.forEachIndexed { index, label ->
                val done = progress >= thresholds[index]
                val current = index == active && busy
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Box(
                        Modifier.size(8.dp)
                            .background(
                                when {
                                    done -> Accent
                                    current -> AccentSoft
                                    else -> Color.White.copy(alpha = 0.13f)
                                },
                                CircleShape,
                            )
                    )
                    Text(
                        label,
                        modifier = Modifier.weight(1f),
                        color = if (done || current) Bright else Muted.copy(alpha = 0.7f),
                        fontSize = 9.sp,
                        fontWeight = if (current) FontWeight.Bold else FontWeight.Medium,
                        letterSpacing = 0.85.sp,
                    )
                    Text(
                        when {
                            done -> "DONE"
                            current -> "ACTIVE"
                            else -> "QUEUED"
                        },
                        color = if (done || current) Accent else Muted.copy(alpha = 0.55f),
                        fontSize = 7.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = 0.7.sp,
                    )
                }
            }
        }

        Box(
            Modifier.fillMaxWidth().height(5.dp).clip(CircleShape)
                .background(Color.White.copy(alpha = 0.08f)),
        ) {
            Box(
                Modifier.fillMaxWidth(progress.coerceIn(0, 100) / 100f).fillMaxHeight()
                    .clip(CircleShape)
                    .background(Brush.horizontalGradient(listOf(Color(0xFF7546B5), Color(0xFFE6D5FF)))),
            )
            if (busy) ShimmerSweep()
        }

        if (busy) {
            Text("KEEP THIS PROCESS SCREEN OPEN WHILE THE RUNNER WORKS", color = Muted, fontSize = 8.sp, letterSpacing = 0.8.sp)
        } else {
            errorMessage?.let {
                Text(it, color = Color(0xFFFF9292), fontSize = 10.sp, lineHeight = 15.sp)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                GhostActionButton("EDIT SCRIPT", Modifier.weight(1f), onEditScript)
                GlassActionButton("TRY AGAIN", modifier = Modifier.weight(1.25f), onClick = onRetry)
            }
        }
    }
}

@Composable
private fun PreviewScreen(
    previewFile: File?,
    revision: String,
    onContinue: () -> Unit,
) {
    val sizeLabel = previewFile?.let {
        String.format(java.util.Locale.US, "%.1f KB", it.length() / 1024.0)
    } ?: "—"
    var previewError by remember(revision) { mutableStateOf<String?>(null) }
    var previewReady by remember(revision) { mutableStateOf(false) }
    var retryKey by remember(revision) { mutableStateOf(0) }

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Eyebrow("03 / PREVIEW")
                Text("Inspect your model.", color = Bright, fontSize = 24.sp, lineHeight = 29.sp, fontWeight = FontWeight.SemiBold)
                Text("Orbit, zoom and check the finished geometry.", color = Muted, fontSize = 10.sp)
            }
            Text("3D VIEW", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.sp)
        }

        Box(
            modifier = Modifier
                .fillMaxWidth()
                .weight(1f)
                .clip(RoundedCornerShape(19.dp))
                .background(Brush.linearGradient(listOf(Color(0xFF21172E), Color(0xFF09070F))))
                .border(1.dp, Color.White.copy(alpha = 0.13f), RoundedCornerShape(19.dp)),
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
                    onPreviewReady = { previewReady = true },
                )
                Row(
                    modifier = Modifier.align(Alignment.TopStart)
                        .padding(12.dp)
                        .clip(CircleShape)
                        .background(Color(0xB90B0812))
                        .border(1.dp, Color.White.copy(alpha = 0.13f), CircleShape)
                        .padding(horizontal = 10.dp, vertical = 7.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Box(Modifier.size(6.dp).background(if (previewError != null) Color(0xFFFF9292) else Accent, CircleShape))
                    Text(
                        when { previewError != null -> "PREVIEW ERROR"; previewReady -> "MODEL LOADED"; else -> "LOADING 3D MODEL" },
                        color = Bright,
                        fontSize = 7.sp,
                        fontWeight = FontWeight.Bold,
                        letterSpacing = 0.8.sp,
                    )
                }
                Text(
                    "GLB  ·  $sizeLabel",
                    modifier = Modifier.align(Alignment.BottomStart).padding(13.dp),
                    color = Bright.copy(alpha = 0.78f),
                    fontSize = 8.sp,
                    fontFamily = FontFamily.Monospace,
                )
                if (previewError != null) {
                    Column(
                        modifier = Modifier.align(Alignment.Center)
                            .padding(18.dp)
                            .clip(RoundedCornerShape(15.dp))
                            .background(Color(0xF0181420))
                            .border(1.dp, Color.White.copy(alpha = 0.13f), RoundedCornerShape(15.dp))
                            .padding(16.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(9.dp),
                    ) {
                        Text("3D preview couldn't load", color = Bright, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        Text(previewError ?: "Try loading the model again.", color = Muted, fontSize = 10.sp, lineHeight = 15.sp)
                        GhostActionButton(
                            text = "RETRY PREVIEW",
                            modifier = Modifier.fillMaxWidth(),
                            onClick = { previewError = null; previewReady = false; retryKey++ },
                        )
                    }
                }
            } else {
                Text("Generated model file is missing. Generate the asset again.", color = Muted, fontSize = 12.sp)
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("DRAG TO ORBIT", color = Muted, fontSize = 8.sp, letterSpacing = 0.8.sp)
            Text("PINCH TO ZOOM", color = Muted, fontSize = 8.sp, letterSpacing = 0.8.sp)
            Text("GLB READY", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
        }
        GlassActionButton(
            text = "CONTINUE TO EXPORT",
            detail = "GLB  ·  READY TO SAVE",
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
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Eyebrow("04 / EXPORT")
            Text(
                if (exported) "Asset delivered." else "Ready for delivery.",
                color = Bright,
                fontSize = 25.sp,
                lineHeight = 30.sp,
                fontWeight = FontWeight.SemiBold,
            )
            Text(
                if (exported) "Your GLB has been saved to this device."
                else "Review the file details, then save the finished model.",
                color = Muted,
                fontSize = 11.sp,
                lineHeight = 16.sp,
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth().padding(vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Box(
                Modifier.size(54.dp).clip(RoundedCornerShape(15.dp))
                    .background(Brush.linearGradient(listOf(AccentSoft, Accent, Color(0xFF6840A0))))
                    .border(1.dp, Color.White.copy(alpha = 0.22f), RoundedCornerShape(15.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Text("3D", color = Ink, fontWeight = FontWeight.Black, fontSize = 17.sp)
            }
            Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text("HALLSFORGE MODEL", color = Bright, fontSize = 11.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
                Text("hallsforge-" + (previewFile?.name ?: "asset.glb"), color = Muted, fontSize = 9.sp, fontFamily = FontFamily.Monospace)
                Text(if (exported) "SAVED ON DEVICE" else "READY TO SAVE", color = Accent, fontSize = 8.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.8.sp)
            }
        }

        Box(Modifier.fillMaxWidth().height(1.dp).background(Color.White.copy(alpha = 0.12f)))
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
            ExportDetail("FORMAT", "GLB / glTF 2.0")
            ExportDetail("FILE SIZE", sizeLabel, alignEnd = true)
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(Color.White.copy(alpha = 0.08f)))
        ExportDetail("DESTINATION", "Downloads / HallsForge")

        if (exportMessage != null) {
            Text(
                exportMessage,
                color = if (exported) AccentSoft else Color(0xFFFF9292),
                fontSize = 10.sp,
                lineHeight = 15.sp,
            )
        }

        Spacer(Modifier.weight(1f))
        GlassActionButton(
            text = when {
                exporting -> "SAVING MODEL…"
                exported -> "EXPORTED SUCCESSFULLY"
                else -> "DOWNLOAD GLB"
            },
            detail = if (exported) "DOWNLOADS / HALLSFORGE" else "SAVE MODEL TO THIS DEVICE",
            enabled = !exporting && !exported && previewFile != null,
            onClick = onDownload,
        )
        GhostActionButton(
            text = "CREATE ANOTHER ASSET",
            modifier = Modifier.fillMaxWidth(),
            onClick = onNewAsset,
        )
    }
}

@Composable
private fun ExportDetail(label: String, value: String, alignEnd: Boolean = false) {
    Column(
        horizontalAlignment = if (alignEnd) Alignment.End else Alignment.Start,
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(label, color = Muted, fontSize = 8.sp, letterSpacing = 1.sp)
        Text(value, color = Bright, fontSize = 11.sp, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun Eyebrow(text: String) {
    Text(text, color = Accent, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.6.sp)
}

@Composable
private fun GlassActionButton(
    text: String,
    detail: String? = null,
    modifier: Modifier = Modifier.fillMaxWidth(),
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(17.dp)
    Box(
        modifier = modifier
            .height(if (detail == null) 54.dp else 62.dp)
            .clip(shape)
            .background(
                if (enabled) Brush.linearGradient(listOf(Color(0xFFE6D5FF), Accent, Color(0xFF7546B5)))
                else Brush.linearGradient(listOf(Color(0xFF49365F), Color(0xFF2C2238))),
            )
            .border(1.dp, Color.White.copy(alpha = if (enabled) 0.34f else 0.10f), shape)
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Box(
            Modifier.fillMaxWidth().height(1.dp).align(Alignment.TopCenter)
                .background(Brush.horizontalGradient(listOf(Color.Transparent, Color.White.copy(alpha = 0.72f), Color.Transparent))),
        )
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(text, color = Ink, fontSize = 11.sp, fontWeight = FontWeight.Black, letterSpacing = 1.05.sp)
            detail?.let { Text(it, color = Ink.copy(alpha = 0.66f), fontSize = 7.sp, fontWeight = FontWeight.Bold, letterSpacing = 1.1.sp) }
        }
    }
}

@Composable
private fun GhostActionButton(
    text: String,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(15.dp)
    Box(
        modifier = modifier
            .height(52.dp)
            .clip(shape)
            .background(Color.White.copy(alpha = 0.025f))
            .border(1.dp, Color.White.copy(alpha = 0.12f), shape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, color = Bright.copy(alpha = 0.86f), fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.9.sp)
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
            modifier = Modifier
                .fillMaxWidth()
                .padding(horizontal = 22.dp)
                .clip(RoundedCornerShape(24.dp))
                .background(Brush.linearGradient(listOf(Color(0xF01D1529), Color(0xF00D0A14))))
                .border(1.dp, Color.White.copy(alpha = 0.14f), RoundedCornerShape(24.dp))
                .padding(21.dp),
            verticalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Eyebrow("ACCOUNT / CONNECTION")
            Text("Connect GitHub.", color = Bright, fontSize = 23.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "Use a fine-grained token limited to jaydencyril67/HallsForge with repository Actions permission set to Read and write.",
                color = Muted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
            Text(
                "GitHub → Settings → Developer settings → Personal access tokens → Fine-grained tokens. Your token is encrypted on this device with Android Keystore. Never paste it into a script or share it.",
                color = Color(0xFFD0C6DD),
                fontSize = 10.sp,
                lineHeight = 16.sp,
            )
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                    .background(Color.Black.copy(alpha = 0.24f))
                    .border(1.dp, Color.White.copy(alpha = 0.12f), RoundedCornerShape(13.dp))
                    .padding(horizontal = 13.dp, vertical = 14.dp),
            ) {
                if (token.isEmpty()) Text("Fine-grained GitHub token", color = Muted, fontSize = 12.sp)
                BasicTextField(
                    value = token,
                    onValueChange = { token = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    textStyle = TextStyle(color = Bright, fontSize = 12.sp),
                    visualTransformation = PasswordVisualTransformation(),
                    cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                GhostActionButton("CANCEL", Modifier.weight(1f), onDismiss)
                GlassActionButton("SAVE TOKEN", modifier = Modifier.weight(1.3f), onClick = { onSave(token) })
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
                setBackgroundColor(android.graphics.Color.rgb(9, 7, 15))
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
                        onPreviewError("")
                    }

                    override fun onPageFinished(view: WebView, url: String?) {
                        view.evaluateJavascript("window.hallsForgePreviewStart && window.hallsForgePreviewStart()", null)
                    }

                    override fun onReceivedError(
                        view: WebView,
                        request: WebResourceRequest,
                        error: android.webkit.WebResourceError,
                    ) {
                        if (request.isForMainFrame) {
                            onPreviewError("Preview page failed to open (" + error.errorCode + "). Check the app assets and retry.")
                        }
                    }

                    override fun onReceivedHttpError(
                        view: WebView,
                        request: WebResourceRequest,
                        response: android.webkit.WebResourceResponse,
                    ) {
                        if (request.url.path == "/models/preview.glb") {
                            onPreviewError("The generated GLB could not be read from app storage (HTTP " + response.statusCode + ").")
                        }
                    }
                }

                webChromeClient = object : android.webkit.WebChromeClient() {
                    override fun onConsoleMessage(message: android.webkit.ConsoleMessage): Boolean {
                        val text = message.message()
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
                if (!previewFile.isFile || previewFile.length() < 20L) {
                    onPreviewError("The generated GLB is missing or incomplete in app storage.")
                } else {
                    try {
                        val html = ctx.assets.open("model_viewer.html").bufferedReader(Charsets.UTF_8).use { it.readText() }
                        loadDataWithBaseURL(
                            "$APP_ASSET_ORIGIN/assets/",
                            html,
                            "text/html",
                            "UTF-8",
                            null,
                        )
                    } catch (_: Exception) {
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
