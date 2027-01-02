package com.hallsforge.app

import android.content.ClipData
import android.content.ClipboardManager
import android.content.ContentValues
import android.content.Context
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.os.Environment
import android.provider.MediaStore
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
import android.util.Base64
import android.view.ViewGroup
import androidx.activity.compose.BackHandler
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.AnimatedVisibility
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.runtime.withFrameNanos
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.clipToBounds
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
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.viewinterop.AndroidView
import androidx.webkit.WebViewAssetLoader
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.net.HttpURLConnection
import java.net.URL
import java.util.UUID

private val Ink = Color(0xFF000000)
private val Panel = Color(0xFF17151E)
private val PanelInner = Color(0xFF0D0C13)
private val Accent = Color(0xFFB99AFF)
private val AccentSoft = Color(0xFFE9DEFF)
private val Muted = Color(0xFFA7A2B2)
private val Bright = Color(0xFFF5F1FC)
private val Hairline = Color(0xFF34303F)
private val Success = Color(0xFF63D6A5)
private val Warning = Color(0xFFFFC36B)
private val Failure = Color(0xFFEF7777)
private val StixFontFamily = FontFamily(Font(R.font.stix_two_text))
private const val PREFS = "hallsforge_settings"
private const val APP_ASSET_ORIGIN = "https://appassets.androidplatform.net"
private const val DEFAULT_GATEWAY_URL = "https://hallsforge-gateway.onrender.com"

private enum class ForgeScreen(val label: String, val eyebrow: String, val title: String, val subtitle: String) {
    SCRIPT("CREATE", "01 / CREATE", "Create something precise.", "Paste your HallsForge Python script and send it to the geometry engine."),
    GENERATING("GENERATE", "02 / GENERATE", "Geometry is in motion.", "Your script is running in an isolated HallsForge worker."),
    PREVIEW("PREVIEW", "03 / INSPECT", "Your model is ready.", "Inspect the generated geometry before exporting it."),
    EXPORT("EXPORT", "04 / DELIVER", "Review your asset details.", "Inspect its geometry, UVs and file footprint before saving."),
    FAILURE("ERROR", "GENERATION ERROR", "Your script needs a fix.", "The HallsForge engine returned an error while running your script.")
}

private data class BatchAssetDraft(
    val id: String,
    val name: String,
    val script: String,
)

private data class BatchAssetUiState(
    val draftId: String,
    val jobId: String,
    val name: String,
    val script: String,
    val runId: Long? = null,
    val progress: Int = 0,
    val status: String = "Preparing",
    val stage: String = "Waiting to submit",
    val error: String? = null,
    val isBatch: Boolean = false,
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = android.graphics.Color.BLACK
        window.navigationBarColor = android.graphics.Color.BLACK
        window.decorView.systemUiVisibility = 0
        setContent { HallsForgeApp() }
    }
}

@Composable
private fun HallsForgeApp() {
    val context = LocalContext.current
    var gatewayUrl by remember { mutableStateOf(GatewaySettingsStore.read(context)) }
    var connectionOnline by remember { mutableStateOf(false) }
    var engineVersion by remember { mutableStateOf("Checking…") }
    var showSettings by remember { mutableStateOf(false) }
    var script by remember { mutableStateOf("") }
    var batchMode by remember { mutableStateOf(false) }
    var batchRunActive by remember { mutableStateOf(false) }
    var batchDrafts by remember {
        mutableStateOf(listOf(BatchAssetDraft(UUID.randomUUID().toString(), "Asset 1", "")))
    }
    var batchJobs by remember { mutableStateOf<List<BatchAssetUiState>>(emptyList()) }
    var screen by remember { mutableStateOf(ForgeScreen.SCRIPT) }
    var highestScreen by remember { mutableStateOf(ForgeScreen.SCRIPT.ordinal) }
    var busy by remember { mutableStateOf(false) }
    var stage by remember { mutableStateOf("Ready for a script") }
    var progress by remember { mutableStateOf(0) }
    var errorMessage by remember { mutableStateOf<String?>(null) }
    var scriptError by remember { mutableStateOf<String?>(null) }
    var jobId by remember { mutableStateOf<String?>(null) }
    var assetId by remember { mutableStateOf<String?>(null) }
    var previewFile by remember { mutableStateOf<File?>(null) }
    var assetName by remember { mutableStateOf("HallsForge Asset") }
    var assetCreatedAtMillis by remember { mutableStateOf<Long?>(null) }
    var assetInspection by remember { mutableStateOf<AssetInspection?>(null) }
    var exportMessage by remember { mutableStateOf<String?>(null) }
    var exporting by remember { mutableStateOf(false) }
    var exported by remember { mutableStateOf(false) }
    val scope = rememberCoroutineScope()
    var showSidebar by remember { mutableStateOf(false) }
    var showAssets by remember { mutableStateOf(false) }
    var showTextures by remember { mutableStateOf(false) }
    var textureMode by remember {
        mutableStateOf(
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .getString("texture_mode", "TEXTURELESS")
                ?.takeIf { it == "TEXTURED" || it == "TEXTURELESS" }
                ?: "TEXTURELESS"
        )
    }
    var textureItems by remember { mutableStateOf<List<HallsForgeTexture>>(emptyList()) }
    var textureFolders by remember { mutableStateOf<List<String>>(emptyList()) }
    var textureLoading by remember { mutableStateOf(false) }
    var textureError by remember { mutableStateOf<String?>(null) }
    var textureNotice by remember { mutableStateOf<String?>(null) }
    var savedAssets by remember { mutableStateOf<List<HallsForgeSavedAsset>>(emptyList()) }
    var assetsLoading by remember { mutableStateOf(false) }
    var assetsError by remember { mutableStateOf<String?>(null) }
    var assetsNotice by remember { mutableStateOf<String?>(null) }
    var showLibrary by remember { mutableStateOf(false) }
    var libraryScripts by remember { mutableStateOf<List<LibraryScriptSummary>>(emptyList()) }
    var libraryLoading by remember { mutableStateOf(false) }
    var libraryError by remember { mutableStateOf<String?>(null) }
    var selectedRunJobId by remember { mutableStateOf<String?>(null) }

    val refreshLibrary: () -> Unit = {
        val endpoint = gatewayUrl
        if (endpoint.isBlank()) {
            libraryError = "Set the HallsForge gateway URL in Service Settings first."
            libraryScripts = emptyList()
        } else {
            libraryLoading = true
            libraryError = null
            scope.launch {
                try {
                    val entries = withContext(Dispatchers.IO) {
                        HallsForgeLibraryClient.list(endpoint)
                    }
                    libraryScripts = entries
                } catch (exception: Exception) {
                    libraryError = exception.message ?: "Could not load the asset library."
                } finally {
                    libraryLoading = false
                }
            }
        }
    }

    val refreshAssets: () -> Unit = {
        assetsLoading = true
        assetsError = null
        scope.launch {
            try {
                savedAssets = withContext(Dispatchers.IO) {
                    HallsForgeAssetStore.list(context)
                }
            } catch (exception: Exception) {
                assetsError = exception.message ?: "Could not load saved assets."
            } finally {
                assetsLoading = false
            }
        }
    }

    val changeTextureMode: (String) -> Unit = { selected ->
        val normalized = selected.trim().uppercase()
        if (normalized == "TEXTURED" || normalized == "TEXTURELESS") {
            textureMode = normalized
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .edit().putString("texture_mode", normalized).apply()
        }
    }

    val refreshTextures: () -> Unit = {
        textureLoading = true
        textureError = null
        scope.launch {
            try {
                val snapshot = withContext(Dispatchers.IO) {
                    val cloud = HallsForgeTextureCloudClient.list(gatewayUrl)
                    val pending = HallsForgeTextureStore.list(context).filter { it.cloudStatus != "SYNCED" }
                    (cloud.first + pending.filterNot { local -> cloud.first.any { it.id == local.id } })
                        .sortedByDescending { it.createdAtMillis } to
                        (cloud.second + HallsForgeTextureStore.listFolders(context)).distinct().sorted()
                }
                textureItems = snapshot.first
                textureFolders = snapshot.second
            } catch (exception: Exception) {
                textureError = exception.message ?: "Could not load the shared texture library."
            } finally {
                textureLoading = false
            }
        }
    }


    LaunchedEffect(gatewayUrl) {
        textureLoading = true
        try {
            val snapshot = withContext(Dispatchers.IO) {
                val cloud = HallsForgeTextureCloudClient.list(gatewayUrl)
                val pending = HallsForgeTextureStore.list(context).filter { it.cloudStatus != "SYNCED" }
                (cloud.first + pending.filterNot { local -> cloud.first.any { it.id == local.id } })
                    .sortedByDescending { it.createdAtMillis } to
                    (cloud.second + HallsForgeTextureStore.listFolders(context)).distinct().sorted()
            }
            textureItems = snapshot.first
            textureFolders = snapshot.second
            HallsForgeTextureSync.enqueuePending(context, gatewayUrl)
        } catch (exception: Exception) {
            textureError = exception.message ?: "Could not load the shared texture library."
            textureItems = HallsForgeTextureStore.list(context)
            textureFolders = HallsForgeTextureStore.listFolders(context)
        } finally {
            textureLoading = false
        }
    }

    LaunchedEffect(showTextures, gatewayUrl) {
        while (showTextures) {
            delay(5000)
            runCatching {
                val snapshot = withContext(Dispatchers.IO) {
                    val cloud = HallsForgeTextureCloudClient.list(gatewayUrl)
                    val pending = HallsForgeTextureStore.list(context).filter { it.cloudStatus != "SYNCED" }
                    (cloud.first + pending.filterNot { local -> cloud.first.any { it.id == local.id } })
                        .sortedByDescending { it.createdAtMillis } to
                        (cloud.second + HallsForgeTextureStore.listFolders(context)).distinct().sorted()
                }
                textureItems = snapshot.first
                textureFolders = snapshot.second
            }
        }
    }

    LaunchedEffect(Unit) {
        assetsLoading = true
        try {
            val initialAssets = withContext(Dispatchers.IO) {
                val migrated = HallsForgeAssetStore.migrateLegacyPreview(context)
                HallsForgeAssetStore.list(context) to migrated
            }
            savedAssets = initialAssets.first
            if (initialAssets.second != null) {
                assetsNotice = "Recovered your previous preview into My Assets."
            }
        } catch (exception: Exception) {
            savedAssets = withContext(Dispatchers.IO) {
                HallsForgeAssetStore.list(context)
            }
            assetsError = exception.message ?: "Could not load saved assets."
        } finally {
            assetsLoading = false
        }
    }

    LaunchedEffect(gatewayUrl) {
        connectionOnline = false
        if (gatewayUrl.isNotBlank()) {
            while (true) {
                val endpoint = gatewayUrl
                val engine = withContext(Dispatchers.IO) {
                    runCatching { HallsForgeGatewayClient.checkConnection(endpoint) }.getOrNull()
                }
                connectionOnline = engine != null
                engineVersion = engine ?: "Unavailable"
                delay(30_000)
            }
        }
    }

    fun updateBatchJob(jobId: String, transform: (BatchAssetUiState) -> BatchAssetUiState) {
        batchJobs = batchJobs.map { current ->
            if (current.jobId == jobId) transform(current) else current
        }
    }

    val startGeneration: () -> Unit = {
        if (gatewayUrl.isBlank()) {
            showSettings = true
        } else if (batchJobs.count { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" } >= 10) {
            errorMessage = "All 10 generation slots are occupied. Wait for one to finish before starting another."
            screen = ForgeScreen.SCRIPT
        } else if (script.isBlank()) {
            errorMessage = "Paste a HallsForge script before generating."
            screen = ForgeScreen.SCRIPT
        } else if (script.toByteArray(Charsets.UTF_8).size > HallsForgeGatewayClient.MAX_SCRIPT_BYTES) {
            errorMessage = "This script exceeds the 1 MB generation input limit."
            screen = ForgeScreen.SCRIPT
        } else if (textureMode == "TEXTURED" && textureItems.none { it.enabledForUse && it.cloudStatus == "SYNCED" }) {
            errorMessage = "Wait for at least one enabled texture to finish syncing to ImageKit before generating with textures."
            screen = ForgeScreen.SCRIPT
        } else {
            val submittedScript = script
            val submittedTextureMode = textureMode
            batchRunActive = false
            val endpoint = gatewayUrl
            busy = true
            screen = ForgeScreen.GENERATING
            highestScreen = maxOf(highestScreen, ForgeScreen.GENERATING.ordinal)
            progress = 2
            stage = "Connecting to HallsForge gateway"
            errorMessage = null
            scriptError = null
            exportMessage = null
            exported = false
            previewFile = null
            assetId = null
            assetName = "HallsForge Asset"
            assetCreatedAtMillis = null
            assetInspection = null
            jobId = null
            scope.launch {
                try {
                    val id = UUID.randomUUID().toString().replace("-", "")
                    jobId = id
                    batchJobs = batchJobs + BatchAssetUiState(
                        draftId = id, jobId = id, name = "Asset generation", script = submittedScript,
                        status = "Submitting", stage = "Sending generation request",
                    )
                    selectedRunJobId = id
                    val runId = withContext(Dispatchers.IO) {
                        val textureIds = if (submittedTextureMode == "TEXTURED") {
                            HallsForgeTextureCloudClient.list(endpoint).first
                                .filter { it.enabledForUse }
                                .map { it.id }
                        } else emptyList()
                        HallsForgeGatewayClient.dispatchGeneration(
                            endpoint, id, submittedScript, submittedTextureMode, textureIds
                        )
                    }
                    stage = "Waiting for a HallsForge runner"
                    progress = 5
                    updateBatchJob(id) { it.copy(runId = runId, status = "Queued", progress = 5, stage = stage) }

                    var finished = false
                    var attempts = 0
                    while (!finished && attempts < 360) {
                        delay(4000)
                        val update = withContext(Dispatchers.IO) {
                            HallsForgeGatewayClient.getGenerationProgress(endpoint, runId, id)
                        }
                        progress = update.progress.coerceIn(2, 96)
                        stage = update.stage
                        updateBatchJob(id) { it.copy(
                            progress = update.progress.coerceIn(2, 96),
                            status = if (update.status == "queued") "Queued" else "Running",
                            stage = update.stage,
                        ) }

                        if (update.status == "completed") {
                            if (update.conclusion != "success") {
                                val diagnosticResult = try {
                                    withContext(Dispatchers.IO) {
                                        HallsForgeGatewayClient.getScriptError(endpoint, runId, id)
                                    }
                                } catch (diagnosticException: Exception) {
                                    "The generation failed, but the worker diagnostic request also failed: " +
                                        (diagnosticException.message ?: "Unknown diagnostics error.") +
                                        " (run " + runId + ")"
                                }
                                scriptError = diagnosticResult
                                    ?: "Generation failed, but the worker did not provide a script error. " +
                                        "Check the workflow run " + runId + " for the failing step."
                                errorMessage = null
                                updateBatchJob(id) { it.copy(
                                    progress = 100, status = "Failed", stage = "Generation failed", error = scriptError,
                                ) }
                                stage = "Generation error"
                                screen = ForgeScreen.FAILURE
                                finished = true
                            } else {
                                stage = "Downloading generated GLB"
                                progress = 97
                                val file = File(context.cacheDir, "preview.glb")
                                val storedResult = withContext(Dispatchers.IO) {
                                    HallsForgeGatewayClient.downloadGeneratedAsset(endpoint, runId, id, file)
                                    val inspection = runCatching { GlbInspector.inspect(file) }.getOrElse { inspectionError ->
                                        AssetInspection.unavailable(
                                            inspectionError.message ?: "The GLB metadata could not be read."
                                        )
                                    }
                                    val saved = HallsForgeAssetStore.save(
                                        context = context,
                                        source = file,
                                        name = "HallsForge Asset",
                                        sourceScript = submittedScript,
                                        jobId = id,
                                    )
                                    Triple(saved, inspection, HallsForgeAssetStore.list(context))
                                }
                                val savedAsset = storedResult.first
                                updateBatchJob(id) { it.copy(
                                    progress = 100, status = "Saved", stage = "Saved to My Assets", error = null,
                                ) }
                                previewFile = savedAsset.file
                                assetId = savedAsset.id
                                savedAssets = storedResult.third
                                assetsError = null
                                assetsNotice = "Saved to My Assets."
                                assetName = savedAsset.name
                                assetCreatedAtMillis = savedAsset.createdAtMillis
                                assetInspection = storedResult.second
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
                        throw IllegalStateException("Generation timed out. Check the gateway service and try again.")
                    }
                } catch (exception: Exception) {
                    errorMessage = exception.message ?: "Something went wrong."
                    stage = "Generation failed"
                    progress = progress.coerceAtMost(96)
                    jobId?.let { failedId ->
                        updateBatchJob(failedId) { it.copy(
                            status = "Failed", stage = "Generation failed",
                            progress = progress.coerceAtMost(96), error = errorMessage,
                        ) }
                    }
                } finally {
                    busy = false
                }
            }
        }
    }

    val startBatchGeneration: () -> Unit = {
        when {
            gatewayUrl.isBlank() -> showSettings = true
            textureMode == "TEXTURED" && textureItems.isEmpty() -> {
                errorMessage = "Upload at least one texture in the Texture Library before generating with textures."
            }
            batchDrafts.isEmpty() || batchDrafts.size > 10 -> {
                errorMessage = "A batch must contain between 1 and 10 assets."
            }
            batchJobs.count { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" } >= 10 -> {
                errorMessage = "All 10 generation slots are occupied. Wait for one to finish before submitting another asset."
            }
            batchDrafts.any { it.script.isBlank() } -> {
                errorMessage = "Add a Python script to every asset, or remove the empty slot."
            }
            batchDrafts.any {
                it.script.toByteArray(Charsets.UTF_8).size > HallsForgeGatewayClient.MAX_SCRIPT_BYTES
            } -> {
                errorMessage = "Each asset script must stay within the 1 MB limit."
            }
            else -> {
                val endpoint = gatewayUrl
                val generationTextureMode = textureMode
                val availableSlots = (10 - batchJobs.count {
                    it.status == "Submitting" || it.status == "Queued" || it.status == "Running"
                }).coerceAtLeast(0)
                val submitted = batchDrafts.mapIndexed { index, draft ->
                    val accepted = index < availableSlots
                    BatchAssetUiState(
                        draftId = draft.id,
                        jobId = UUID.randomUUID().toString().replace("-", ""),
                        name = draft.name.trim().take(80).ifBlank { "Asset " + (index + 1) },
                        script = draft.script,
                        status = if (accepted) "Submitting" else "Failed",
                        stage = if (accepted) "Sending an independent generation job" else "Not submitted — capacity reached",
                        error = if (accepted) null else
                            "HallsForge allows 10 active generations. This asset was not submitted; wait for a running generation to finish, then submit it again.",
                        isBatch = true,
                    )
                }
                batchRunActive = true
                selectedRunJobId = null
                batchJobs = batchJobs + submitted
                busy = submitted.any { it.status == "Submitting" }
                screen = ForgeScreen.GENERATING
                highestScreen = maxOf(highestScreen, ForgeScreen.GENERATING.ordinal)
                errorMessage = null
                scriptError = null
                exportMessage = null
                exported = false

                scope.launch {
                    try {
                        val textureIds = if (generationTextureMode == "TEXTURED") {
                            withContext(Dispatchers.IO) {
                                HallsForgeTextureCloudClient.list(endpoint).first
                                    .filter { it.enabledForUse }
                                    .map { it.id }
                            }
                        } else emptyList()

                        // Each request gets its own id and workflow. The gateway serializes
                        // quota checks while GitHub runs the accepted jobs independently.
                        val dispatchResults = coroutineScope {
                            submitted.filter { it.status == "Submitting" }.map { pending ->
                                async(Dispatchers.IO) {
                                    try {
                                        val id = HallsForgeGatewayClient.dispatchGeneration(
                                            endpoint,
                                            pending.jobId,
                                            pending.script,
                                            generationTextureMode,
                                            textureIds,
                                        )
                                        pending.copy(
                                            runId = id,
                                            status = "Queued",
                                            stage = "Waiting for a HallsForge runner",
                                        )
                                    } catch (exception: Exception) {
                                        pending.copy(
                                            status = "Failed",
                                            stage = "Submission failed",
                                            error = exception.message ?: "The gateway rejected this asset.",
                                        )
                                    }
                                }
                            }.awaitAll()
                        }
                        dispatchResults.forEach { result ->
                            updateBatchJob(result.jobId) { result }
                        }

                        coroutineScope {
                            dispatchResults.filter { it.runId != null }.map { pending ->
                                async {
                                    var finished = false
                                    var attempts = 0
                                    try {
                                        val runId = pending.runId
                                            ?: throw IllegalStateException("The generation run ID is missing.")
                                        while (!finished && attempts < 360) {
                                            delay(4000)
                                            val update = withContext(Dispatchers.IO) {
                                                HallsForgeGatewayClient.getGenerationProgress(
                                                    endpoint,
                                                    runId,
                                                    pending.jobId,
                                                )
                                            }
                                            updateBatchJob(pending.jobId) { current ->
                                                current.copy(
                                                    progress = update.progress.coerceIn(2, 96),
                                                    status = if (update.status == "queued") "Queued" else "Running",
                                                    stage = update.stage,
                                                )
                                            }

                                            if (update.status == "completed") {
                                                updateBatchJob(pending.jobId) { current ->
                                                    current.copy(
                                                        progress = 97,
                                                        status = if (update.conclusion == "success") "Saving" else "Failed",
                                                        stage = if (update.conclusion == "success") "Generation complete — saving asset" else "Generation failed",
                                                    )
                                                }
                                                if (update.conclusion != "success") {
                                                    val diagnostic = try {
                                                        withContext(Dispatchers.IO) {
                                                            HallsForgeGatewayClient.getScriptError(
                                                                endpoint,
                                                                runId,
                                                                pending.jobId,
                                                            )
                                                        }
                                                    } catch (diagnosticException: Exception) {
                                                        "The worker diagnostics could not be loaded: " +
                                                            (diagnosticException.message ?: "unknown error")
                                                    }
                                                    updateBatchJob(pending.jobId) { current ->
                                                        current.copy(
                                                            progress = 100,
                                                            status = "Failed",
                                                            stage = "Generation failed",
                                                            error = diagnostic
                                                                ?: "Generation failed in workflow run " + runId + ".",
                                                        )
                                                    }
                                                } else {
                                                    val temporary = File(
                                                        context.cacheDir,
                                                        "hallsforge-batch-" + pending.jobId + ".glb",
                                                    )
                                                    try {
                                                        withContext(Dispatchers.IO) {
                                                            HallsForgeGatewayClient.downloadGeneratedAsset(
                                                                endpoint,
                                                                runId,
                                                                pending.jobId,
                                                                temporary,
                                                            )
                                                            HallsForgeAssetStore.save(
                                                                context = context,
                                                                source = temporary,
                                                                name = pending.name,
                                                                sourceScript = pending.script,
                                                                jobId = pending.jobId,
                                                            )
                                                        }
                                                        updateBatchJob(pending.jobId) { current ->
                                                            current.copy(
                                                                progress = 100,
                                                                status = "Saved",
                                                                stage = "Saved to My Assets",
                                                                error = null,
                                                            )
                                                        }
                                                    } finally {
                                                        temporary.delete()
                                                        File(temporary.parentFile, temporary.name + ".part").delete()
                                                    }
                                                }
                                                finished = true
                                            }
                                            attempts++
                                        }
                                        if (!finished) {
                                            throw IllegalStateException(
                                                "Generation timed out. Check the gateway service and try again.",
                                            )
                                        }
                                    } catch (exception: Exception) {
                                        updateBatchJob(pending.jobId) { current ->
                                            current.copy(
                                                status = "Failed",
                                                stage = "Generation failed",
                                                error = exception.message ?: "This asset could not be completed.",
                                            )
                                        }
                                    }
                                }
                            }.awaitAll()
                        }

                        savedAssets = withContext(Dispatchers.IO) {
                            HallsForgeAssetStore.list(context)
                        }
                        assetsError = null
                        val savedCount = batchJobs.count { it.status == "Saved" }
                        assetsNotice = "Batch complete: " + savedCount + " of " +
                            batchJobs.size + " assets saved to My Assets."
                    } catch (exception: Exception) {
                        errorMessage = exception.message ?: "The batch could not be completed."
                        batchJobs = batchJobs.map { current ->
                            if (current.status == "Saved" || current.status == "Failed") current
                            else current.copy(
                                status = "Failed",
                                stage = "Batch interrupted",
                                error = errorMessage,
                            )
                        }
                    } finally {
                        busy = batchJobs.any { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" }
                    }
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
                    val fileName = assetGlbFileName(assetName)
                    withContext(Dispatchers.IO) {
                        assetId?.let { HallsForgeAssetStore.rename(context, it, assetName) }
                        saveToDownloads(context, file, fileName)
                    }
                    savedAssets = withContext(Dispatchers.IO) {
                        HallsForgeAssetStore.list(context)
                    }
                    exportMessage = "Saved " + fileName + " to Downloads / HallsForge"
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
        if (index !in 0..ForgeScreen.SCRIPT.ordinal) return
        screen = ForgeScreen.entries[index]
    }

    BackHandler(enabled = showSidebar || showAssets || showTextures || showLibrary) {
        when {
            showSidebar -> showSidebar = false
            showAssets -> showAssets = false
            showTextures -> showTextures = false
            showLibrary -> showLibrary = false
        }
    }

    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Accent,
            onPrimary = Ink,
            background = Ink,
            surface = Panel,
            onSurface = Bright,
            secondary = Muted,
            error = Failure,
        ),
        typography = Typography().copy(
            bodyLarge = TextStyle(fontFamily = StixFontFamily),
            bodyMedium = TextStyle(fontFamily = StixFontFamily),
            bodySmall = TextStyle(fontFamily = StixFontFamily),
            titleLarge = TextStyle(fontFamily = StixFontFamily),
            titleMedium = TextStyle(fontFamily = StixFontFamily),
            titleSmall = TextStyle(fontFamily = StixFontFamily),
            labelLarge = TextStyle(fontFamily = StixFontFamily),
            labelMedium = TextStyle(fontFamily = StixFontFamily),
            labelSmall = TextStyle(fontFamily = StixFontFamily),
        ),
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = Ink) {
            Box(Modifier.fillMaxSize()) {
                AmbientBackdrop()
                Column(
                    modifier = Modifier.fillMaxSize().imePadding().navigationBarsPadding()
                        .padding(start = 14.dp, end = 14.dp, top = 11.dp, bottom = 9.dp),
                ) {
                        AppHeader(
                            connected = connectionOnline,
                            configured = gatewayUrl.isNotBlank(),
                            pageLabel = when {
                                showAssets -> "My assets"
                                showTextures -> "Texture library"
                                showLibrary -> "Script library"
                                screen == ForgeScreen.SCRIPT -> "Create"
                                screen == ForgeScreen.GENERATING -> "Generation"
                                screen == ForgeScreen.PREVIEW -> "Preview"
                                screen == ForgeScreen.EXPORT -> "Export"
                                else -> "Generation error"
                            },
                            onMenu = { showSidebar = true },
                            onSettings = { showSettings = true },
                        )
                        Spacer(Modifier.height(9.dp))
                        if (showAssets) {
                            HallsForgeAssetsScreen(
                                assets = savedAssets,
                                loading = assetsLoading,
                                error = assetsError,
                                notice = assetsNotice,
                                onRefresh = refreshAssets,
                                onBack = { showAssets = false },
                                onCreate = {
                                    showAssets = false
                                    screen = ForgeScreen.SCRIPT
                                    highestScreen = ForgeScreen.SCRIPT.ordinal
                                },
                                onOpen = { selected ->
                                    scope.launch {
                                        assetsLoading = true
                                        try {
                                            val inspection = withContext(Dispatchers.IO) {
                                                runCatching { GlbInspector.inspect(selected.file) }.getOrElse { issue ->
                                                    AssetInspection.unavailable(
                                                        issue.message ?: "The GLB metadata could not be read."
                                                    )
                                                }
                                            }
                                            previewFile = selected.file
                                            assetId = selected.id
                                            assetName = selected.name
                                            assetCreatedAtMillis = selected.createdAtMillis
                                            assetInspection = inspection
                                            jobId = selected.id
                                            exported = false
                                            exportMessage = null
                                            highestScreen = maxOf(highestScreen, ForgeScreen.EXPORT.ordinal)
                                            screen = ForgeScreen.PREVIEW
                                            showAssets = false
                                        } catch (exception: Exception) {
                                            assetsError = exception.message ?: "Could not open this saved asset."
                                        } finally {
                                            assetsLoading = false
                                        }
                                    }
                                },
                                onDownload = { selected ->
                                    assetsNotice = null
                                    assetsError = null
                                    scope.launch {
                                        try {
                                            val fileName = assetGlbFileName(selected.name)
                                            withContext(Dispatchers.IO) {
                                                saveToDownloads(context, selected.file, fileName)
                                            }
                                            assetsNotice = "Saved " + fileName + " to Downloads / HallsForge."
                                        } catch (exception: Exception) {
                                            assetsError = exception.message ?: "Asset download failed."
                                        }
                                    }
                                },
                                onUseScript = { selected ->
                                    if (selected.sourceScript.isNotBlank()) {
                                        script = selected.sourceScript
                                        errorMessage = null
                                        scriptError = null
                                        showAssets = false
                                        screen = ForgeScreen.SCRIPT
                                        highestScreen = ForgeScreen.SCRIPT.ordinal
                                    }
                                },
                                onRename = { selected, updatedName ->
                                    assetsError = null
                                    assetsNotice = null
                                    scope.launch {
                                        try {
                                            val entries = withContext(Dispatchers.IO) {
                                                HallsForgeAssetStore.rename(context, selected.id, updatedName)
                                                HallsForgeAssetStore.list(context)
                                            }
                                            savedAssets = entries
                                            if (assetId == selected.id) assetName = updatedName
                                            assetsNotice = "Renamed to " + updatedName + "."
                                        } catch (exception: Exception) {
                                            assetsError = exception.message ?: "Could not rename this asset."
                                        }
                                    }
                                },
                                onDelete = { selected ->
                                    assetsError = null
                                    assetsNotice = null
                                    scope.launch {
                                        try {
                                            withContext(Dispatchers.IO) {
                                                HallsForgeAssetStore.delete(context, selected.id)
                                            }
                                            savedAssets = withContext(Dispatchers.IO) {
                                                HallsForgeAssetStore.list(context)
                                            }
                                            if (assetId == selected.id) {
                                                assetId = null
                                                previewFile = null
                                                assetInspection = null
                                                assetCreatedAtMillis = null
                                                assetName = "HallsForge Asset"
                                                screen = ForgeScreen.SCRIPT
                                                highestScreen = ForgeScreen.SCRIPT.ordinal
                                            }
                                            assetsNotice = "Asset removed from this device."
                                        } catch (exception: Exception) {
                                            assetsError = exception.message ?: "Could not delete this asset."
                                        }
                                    }
                                },
                            )
                        } else if (showTextures) {
                            HallsForgeTexturesScreen(
                                textures = textureItems,
                                folders = textureFolders,
                                loading = textureLoading,
                                error = textureError,
                                notice = textureNotice,
                                onImport = { folder, selectedUris ->
                                    if (selectedUris.isNotEmpty()) {
                                        textureLoading = true
                                        textureError = null
                                        textureNotice = null
                                        scope.launch {
                                            try {
                                                val outcomes = withContext(Dispatchers.IO) {
                                                    selectedUris.map { uri ->
                                                        runCatching { HallsForgeTextureStore.importTexture(context, uri, folder) }
                                                    }
                                                }
                                                val snapshot = withContext(Dispatchers.IO) {
                                                    val cloud = HallsForgeTextureCloudClient.list(gatewayUrl)
                                                    val pending = HallsForgeTextureStore.list(context).filter { it.cloudStatus != "SYNCED" }
                                                    (cloud.first + pending.filterNot { local -> cloud.first.any { it.id == local.id } })
                                                        .sortedByDescending { it.createdAtMillis } to
                                                        (cloud.second + HallsForgeTextureStore.listFolders(context)).distinct().sorted()
                                                }
                                                textureItems = snapshot.first
                                                textureFolders = snapshot.second
                                                val imported = outcomes.mapNotNull { it.getOrNull() }
                                                imported.filter { it.texture.cloudStatus != "SYNCED" }.forEach {
                                                    HallsForgeTextureSync.enqueue(context, it.texture.id, gatewayUrl)
                                                }
                                                val failures = outcomes.mapNotNull { it.exceptionOrNull() }
                                                val addedCount = imported.count { !it.duplicate }
                                                val duplicateCount = imported.count { it.duplicate }
                                                textureNotice = buildString {
                                                    append("Imported ")
                                                    append(addedCount)
                                                    append(if (addedCount == 1) " new texture" else " new textures")
                                                    if (duplicateCount > 0) {
                                                        append(" · ")
                                                        append(duplicateCount)
                                                        append(" duplicate")
                                                        if (duplicateCount != 1) append("s")
                                                        append(" skipped")
                                                    }
                                                    append(".")
                                                }
                                                if (failures.isNotEmpty()) {
                                                    textureError = failures.take(3).joinToString(" · ") {
                                                        it.message ?: "One selected image could not be imported."
                                                    }
                                                }
                                            } catch (exception: Exception) {
                                                textureError = exception.message ?: "Texture import failed."
                                            } finally {
                                                textureLoading = false
                                            }
                                        }
                                    }
                                },
                                onCreateFolder = { folderName ->
                                    scope.launch {
                                        try {
                                            val created = withContext(Dispatchers.IO) {
                                                HallsForgeTextureStore.createFolder(context, folderName)
                                            }
                                            textureFolders = withContext(Dispatchers.IO) {
                                                (HallsForgeTextureCloudClient.list(gatewayUrl).second + HallsForgeTextureStore.listFolders(context)).distinct().sorted()
                                            }
                                            textureNotice = "Created folder " + created + "."
                                            textureError = null
                                        } catch (exception: Exception) {
                                            textureError = exception.message ?: "Could not create the folder."
                                        }
                                    }
                                },
                                onRefresh = refreshTextures,
                                onBack = { showTextures = false },
                                onRetryUpload = { selected ->
                                    HallsForgeTextureSync.enqueue(context, selected.id, gatewayUrl)
                                    refreshTextures()
                                },
                                onDelete = { selected ->
                                    scope.launch {
                                        try {
                                            val uploadWasInFlight = selected.cloudStatus == "UPLOADING" &&
                                                selected.imageKitFileId.isNullOrBlank()
                                            val removedFromImageKit = withContext(Dispatchers.IO) {
                                                HallsForgeTextureSync.deleteTexture(context, selected, gatewayUrl)
                                            }
                                            refreshTextures()
                                            textureNotice = when {
                                                removedFromImageKit ->
                                                    selected.name + " was deleted from this device and ImageKit."
                                                uploadWasInFlight ->
                                                    selected.name + " is marked for deletion. Its active upload will be removed from ImageKit when it finishes."
                                                else ->
                                                    selected.name + " was removed from this device. No completed ImageKit upload was attached."
                                            }
                                        } catch (exception: Exception) {
                                            textureError = exception.message ?: "Could not remove this texture."
                                        }
                                    }
                                },
                            )
                        } else if (showLibrary) {
                            HallsForgeLibraryScreen(
                                scripts = libraryScripts,
                                loading = libraryLoading,
                                error = libraryError,
                                onRefresh = refreshLibrary,
                                onBack = { showLibrary = false },
                                onSelect = { selected ->
                                    val endpoint = gatewayUrl
                                    libraryLoading = true
                                    libraryError = null
                                    scope.launch {
                                        try {
                                            val source = withContext(Dispatchers.IO) {
                                                HallsForgeLibraryClient.fetchScript(endpoint, selected.slug)
                                            }
                                            script = source
                                            errorMessage = null
                                            showLibrary = false
                                        } catch (exception: Exception) {
                                            libraryError = exception.message ?: "Could not load the selected script."
                                        } finally {
                                            libraryLoading = false
                                        }
                                    }
                                },
                            )
                        } else {
                            AnimatedContent(
                                targetState = screen,
                                modifier = Modifier.weight(1f).fillMaxWidth(),
                                transitionSpec = {
                                    (fadeIn(tween(170)) + slideInHorizontally(tween(190)) { it / 22 })
                                        .togetherWith(fadeOut(tween(120)))
                                },
                                label = "forge-workspace",
                            ) { active ->
                                when (active) {
                                    ForgeScreen.SCRIPT -> if (batchMode) {
                                        BatchScriptScreen(
                                            drafts = batchDrafts,
                                            engineVersion = engineVersion,
                                            textureMode = textureMode,
                                            textureCount = textureItems.size,
                                            onTextureModeChange = changeTextureMode,
                                            errorMessage = errorMessage,
                                            activeBatchCount = batchJobs.count { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" },
                                            onViewRuns = {
                                                batchRunActive = true
                                                screen = ForgeScreen.GENERATING
                                            },
                                            onDraftChange = { updated ->
                                                batchDrafts = batchDrafts.map {
                                                    if (it.id == updated.id) updated else it
                                                }
                                                errorMessage = null
                                            },
                                            onAddAsset = {
                                                if (batchDrafts.size < 10) {
                                                    batchDrafts = batchDrafts + BatchAssetDraft(
                                                        UUID.randomUUID().toString(),
                                                        "Asset " + (batchDrafts.size + 1),
                                                        "",
                                                    )
                                                }
                                            },
                                            onRemoveAsset = { id ->
                                                if (batchDrafts.size > 1) {
                                                    batchDrafts = batchDrafts.filterNot { it.id == id }
                                                }
                                            },
                                            onSwitchSingle = {
                                                script = batchDrafts.firstOrNull()?.script.orEmpty()
                                                batchMode = false
                                                errorMessage = null
                                            },
                                            onGenerate = startBatchGeneration,
                                        )
                                    } else {
                                        ScriptScreen(
                                            script = script,
                                            engineVersion = engineVersion,
                                            textureMode = textureMode,
                                            textureCount = textureItems.size,
                                            onTextureModeChange = changeTextureMode,
                                            errorMessage = errorMessage,
                                            onScriptChange = { script = it; errorMessage = null },
                                            onClear = { script = ""; errorMessage = null },
                                            onGenerate = startGeneration,
                                            activeBatchCount = batchJobs.count { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" },
                                            onViewRuns = {
                                                batchRunActive = true
                                                batchMode = true
                                                screen = ForgeScreen.GENERATING
                                            },
                                            onBatchMode = {
                                                batchDrafts = listOf(
                                                    BatchAssetDraft(
                                                        UUID.randomUUID().toString(),
                                                        "Asset 1",
                                                        script,
                                                    ),
                                                )
                                                batchMode = true
                                                errorMessage = null
                                            },
                                        )
                                    }
                                    ForgeScreen.GENERATING -> if (batchRunActive) {
                                        BatchGenerationScreen(
                                            jobs = selectedRunJobId?.let { selected -> batchJobs.filter { it.jobId == selected } }
                                                ?.takeIf { it.isNotEmpty() } ?: batchJobs,
                                            busy = batchJobs.any { it.status == "Submitting" || it.status == "Queued" || it.status == "Running" || it.status == "Saving" },
                                            onMyAssets = {
                                                showAssets = true
                                                showLibrary = false
                                                refreshAssets()
                                            },
                                            onNewBatch = {
                                                val selectedRun = batchJobs.firstOrNull { it.jobId == selectedRunJobId }
                                                batchRunActive = false
                                                selectedRunJobId = null
                                                batchMode = selectedRun?.isBatch ?: true
                                                if (batchMode) {
                                                    batchDrafts = listOf(BatchAssetDraft(UUID.randomUUID().toString(), "Asset 1", ""))
                                                } else {
                                                    script = selectedRun?.script.orEmpty()
                                                }
                                                screen = ForgeScreen.SCRIPT
                                                errorMessage = null
                                            },
                                        )
                                    } else {
                                        GenerateScreen(
                                            progress = progress,
                                            stage = stage,
                                            busy = busy,
                                            errorMessage = errorMessage,
                                            jobId = jobId,
                                            onEditScript = { screen = ForgeScreen.SCRIPT; errorMessage = null },
                                            onRetry = startGeneration,
                                        )
                                    }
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
                                        captureThumbnail = assetId?.let { selectedId ->
                                            savedAssets.firstOrNull { it.id == selectedId }?.thumbnailFile?.isFile != true
                                        } ?: false,
                                        onThumbnailCaptured = { thumbnail ->
                                            val selectedId = assetId
                                            if (selectedId != null) {
                                                scope.launch {
                                                    try {
                                                        val refreshed = withContext(Dispatchers.IO) {
                                                            HallsForgeAssetStore.saveThumbnail(context, selectedId, thumbnail)
                                                            HallsForgeAssetStore.list(context)
                                                        }
                                                        savedAssets = refreshed
                                                    } catch (exception: Exception) {
                                                        android.util.Log.w(
                                                            "HallsForge",
                                                            "Model thumbnail could not be saved",
                                                            exception,
                                                        )
                                                    } finally {
                                                        thumbnail.recycle()
                                                    }
                                                }
                                            } else {
                                                thumbnail.recycle()
                                            }
                                        },
                                        onContinue = {
                                            highestScreen = ForgeScreen.EXPORT.ordinal
                                            screen = ForgeScreen.EXPORT
                                        },
                                    )
                                    ForgeScreen.EXPORT -> ExportScreen(
                                        previewFile = previewFile,
                                        assetName = assetName,
                                        onAssetNameChange = { updatedName ->
                                            assetName = updatedName
                                            exported = false
                                            exportMessage = null
                                        },
                                        assetCreatedAtMillis = assetCreatedAtMillis,
                                        inspection = assetInspection,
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
                                            assetId = null
                                            previewFile = null
                                            assetName = "HallsForge Asset"
                                            assetCreatedAtMillis = null
                                            assetInspection = null
                                            exportMessage = null
                                            exported = false
                                        },
                                    )
                                }
                            }
                        }
                }
                AnimatedVisibility(
                    visible = showSidebar,
                    modifier = Modifier.fillMaxSize(),
                    enter = fadeIn(tween(140)),
                    exit = fadeOut(tween(110)),
                ) {
                    Box(
                        Modifier.fillMaxSize()
                            .background(Color.Black.copy(alpha = 0.64f))
                            .clickable { showSidebar = false },
                    )
                }
                AnimatedVisibility(
                    visible = showSidebar,
                    modifier = Modifier.align(Alignment.CenterStart),
                    enter = fadeIn(tween(120)) + slideInHorizontally(tween(220)) { -it },
                    exit = fadeOut(tween(90)) + slideOutHorizontally(tween(180)) { -it },
                ) {
                    ForgeSidebar(
                        active = screen,
                        librarySelected = showLibrary,
                        assetsSelected = showAssets,
                        texturesSelected = showTextures,
                        unlockedThrough = highestScreen,
                        busy = busy,
                        generationRuns = batchJobs.filter { it.status != "Saved" },
                        selectedRunJobId = selectedRunJobId,
                        onGenerationRun = { run ->
                            selectedRunJobId = run.jobId
                            batchRunActive = true
                            batchMode = run.isBatch
                            screen = ForgeScreen.GENERATING
                            highestScreen = maxOf(highestScreen, ForgeScreen.GENERATING.ordinal)
                            showAssets = false
                            showTextures = false
                            showLibrary = false
                            showSidebar = false
                        },
                        onNavigate = { index ->
                            showAssets = false
                            showTextures = false
                            showLibrary = false
                            navigateTo(index)
                            showSidebar = false
                        },
                        onAssets = {
                            showSidebar = false
                            showTextures = false
                            showLibrary = false
                            showAssets = true
                            assetsNotice = null
                            refreshAssets()
                        },
                        onLibrary = {
                            showSidebar = false
                            showAssets = false
                            showTextures = false
                            showLibrary = true
                            refreshLibrary()
                        },
                        onTextures = {
                            showSidebar = false
                            showAssets = false
                            showLibrary = false
                            showTextures = true
                            textureNotice = null
                            refreshTextures()
                        },
                        onSettings = {
                            showSidebar = false
                            showSettings = true
                        },
                        onDismiss = { showSidebar = false },
                        modifier = Modifier.fillMaxHeight().navigationBarsPadding(),
                    )
                }
            }
        }
    }

    if (showSettings) {
        GatewaySettingsDialog(
            initialUrl = gatewayUrl,
            onDismiss = { showSettings = false },
            onSave = { url ->
                gatewayUrl = url.trim().trimEnd('/')
                GatewaySettingsStore.write(context, gatewayUrl)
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
            Brush.verticalGradient(colors = listOf(Color(0xFF08090C), Ink, Ink))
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
private fun ForgeSidebar(
    active: ForgeScreen,
    librarySelected: Boolean,
    assetsSelected: Boolean,
    texturesSelected: Boolean,
    unlockedThrough: Int,
    busy: Boolean,
    generationRuns: List<BatchAssetUiState>,
    selectedRunJobId: String?,
    onGenerationRun: (BatchAssetUiState) -> Unit,
    onNavigate: (Int) -> Unit,
    onAssets: () -> Unit,
    onLibrary: () -> Unit,
    onTextures: () -> Unit,
    onSettings: () -> Unit,
    onDismiss: () -> Unit,
    modifier: Modifier = Modifier,
) {
    val runSelected = active == ForgeScreen.GENERATING || active == ForgeScreen.FAILURE
    Column(
        modifier = modifier.fillMaxHeight().width(278.dp)
            // Consume taps on empty drawer space so they never reach the dismiss scrim.
            .clickable { }
            .background(
                Brush.verticalGradient(
                    listOf(Color(0xFF15171C), Color(0xFF0B0C10), Ink),
                ),
            )
            .border(BorderStroke(1.dp, Hairline))
            .padding(horizontal = 15.dp, vertical = 14.dp),
        horizontalAlignment = Alignment.Start,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(11.dp),
        ) {
            Box(
                Modifier.size(42.dp)
                    .clip(RoundedCornerShape(13.dp))
                    .background(Brush.linearGradient(listOf(Color(0xFF343943), Panel)))
                    .border(1.dp, Color(0xFF454A55), RoundedCornerShape(13.dp)),
                contentAlignment = Alignment.Center,
            ) {
                Text("H", color = AccentSoft, fontSize = 24.sp, fontWeight = FontWeight.SemiBold)
            }
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("HallsForge", color = Bright, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                Text("ASSET STUDIO", color = Muted, fontSize = 8.sp, letterSpacing = 0.8.sp)
            }
            Spacer(Modifier.weight(1f))
            Box(
                Modifier.size(36.dp).clip(RoundedCornerShape(10.dp))
                    .background(Panel).border(1.dp, Hairline, RoundedCornerShape(10.dp))
                    .clickable(onClick = onDismiss),
                contentAlignment = Alignment.Center,
            ) {
                Text("×", color = AccentSoft, fontSize = 23.sp, fontWeight = FontWeight.Light)
            }
        }
        Spacer(Modifier.height(27.dp))
        Text("WORKSPACE", color = Muted, fontSize = 8.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp)
        Spacer(Modifier.height(9.dp))
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(1.dp),
        ) {
            ForgeNavItem("01", "CREATE", !librarySelected && !assetsSelected && !texturesSelected && active == ForgeScreen.SCRIPT, true) { onNavigate(0) }
            ForgeNavItem("AST", "MY ASSETS", assetsSelected, true, onAssets)
            ForgeNavItem("TEX", "TEXTURE LIBRARY", texturesSelected, true, onTextures)
            ForgeNavItem("LIB", "SCRIPT LIBRARY", librarySelected, true, onLibrary)
            if (generationRuns.isNotEmpty()) {
                Spacer(Modifier.height(13.dp))
                Text(
                    "GENERATIONS", color = Muted, fontSize = 8.sp,
                    fontWeight = FontWeight.SemiBold, letterSpacing = 1.sp,
                    modifier = Modifier.padding(start = 4.dp, bottom = 5.dp),
                )
                generationRuns.forEach { run ->
                    ForgeGenerationNavItem(
                        run = run,
                        selected = selectedRunJobId == run.jobId && active == ForgeScreen.GENERATING && !librarySelected && !assetsSelected && !texturesSelected,
                        onClick = { onGenerationRun(run) },
                    )
                }
            }
        }
        Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
        Spacer(Modifier.height(12.dp))
        ForgeNavItem("SET", "SETTINGS", false, true, onSettings)
        Spacer(Modifier.height(5.dp))
    }
}


@Composable
private fun ForgeGenerationNavItem(
    run: BatchAssetUiState,
    selected: Boolean,
    onClick: () -> Unit,
) {
    val failed = run.status == "Failed"
    val indicator = if (failed) Failure else Warning
    val shape = RoundedCornerShape(11.dp)
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp)
            .clip(shape)
            .background(if (selected) Color(0xFF1D2026) else Color.Transparent)
            .border(1.dp, if (selected) Color(0xFF3A3F49) else Color.Transparent, shape)
            .clickable(onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Box(Modifier.size(8.dp).background(indicator, CircleShape))
        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text(
                run.name.ifBlank { "Asset generation" },
                color = if (selected) Bright else Muted,
                fontSize = 10.sp,
                fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
            Text(
                if (failed) "FAILED" else run.status.uppercase() + " · " + run.progress.coerceIn(0, 100) + "%",
                color = indicator,
                fontSize = 8.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 0.25.sp,
            )
        }
        if (selected) Box(Modifier.size(5.dp).background(AccentSoft, CircleShape))
    }
}


@Composable
private fun ForgeNavItem(
    glyph: String,
    label: String,
    selected: Boolean,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val itemShape = RoundedCornerShape(12.dp)
    Row(
        modifier = Modifier.fillMaxWidth().padding(vertical = 3.dp)
            .clip(itemShape)
            .background(if (selected) Color(0xFF1D2026) else Color.Transparent)
            .border(1.dp, if (selected) Color(0xFF3A3F49) else Color.Transparent, itemShape)
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 10.dp, vertical = 9.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(
            Modifier.size(35.dp).clip(RoundedCornerShape(10.dp))
                .background(if (selected) Color(0xFF2B3039) else Color(0xFF14161B)),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                glyph,
                color = when {
                    selected -> AccentSoft
                    enabled -> Muted
                    else -> Muted.copy(alpha = 0.38f)
                },
                fontSize = if (glyph.length > 2) 9.sp else 11.sp,
                fontWeight = FontWeight.SemiBold,
                letterSpacing = 0.15.sp,
            )
        }
        Text(
            label,
            modifier = Modifier.weight(1f),
            color = when {
                selected -> Bright
                enabled -> Muted
                else -> Muted.copy(alpha = 0.38f)
            },
            fontSize = 11.sp,
            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Medium,
            letterSpacing = 0.35.sp,
        )
        if (selected) {
            Box(Modifier.size(5.dp).background(AccentSoft, CircleShape))
        }
    }
}


@Composable
private fun AppHeader(
    connected: Boolean,
    configured: Boolean,
    pageLabel: String,
    onMenu: () -> Unit,
    onSettings: () -> Unit,
) {
    val statusColor = when {
        connected -> Success
        configured -> Warning
        else -> Muted
    }
    Row(
        modifier = Modifier.fillMaxWidth().height(40.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Box(
                Modifier.size(38.dp).clip(RoundedCornerShape(12.dp))
                    .background(Panel).border(1.dp, Hairline, RoundedCornerShape(12.dp))
                    .clickable(onClick = onMenu),
                contentAlignment = Alignment.Center,
            ) {
                Canvas(Modifier.size(18.dp)) {
                    val left = 1.5.dp.toPx()
                    val right = size.width - left
                    for (index in 0..2) {
                        val y = (3.5f + index * 5.5f).dp.toPx()
                        drawLine(
                            color = AccentSoft,
                            start = Offset(left, y),
                            end = Offset(right, y),
                            strokeWidth = 1.7.dp.toPx(),
                            cap = StrokeCap.Round,
                        )
                    }
                }
            }
            Column(verticalArrangement = Arrangement.spacedBy(0.dp)) {
                Text("HallsForge", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.SemiBold)
                Text(pageLabel, color = Muted, fontSize = 9.sp, letterSpacing = 0.25.sp)
            }
        }
        Row(
            modifier = Modifier.clip(RoundedCornerShape(20.dp))
                .background(Panel)
                .border(1.dp, Hairline, RoundedCornerShape(20.dp))
                .clickable(onClick = onSettings)
                .padding(horizontal = 9.dp, vertical = 7.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            Box(Modifier.size(6.dp).background(statusColor, CircleShape))
            Text(
                when {
                    connected -> "Online"
                    configured -> "Offline"
                    else -> "Connect"
                },
                color = statusColor,
                fontSize = 9.sp,
                fontWeight = FontWeight.Medium,
            )
        }
    }
}


@Composable
private fun ScriptScreen(
    script: String,
    engineVersion: String,
    textureMode: String,
    textureCount: Int,
    onTextureModeChange: (String) -> Unit,
    errorMessage: String?,
    onScriptChange: (String) -> Unit,
    onClear: () -> Unit,
    onGenerate: () -> Unit,
    activeBatchCount: Int,
    onViewRuns: () -> Unit,
    onBatchMode: () -> Unit,
) {
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            Modifier.fillMaxWidth().height(31.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("Python source", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (activeBatchCount > 0) {
                    Text(
                        "RUNNING · " + activeBatchCount,
                        color = Warning,
                        fontSize = 8.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.clickable(onClick = onViewRuns).padding(horizontal = 4.dp, vertical = 5.dp),
                    )
                }
                Text(
                    "BATCH · UP TO 10",
                    color = AccentSoft,
                    fontSize = 8.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp))
                        .clickable(onClick = onBatchMode)
                        .padding(horizontal = 6.dp, vertical = 5.dp),
                )
                Text("ENGINE $engineVersion", color = Muted, fontSize = 8.sp, letterSpacing = 0.35.sp)
            }
        }
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth()
                .clip(RoundedCornerShape(15.dp)).background(PanelInner)
                .border(1.dp, Hairline, RoundedCornerShape(15.dp)),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    Box(Modifier.size(6.dp).background(Color(0xFFD4DAE4), CircleShape))
                    Text("main.py", color = Bright, fontSize = 11.sp, fontWeight = FontWeight.Medium, fontFamily = FontFamily.Monospace)
                }
                Text(
                    "Clear",
                    color = Muted,
                    fontSize = 10.sp,
                    modifier = Modifier.clip(RoundedCornerShape(7.dp))
                        .clickable(onClick = onClear).padding(horizontal = 8.dp, vertical = 5.dp),
                )
            }
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            Box(modifier = Modifier.fillMaxWidth().weight(1f).padding(horizontal = 12.dp, vertical = 11.dp)) {
                if (script.isEmpty()) {
                    Text(
                        "from hallsforge import Mesh, export_glb\n\n# Build your asset",
                        color = Muted.copy(alpha = 0.7f),
                        fontSize = 12.sp,
                        lineHeight = 20.sp,
                        fontFamily = FontFamily.Monospace,
                    )
                }
                BasicTextField(
                    value = script,
                    onValueChange = onScriptChange,
                    modifier = Modifier.fillMaxSize(),
                    textStyle = TextStyle(color = Bright, fontSize = 12.sp, lineHeight = 20.sp, fontFamily = FontFamily.Monospace),
                    cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                )
            }
            Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline))
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 8.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text("${script.length} chars", color = Muted, fontSize = 9.sp)
                Text(
                    String.format(java.util.Locale.US, "%.1f / 1 MB", script.toByteArray(Charsets.UTF_8).size / 1024.0),
                    color = Muted,
                    fontSize = 9.sp,
                    fontFamily = FontFamily.Monospace,
                )
            }
        }
        errorMessage?.let { Text(it, color = Failure, fontSize = 10.sp, lineHeight = 14.sp) }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextureGenerationOption(
                textureMode = textureMode,
                textureCount = textureCount,
                onTextureModeChange = onTextureModeChange,
                modifier = Modifier.weight(1.15f),
            )
            GlassActionButton(
                text = "Generate",
                enabled = script.isNotBlank(),
                onClick = onGenerate,
                modifier = Modifier.weight(0.85f),
            )
        }
    }
}


@Composable
private fun TextureGenerationOption(
    textureMode: String,
    textureCount: Int,
    onTextureModeChange: (String) -> Unit,
    modifier: Modifier = Modifier,
) {
    val enabled = textureMode == "TEXTURED"
    Row(
        modifier = modifier.fillMaxWidth()
            .clip(RoundedCornerShape(11.dp))
            .background(Panel)
            .border(1.dp, Hairline, RoundedCornerShape(11.dp))
            .padding(horizontal = 11.dp, vertical = 8.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            Text("INCLUDE UPLOADED TEXTURES", color = Bright, fontSize = 9.sp, fontWeight = FontWeight.SemiBold)
            Text(
                if (textureCount == 1) "1 texture stored in your library"
                else "$textureCount textures stored in your library",
                color = Muted,
                fontSize = 8.sp,
            )
        }
        Box(
            modifier = Modifier.clip(RoundedCornerShape(8.dp))
                .background(if (enabled) Accent else PanelInner)
                .border(1.dp, if (enabled) Accent else Hairline, RoundedCornerShape(8.dp))
                .clickable {
                    onTextureModeChange(if (enabled) "TEXTURELESS" else "TEXTURED")
                }
                .padding(horizontal = 15.dp, vertical = 7.dp),
            contentAlignment = Alignment.Center,
        ) {
            Text(
                if (enabled) "ON" else "OFF",
                color = if (enabled) Ink else Muted,
                fontSize = 9.sp,
                fontWeight = FontWeight.Bold,
                letterSpacing = 0.35.sp,
            )
        }
    }
}


@Composable
private fun BatchScriptScreen(
    drafts: List<BatchAssetDraft>,
    engineVersion: String,
    textureMode: String,
    textureCount: Int,
    onTextureModeChange: (String) -> Unit,
    errorMessage: String?,
    onDraftChange: (BatchAssetDraft) -> Unit,
    onAddAsset: () -> Unit,
    onRemoveAsset: (String) -> Unit,
    onSwitchSingle: () -> Unit,
    activeBatchCount: Int,
    onViewRuns: () -> Unit,
    onGenerate: () -> Unit,
) {
    val valid = drafts.isNotEmpty() && drafts.size <= 10 && drafts.all { draft ->
        draft.script.isNotBlank() &&
            draft.script.toByteArray(Charsets.UTF_8).size <= HallsForgeGatewayClient.MAX_SCRIPT_BYTES
    }
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            Modifier.fillMaxWidth().height(31.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("Batch creation", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            Text("ENGINE " + engineVersion, color = Muted, fontSize = 8.sp, letterSpacing = 0.35.sp)
        }
        Row(
            Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                "Create 1–10 separate assets in parallel.",
                color = Muted,
                fontSize = 10.sp,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                if (activeBatchCount > 0) {
                    Text(
                        "RUNNING · " + activeBatchCount,
                        color = Warning,
                        fontSize = 8.sp,
                        fontWeight = FontWeight.SemiBold,
                        modifier = Modifier.clickable(onClick = onViewRuns).padding(horizontal = 5.dp, vertical = 6.dp),
                    )
                }
                Text(
                    "SINGLE MODE",
                    color = AccentSoft,
                    fontSize = 8.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.clip(RoundedCornerShape(8.dp))
                        .clickable(onClick = onSwitchSingle)
                        .padding(horizontal = 7.dp, vertical = 6.dp),
                )
            }
        }
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            drafts.forEachIndexed { index, draft ->
                Column(
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
                        .background(PanelInner)
                        .border(1.dp, Hairline, RoundedCornerShape(14.dp))
                        .padding(11.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(
                        Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            "ASSET " + (index + 1).toString().padStart(2, '0'),
                            color = AccentSoft,
                            fontSize = 9.sp,
                            fontWeight = FontWeight.SemiBold,
                            letterSpacing = 0.5.sp,
                        )
                        if (drafts.size > 1) {
                            Text(
                                "REMOVE",
                                color = Failure,
                                fontSize = 8.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.clickable { onRemoveAsset(draft.id) }
                                    .padding(horizontal = 5.dp, vertical = 4.dp),
                            )
                        }
                    }
                    Text("ASSET NAME", color = Muted, fontSize = 8.sp, letterSpacing = 0.35.sp)
                    BasicTextField(
                        value = draft.name,
                        onValueChange = { onDraftChange(draft.copy(name = it.take(80))) },
                        modifier = Modifier.fillMaxWidth()
                            .clip(RoundedCornerShape(8.dp))
                            .background(Panel)
                            .padding(horizontal = 10.dp, vertical = 9.dp),
                        singleLine = true,
                        textStyle = TextStyle(color = Bright, fontSize = 11.sp),
                        decorationBox = { inner ->
                            if (draft.name.isBlank()) Text("Name this asset", color = Muted, fontSize = 11.sp)
                            inner()
                        },
                    )
                    Text("PYTHON SOURCE", color = Muted, fontSize = 8.sp, letterSpacing = 0.35.sp)
                    Box(
                        Modifier.fillMaxWidth().heightIn(min = 128.dp)
                            .clip(RoundedCornerShape(8.dp))
                            .background(Color(0xFF050608))
                            .border(1.dp, Hairline, RoundedCornerShape(8.dp))
                            .padding(10.dp),
                    ) {
                        if (draft.script.isBlank()) {
                            Text(
                                "Paste a separate HallsForge Python script for this asset.",
                                color = Muted.copy(alpha = 0.7f),
                                fontSize = 10.sp,
                                lineHeight = 16.sp,
                            )
                        }
                        BasicTextField(
                            value = draft.script,
                            onValueChange = { onDraftChange(draft.copy(script = it)) },
                            modifier = Modifier.fillMaxWidth().heightIn(min = 108.dp),
                            textStyle = TextStyle(
                                color = Bright,
                                fontSize = 10.sp,
                                lineHeight = 16.sp,
                                fontFamily = FontFamily.Monospace,
                            ),
                            cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                        )
                    }
                    val scriptBytes = draft.script.toByteArray(Charsets.UTF_8).size
                    Text(
                        scriptBytes.toString() + " bytes · " +
                            String.format(java.util.Locale.US, "%.1f / 1 MB", scriptBytes / 1024.0),
                        color = if (scriptBytes > HallsForgeGatewayClient.MAX_SCRIPT_BYTES) Failure else Muted,
                        fontSize = 8.sp,
                        fontFamily = FontFamily.Monospace,
                    )
                }
            }
            if (drafts.size < 10) {
                Text(
                    "＋  ADD ANOTHER ASSET  (" + drafts.size + "/10)",
                    color = AccentSoft,
                    fontSize = 9.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.fillMaxWidth()
                        .clip(RoundedCornerShape(10.dp))
                        .background(Panel)
                        .border(1.dp, Hairline, RoundedCornerShape(10.dp))
                        .clickable(onClick = onAddAsset)
                        .padding(vertical = 13.dp),
                )
            } else {
                Text("Maximum batch size reached · 10 independent assets", color = Muted, fontSize = 9.sp)
            }
        }
        errorMessage?.let { Text(it, color = Failure, fontSize = 10.sp, lineHeight = 14.sp) }
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            TextureGenerationOption(
                textureMode = textureMode,
                textureCount = textureCount,
                onTextureModeChange = onTextureModeChange,
                modifier = Modifier.weight(1.15f),
            )
            GlassActionButton(
                text = "Generate " + drafts.size + " assets",
                enabled = valid,
                onClick = onGenerate,
                modifier = Modifier.weight(0.85f),
            )
        }
    }
}


@Composable
private fun BatchGenerationScreen(
    jobs: List<BatchAssetUiState>,
    busy: Boolean,
    onMyAssets: () -> Unit,
    onNewBatch: () -> Unit,
) {
    val saved = jobs.count { it.status == "Saved" }
    val completed = jobs.count { it.status == "Saved" || it.status == "Failed" }
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(11.dp)) {
        Row(
            Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                if (jobs.size == 1) "Generation progress" else "Batch generation",
                color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium,
            )
            StatusChip(
                if (busy) "RUNNING " + completed + "/" + jobs.size
                else if (saved == jobs.size) "COMPLETE"
                else "FINISHED",
                if (busy) Warning else if (saved > 0) Success else Failure,
            )
        }
        Text(
            if (busy) {
                if (jobs.size == 1) "This asset is running. You can return to Create and start another generation."
                else "Each asset is running as an independent job."
            } else if (jobs.size == 1) {
                if (saved == 1) "The generated asset is saved in My Assets."
                else "This generation has finished."
            } else "Saved " + saved + " of " + jobs.size + " assets to My Assets.",
            color = Muted,
            fontSize = 10.sp,
            lineHeight = 15.sp,
        )
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            jobs.forEach { job ->
                Column(
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
                        .background(Panel)
                        .border(1.dp, Hairline, RoundedCornerShape(12.dp))
                        .padding(11.dp),
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Row(
                        Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            job.name,
                            modifier = Modifier.weight(1f),
                            color = Bright,
                            fontSize = 12.sp,
                            fontWeight = FontWeight.Medium,
                            maxLines = 2,
                        )
                        Text(
                            job.status.uppercase(),
                            color = when (job.status) {
                                "Saved" -> Success
                                "Failed" -> Failure
                                else -> Warning
                            },
                            fontSize = 8.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                    Box(Modifier.fillMaxWidth().height(5.dp).clip(CircleShape).background(Hairline)) {
                        Box(
                            Modifier.fillMaxWidth(job.progress.coerceIn(0, 100) / 100f)
                                .fillMaxSize()
                                .clip(CircleShape)
                                .background(if (job.status == "Failed") Failure else Success),
                        )
                    }
                    Text(
                        job.stage + " · " + job.progress.coerceIn(0, 100) + "%",
                        color = Muted,
                        fontSize = 8.sp,
                    )
                    job.error?.let {
                        Text(it, color = Failure, fontSize = 9.sp, lineHeight = 13.sp)
                    }
                }
            }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GhostActionButton("MY ASSETS", Modifier.weight(1f), onMyAssets)
            GlassActionButton(
                text = "NEW GENERATION",
                modifier = Modifier.weight(1f),
                onClick = onNewBatch,
            )
        }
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
    val spinnerPhase = rememberFramePhase(900L)
    val steps = listOf("Prepare worker", "Build geometry", "Run script", "Package GLB")
    val thresholds = listOf(14, 48, 88, 100)
    val active = when {
        progress < 14 -> 0
        progress < 48 -> 1
        progress < 88 -> 2
        else -> 3
    }.coerceIn(0, 3)
    val progressColor = if (progress >= 100) Success else Warning
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Generation", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            StatusChip(if (busy) "PROCESSING" else if (errorMessage != null) "STOPPED" else "COMPLETE", if (busy) Warning else if (errorMessage != null) Failure else Success)
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Bottom,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                "${progress.coerceIn(0, 100)}%",
                color = Bright,
                fontSize = 43.sp,
                lineHeight = 47.sp,
                fontWeight = FontWeight.Light,
            )
            Column(
                modifier = Modifier.weight(1f).padding(start = 17.dp, bottom = 5.dp),
                verticalArrangement = Arrangement.spacedBy(3.dp),
            ) {
                Text(if (busy) "CURRENT STAGE" else "LAST STAGE", color = Muted, fontSize = 8.sp, letterSpacing = 0.35.sp)
                Text(stage, color = Bright, fontSize = 12.sp, lineHeight = 16.sp, fontWeight = FontWeight.Medium)
                Text("RUN $runLabel", color = Muted, fontSize = 8.sp, fontFamily = FontFamily.Monospace)
            }
        }
        Box(Modifier.fillMaxWidth().height(7.dp).clip(CircleShape).background(Hairline)) {
            Box(Modifier.fillMaxWidth(progress.coerceIn(0, 100) / 100f).fillMaxHeight().clip(CircleShape).background(progressColor))
        }
        Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
            steps.forEachIndexed { index, label ->
                val done = progress >= thresholds[index]
                val current = index == active && busy
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 9.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    Box(
                        Modifier.size(25.dp).clip(CircleShape)
                            .background(if (done) Color(0xFF202329) else Panel)
                            .border(1.dp, if (done) Success.copy(alpha = 0.6f) else if (current) Warning.copy(alpha = 0.75f) else Hairline, CircleShape),
                        contentAlignment = Alignment.Center,
                    ) {
                        when {
                            done -> Text("✓", color = Success, fontSize = 12.sp, fontWeight = FontWeight.Bold)
                            current -> Canvas(Modifier.size(13.dp)) {
                                drawArc(color = Warning.copy(alpha = 0.2f), startAngle = 0f, sweepAngle = 360f, useCenter = false, style = Stroke(width = 2.dp.toPx(), cap = StrokeCap.Round))
                                drawArc(color = Warning, startAngle = spinnerPhase * 360f, sweepAngle = 245f, useCenter = false, style = Stroke(width = 2.2.dp.toPx(), cap = StrokeCap.Round))
                            }
                            else -> Text((index + 1).toString(), color = Muted, fontSize = 9.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                    Text(label, modifier = Modifier.weight(1f), color = if (done) Success else if (current) Warning else Muted, fontSize = 12.sp)
                    Text(
                        when { done -> "Done"; current -> "Running"; else -> "Waiting" },
                        color = if (done) Success else if (current) Warning else Muted,
                        fontSize = 9.sp,
                    )
                }
            }
        }
        Spacer(Modifier.weight(1f))
        if (!busy) {
            errorMessage?.let { Text(it, color = Failure, fontSize = 10.sp, lineHeight = 15.sp) }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                GhostActionButton("Edit", Modifier.weight(1f), onEditScript)
                GlassActionButton("Try again", modifier = Modifier.weight(1.2f), onClick = onRetry)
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
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
            Text("Generation", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            StatusChip("FAILED", Failure)
        }
        Text("The script could not complete.", color = Bright, fontSize = 21.sp, lineHeight = 26.sp, fontWeight = FontWeight.Medium)
        Column(
            modifier = Modifier.weight(1f).fillMaxWidth()
                .clip(RoundedCornerShape(14.dp)).background(Color(0xFF140B0B))
                .border(1.dp, Color(0xFF462222), RoundedCornerShape(14.dp)).padding(13.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Text("ERROR", color = Failure, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.4.sp)
            Text(error, color = Color(0xFFF0D6D6), fontSize = 11.sp, lineHeight = 17.sp, fontFamily = FontFamily.Monospace)
        }
        GhostActionButton(if (copied) "Copied" else "Copy error", Modifier.fillMaxWidth()) {
            val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
            clipboard.setPrimaryClip(ClipData.newPlainText("HallsForge script error", error))
            copied = true
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GhostActionButton("Edit script", Modifier.weight(1f), onEditScript)
            GlassActionButton("Try again", modifier = Modifier.weight(1.2f), onClick = onRetry)
        }
    }
}


@Composable
private fun PreviewScreen(
    previewFile: File?,
    revision: String,
    captureThumbnail: Boolean,
    onThumbnailCaptured: (android.graphics.Bitmap) -> Unit,
    onContinue: () -> Unit,
) {
    val sizeLabel = previewFile?.let {
        if (it.length() >= 1024L * 1024L) String.format(java.util.Locale.US, "%.1f MB", it.length() / (1024.0 * 1024.0))
        else String.format(java.util.Locale.US, "%.0f KB", it.length() / 1024.0)
    } ?: "—"
    var previewError by remember(revision) { mutableStateOf<String?>(null) }
    var previewReady by remember(revision) { mutableStateOf(false) }
    var retryKey by remember(revision) { mutableStateOf(0) }
    var debugLines by remember(revision) { mutableStateOf(listOf("Preview ready", "File: " + (previewFile?.absolutePath ?: "missing"))) }
    fun recordDebug(message: String) {
        debugLines = (debugLines + message).takeLast(30)
    }
    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            Modifier.fillMaxWidth().height(31.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("3D Preview", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            StatusChip(
                when { previewError != null -> "PREVIEW ERROR"; previewReady -> "READY"; else -> "LOADING" },
                when { previewError != null -> Failure; previewReady -> Success; else -> Warning },
            )
        }
        Box(
            modifier = Modifier.weight(1f).fillMaxWidth()
                .clip(RoundedCornerShape(17.dp)).background(Color(0xFF090A0D))
                .border(1.dp, Color(0xFF292B31), RoundedCornerShape(17.dp)),
            contentAlignment = Alignment.Center,
        ) {
            if (previewFile != null) {
                ModelPreview(
                    revision = "$revision-$retryKey",
                    previewFile = previewFile,
                    captureThumbnail = captureThumbnail,
                    onPreviewError = { message ->
                        previewError = message.takeIf { it.isNotBlank() }
                        if (message.isBlank()) previewReady = false
                    },
                    onPreviewReady = { thumbnail ->
                        previewReady = true
                        recordDebug("Android: viewer reported MODEL_LOAD ready")
                        if (thumbnail != null) onThumbnailCaptured(thumbnail)
                    },
                    onDebug = ::recordDebug,
                )
                Text(
                    "GLB  ·  $sizeLabel",
                    modifier = Modifier.align(Alignment.BottomStart).padding(11.dp)
                        .clip(RoundedCornerShape(7.dp)).background(Color(0xCC08090C))
                        .padding(horizontal = 8.dp, vertical = 5.dp),
                    color = Bright.copy(alpha = 0.8f),
                    fontSize = 9.sp,
                    fontFamily = FontFamily.Monospace,
                )
                if (previewError != null) {
                    Column(
                        modifier = Modifier.align(Alignment.Center).padding(14.dp)
                            .clip(RoundedCornerShape(13.dp)).background(Color(0xFF160D0D))
                            .border(1.dp, Color(0xFF532727), RoundedCornerShape(13.dp)).padding(13.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(8.dp),
                    ) {
                        Text("Preview unavailable", color = Color(0xFFFFA0A0), fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        Text(previewError ?: "Try loading the model again.", color = Muted, fontSize = 10.sp, lineHeight = 15.sp)
                        GhostActionButton("Retry preview", Modifier.fillMaxWidth()) {
                            previewError = null
                            previewReady = false
                            retryKey++
                        }
                    }
                }
            } else {
                Text("Generated model not found.", color = Failure, fontSize = 11.sp)
            }
        }
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text("Drag to orbit  ·  Pinch to zoom", color = Muted, fontSize = 9.sp)
            GlassActionButton(
                text = "Export",
                modifier = Modifier.width(118.dp),
                enabled = previewFile?.isFile == true && previewFile.length() >= 20L,
                onClick = onContinue,
            )
        }
    }
}


@Composable
private fun ExportScreen(
    previewFile: File?,
    assetName: String,
    onAssetNameChange: (String) -> Unit,
    assetCreatedAtMillis: Long?,
    inspection: AssetInspection?,
    exportMessage: String?,
    exporting: Boolean,
    exported: Boolean,
    onDownload: () -> Unit,
    onNewAsset: () -> Unit,
) {
    val diskSize = previewFile?.takeIf { it.isFile }?.let { formatAssetBytes(it.length()) } ?: "—"
    val inspectionData = inspection?.takeIf { it.inspectionError == null }
    val geometryVram = when {
        inspection != null && inspectionData == null -> "Unavailable"
        inspectionData != null -> formatAssetBytes(inspectionData.geometryVramBytes)
        else -> "—"
    }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            Modifier.fillMaxWidth().height(31.dp),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Asset details", color = Bright, fontSize = 17.sp, fontWeight = FontWeight.Medium)
            StatusChip(
                when { exporting -> "SAVING"; exported -> "SAVED"; else -> "GLB READY" },
                when { exporting -> Warning; else -> Success },
            )
        }

        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            Column(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp)).background(Panel)
                    .border(1.dp, Hairline, RoundedCornerShape(12.dp)).padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(7.dp),
            ) {
                Eyebrow("ASSET NAME")
                BasicTextField(
                    value = assetName,
                    onValueChange = onAssetNameChange,
                    modifier = Modifier.fillMaxWidth().height(34.dp),
                    singleLine = true,
                    textStyle = TextStyle(
                        color = Bright,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Medium,
                        fontFamily = StixFontFamily,
                    ),
                    decorationBox = { innerTextField ->
                        if (assetName.isBlank()) {
                            Text("Name this asset", color = Muted, fontSize = 14.sp)
                        }
                        innerTextField()
                    },
                )
                Text("This name becomes the exported GLB filename.", color = Muted, fontSize = 9.sp)
            }

            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                AssetMetricCard("DISK SIZE", diskSize, Modifier.weight(1f))
                AssetMetricCard("GEOMETRY VRAM EST.", geometryVram, Modifier.weight(1f))
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                AssetMetricCard(
                    "CREATION DATE",
                    assetCreatedAtMillis?.let { formatAssetDate(it) } ?: "—",
                    Modifier.weight(1f),
                )
                AssetMetricCard(
                    "TOTAL MESHES",
                    inspectionData?.meshCount?.toString() ?: "—",
                    Modifier.weight(1f),
                )
            }

            AssetDetailsSection(
                title = "UV MAPPING CHECK",
                rows = listOf(
                    "Mesh primitives with UVs" to (inspectionData?.let {
                        it.uvPrimitiveCount.toString() + " / " + it.primitiveCount.toString()
                    } ?: "—"),
                    "TEXCOORD_0" to (inspectionData?.uvCoverageStatus ?: "—"),
                    "UV coordinates" to (inspectionData?.uvCoordinateStatus ?: "—"),
                ),
            )

            AssetDetailsSection(
                title = "GEOMETRY & ATTRIBUTES",
                rows = listOf(
                    "Total meshes" to (inspectionData?.meshCount?.toString() ?: "—"),
                    "Mesh primitives" to (inspectionData?.primitiveCount?.toString() ?: "—"),
                    "Vertices" to (inspectionData?.vertexCount?.let { String.format(java.util.Locale.US, "%,d", it) } ?: "—"),
                    "Triangles" to (inspectionData?.triangleCount?.let { String.format(java.util.Locale.US, "%,d", it) } ?: "—"),
                    "Normals" to (inspectionData?.normalCoverageStatus ?: "—"),
                    "Tangents" to (inspectionData?.tangentCoverageStatus ?: "—"),
                    "Vertex colours" to (inspectionData?.colorCoverageStatus ?: "—"),
                    "Nodes" to (inspectionData?.nodeCount?.toString() ?: "—"),
                    "Materials" to (inspectionData?.materialCount?.toString() ?: "—"),
                ),
            )

            AssetDetailsSection(
                title = "EXPORT FILE",
                rows = listOf(
                    "Format" to "glTF Binary · GLB 2.0",
                    "Filename" to assetGlbFileName(assetName),
                    "Destination" to "Downloads / HallsForge",
                ),
            )

            inspection?.inspectionError?.let { message ->
                Text(
                    "Some geometry details could not be inspected: " + message,
                    color = Warning,
                    fontSize = 9.sp,
                    lineHeight = 13.sp,
                )
            }
            Text(
                "VRAM is an estimate of unique geometry buffers in the GLB. Actual GPU use can vary by device and renderer; this estimate excludes textures, driver alignment and temporary rendering buffers.",
                color = Muted,
                fontSize = 9.sp,
                lineHeight = 13.sp,
            )
        }

        exportMessage?.let {
            Text(it, color = if (exported) Success else Failure, fontSize = 10.sp, lineHeight = 14.sp)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            GlassActionButton(
                text = when { exporting -> "Saving…"; exported -> "Saved"; else -> "Save GLB" },
                modifier = Modifier.weight(1.2f),
                enabled = !exporting && !exported && previewFile?.isFile == true && assetName.isNotBlank(),
                onClick = onDownload,
            )
            GhostActionButton("New asset", Modifier.weight(0.8f), onNewAsset)
        }
    }
}

@Composable
private fun AssetMetricCard(label: String, value: String, modifier: Modifier = Modifier) {
    Column(
        modifier.clip(RoundedCornerShape(11.dp)).background(Panel)
            .border(1.dp, Hairline, RoundedCornerShape(11.dp)).padding(horizontal = 10.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Eyebrow(label)
        Text(value, color = Bright, fontSize = 12.sp, fontWeight = FontWeight.SemiBold, lineHeight = 16.sp)
    }
}

@Composable
private fun AssetDetailsSection(title: String, rows: List<Pair<String, String>>) {
    Column(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(11.dp)).background(Panel)
            .border(1.dp, Hairline, RoundedCornerShape(11.dp)).padding(horizontal = 11.dp, vertical = 10.dp),
        verticalArrangement = Arrangement.spacedBy(7.dp),
    ) {
        Eyebrow(title)
        rows.forEachIndexed { index, pair ->
            Row(
                Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(pair.first, color = Muted, fontSize = 9.sp, modifier = Modifier.weight(1f))
                Text(
                    pair.second,
                    color = Bright,
                    fontSize = 9.sp,
                    fontWeight = FontWeight.Medium,
                    textAlign = androidx.compose.ui.text.style.TextAlign.End,
                    modifier = Modifier.weight(1f),
                )
            }
            if (index < rows.lastIndex) {
                Box(Modifier.fillMaxWidth().height(1.dp).background(Hairline.copy(alpha = 0.72f)))
            }
        }
    }
}

private fun formatAssetBytes(bytes: Long): String {
    if (bytes <= 0L) return "0 B"
    val value = bytes.toDouble()
    return when {
        bytes >= (1L shl 30) -> String.format(java.util.Locale.US, "%.2f GB", value / (1L shl 30).toDouble())
        bytes >= (1L shl 20) -> String.format(java.util.Locale.US, "%.2f MB", value / (1L shl 20).toDouble())
        bytes >= (1L shl 10) -> String.format(java.util.Locale.US, "%.1f KB", value / (1L shl 10).toDouble())
        else -> bytes.toString() + " B"
    }
}

private fun formatAssetDate(timestamp: Long): String =
    java.text.SimpleDateFormat("dd MMM yyyy · HH:mm", java.util.Locale.getDefault())
        .format(java.util.Date(timestamp))

private fun assetGlbFileName(name: String): String {
    val cleaned = name.trim()
        .replace(Regex("[^A-Za-z0-9._-]+"), "-")
        .replace(Regex("-{2,}"), "-")
        .trim('.', '-', '_')
        .replace(Regex("(?i)\\.glb$"), "")
    return (cleaned.ifBlank { "hallsforge-asset" }) + ".glb"
}


@Composable
private fun Eyebrow(text: String) {
    Text(text.uppercase(), color = Muted, fontSize = 8.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.45.sp)
}


@Composable
private fun StatusChip(text: String, color: Color) {
    Row(
        modifier = Modifier.clip(RoundedCornerShape(20.dp))
            .background(color.copy(alpha = 0.10f))
            .border(1.dp, color.copy(alpha = 0.28f), RoundedCornerShape(20.dp))
            .padding(horizontal = 8.dp, vertical = 5.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(5.dp),
    ) {
        Box(Modifier.size(5.dp).background(color, CircleShape))
        Text(text, color = color, fontSize = 8.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.25.sp)
    }
}


@Composable
private fun GlassActionButton(
    text: String,
    detail: String? = null,
    modifier: Modifier = Modifier.fillMaxWidth(),
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(11.dp)
    Box(
        modifier = modifier.height(if (detail == null) 48.dp else 56.dp)
            .clip(shape)
            .background(if (enabled) AccentSoft else Panel)
            .border(1.dp, if (enabled) Color.White.copy(alpha = 0.13f) else Hairline, shape)
            .clickable(enabled = enabled, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(1.dp)) {
            Text(text, color = if (enabled) Ink else Muted, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
            detail?.let { Text(it, color = if (enabled) Ink.copy(alpha = 0.62f) else Muted, fontSize = 9.sp) }
        }
    }
}


@Composable
private fun GhostActionButton(
    text: String,
    modifier: Modifier = Modifier,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(11.dp)
    Box(
        modifier = modifier.height(48.dp).clip(shape)
            .background(Panel)
            .border(1.dp, Hairline, shape)
            .clickable(onClick = onClick),
        contentAlignment = Alignment.Center,
    ) {
        Text(text, color = Bright, fontSize = 11.sp, fontWeight = FontWeight.Medium)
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
private fun GatewaySettingsDialog(
    initialUrl: String,
    onDismiss: () -> Unit,
    onSave: (String) -> Unit,
) {
    var url by remember { mutableStateOf(initialUrl) }
    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(horizontal = 20.dp)
                .clip(RoundedCornerShape(18.dp)).background(Panel)
                .border(1.dp, Hairline, RoundedCornerShape(18.dp)).padding(17.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.CenterVertically) {
                Text("Connection", color = Bright, fontSize = 20.sp, fontWeight = FontWeight.SemiBold)
                Text("HTTPS", color = Success, fontSize = 9.sp, fontWeight = FontWeight.SemiBold)
            }
            Text("Gateway URL", color = Muted, fontSize = 10.sp)
            Box(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(PanelInner)
                    .border(1.dp, Hairline, RoundedCornerShape(10.dp))
                    .padding(horizontal = 12.dp, vertical = 13.dp),
            ) {
                if (url.isEmpty()) Text("https://", color = Muted, fontSize = 12.sp)
                BasicTextField(
                    value = url,
                    onValueChange = { url = it },
                    modifier = Modifier.fillMaxWidth(),
                    singleLine = true,
                    textStyle = TextStyle(color = Bright, fontSize = 12.sp, fontFamily = StixFontFamily),
                    cursorBrush = Brush.verticalGradient(listOf(AccentSoft, Accent)),
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                GhostActionButton("Cancel", Modifier.weight(1f), onDismiss)
                GlassActionButton("Save", modifier = Modifier.weight(1.2f), enabled = url.startsWith("https://")) { onSave(url) }
            }
        }
    }
}


@Composable
private fun ModelPreview(
    revision: String,
    previewFile: File,
    captureThumbnail: Boolean,
    onPreviewError: (String) -> Unit,
    onPreviewReady: (android.graphics.Bitmap?) -> Unit,
    onDebug: (String) -> Unit,
) {
    val latestPreviewFile = rememberUpdatedState(previewFile)
    val latestCaptureThumbnail = rememberUpdatedState(captureThumbnail)
    val latestOnPreviewReady = rememberUpdatedState(onPreviewReady)
    AndroidView(
        modifier = Modifier.fillMaxSize().clipToBounds(),
        factory = { ctx ->
            val loader = WebViewAssetLoader.Builder()
                .addPathHandler("/models/", object : WebViewAssetLoader.PathHandler {
                    override fun handle(path: String): WebResourceResponse? {
                        if (path != "preview.glb") {
                            return WebResourceResponse(null, null, null).apply {
                                setStatusCodeAndReasonPhrase(404, "Not Found")
                            }
                        }
                        val file = latestPreviewFile.value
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

            var thumbnailCaptureStarted = false
            val modelWebView = WebView(ctx)
            modelWebView.apply {
                // A fixed native layout size plus a clipped AndroidView prevents
                // WebView's compositor surface from painting outside its Compose bounds.
                layoutParams = ViewGroup.LayoutParams(
                    ViewGroup.LayoutParams.MATCH_PARENT,
                    ViewGroup.LayoutParams.MATCH_PARENT,
                )
                setBackgroundColor(android.graphics.Color.TRANSPARENT)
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
                        thumbnailCaptureStarted = false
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
                            if (latestCaptureThumbnail.value && !thumbnailCaptureStarted) {
                                thumbnailCaptureStarted = true
                                modelWebView.postDelayed({
                                    modelWebView.evaluateJavascript(
                                        "(function(){const model=document.getElementById('model');" +
                                            "return model && typeof model.toDataURL==='function' " +
                                            "? model.toDataURL('image/jpeg',0.84) : null;})()",
                                    ) { rawResult ->
                                        val dataUrl = runCatching {
                                            org.json.JSONTokener(rawResult ?: "null").nextValue() as? String
                                        }.getOrNull()
                                        val thumbnail = runCatching {
                                            val encoded = dataUrl?.substringAfter("base64,", "")
                                                ?.takeIf { it.isNotBlank() } ?: return@runCatching null
                                            val bytes = Base64.decode(encoded, Base64.DEFAULT)
                                            BitmapFactory.decodeByteArray(bytes, 0, bytes.size)
                                        }.getOrNull()
                                        latestOnPreviewReady.value(thumbnail)
                                    }
                                }, 300L)
                            } else if (!latestCaptureThumbnail.value) {
                                latestOnPreviewReady.value(null)
                            }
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
            modelWebView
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

private data class AssetInspection(
    val meshCount: Int,
    val primitiveCount: Int,
    val uvPrimitiveCount: Int,
    val uvAccessorCount: Int,
    val validUvAccessorCount: Int,
    val normalPrimitiveCount: Int,
    val tangentPrimitiveCount: Int,
    val colorPrimitiveCount: Int,
    val nodeCount: Int,
    val materialCount: Int,
    val vertexCount: Long,
    val triangleCount: Long,
    val geometryVramBytes: Long,
    val inspectionError: String? = null,
) {
    val uvCoverageStatus: String get() = attributeCoverage(uvPrimitiveCount, primitiveCount)
    val uvCoordinateStatus: String get() = when {
        uvAccessorCount == 0 -> "Not available"
        validUvAccessorCount == uvAccessorCount -> "Valid VEC2 data"
        else -> "Invalid or incomplete VEC2 data"
    }
    val normalCoverageStatus: String get() = attributeCoverage(normalPrimitiveCount, primitiveCount)
    val tangentCoverageStatus: String get() = attributeCoverage(tangentPrimitiveCount, primitiveCount)
    val colorCoverageStatus: String get() = attributeCoverage(colorPrimitiveCount, primitiveCount)

    companion object {
        fun unavailable(message: String) = AssetInspection(
            meshCount = 0,
            primitiveCount = 0,
            uvPrimitiveCount = 0,
            uvAccessorCount = 0,
            validUvAccessorCount = 0,
            normalPrimitiveCount = 0,
            tangentPrimitiveCount = 0,
            colorPrimitiveCount = 0,
            nodeCount = 0,
            materialCount = 0,
            vertexCount = 0L,
            triangleCount = 0L,
            geometryVramBytes = 0L,
            inspectionError = message,
        )
    }
}

private fun attributeCoverage(present: Int, total: Int): String = when {
    total <= 0 -> "No mesh primitives"
    present >= total -> "Present everywhere"
    present > 0 -> "Present on " + present + " / " + total
    else -> "Missing"
}

private object GlbInspector {
    private const val JSON_CHUNK_TYPE = 0x4E4F534A
    private const val BIN_CHUNK_TYPE = 0x004E4942

    fun inspect(file: File): AssetInspection {
        val data = file.readBytes()
        require(data.size >= 20) { "The GLB is too small to inspect." }
        require(String(data, 0, 4, Charsets.US_ASCII) == "glTF") { "The GLB header is invalid." }

        val buffer = ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN)
        require(buffer.getInt(4) == 2) { "Only GLB 2.0 files can be inspected." }
        val declaredLength = buffer.getInt(8).toLong() and 0xffffffffL
        require(declaredLength == data.size.toLong()) { "The GLB declared length does not match its file size." }

        val jsonLength = buffer.getInt(12).toLong() and 0xffffffffL
        require(buffer.getInt(16) == JSON_CHUNK_TYPE) { "The GLB JSON chunk is missing." }
        require(jsonLength >= 2L && jsonLength <= data.size.toLong() - 20L) { "The GLB JSON chunk is truncated." }
        val jsonText = String(data, 20, jsonLength.toInt(), Charsets.UTF_8)
            .trimEnd(' ', '\u0000', '\r', '\n', '\t')
        val root = JSONObject(jsonText)

        var binaryOffset = -1
        var binaryLength = 0
        var chunkOffset = 20 + jsonLength.toInt()
        while (chunkOffset + 8 <= data.size) {
            val chunkLength = buffer.getInt(chunkOffset).toLong() and 0xffffffffL
            val chunkType = buffer.getInt(chunkOffset + 4)
            val payloadOffset = chunkOffset + 8
            require(chunkLength <= data.size.toLong() - payloadOffset.toLong()) { "A GLB chunk is truncated." }
            if (chunkType == BIN_CHUNK_TYPE && binaryOffset < 0) {
                binaryOffset = payloadOffset
                binaryLength = chunkLength.toInt()
            }
            chunkOffset = payloadOffset + chunkLength.toInt()
        }

        val meshes = root.optJSONArray("meshes") ?: JSONArray()
        val accessors = root.optJSONArray("accessors") ?: JSONArray()
        val bufferViews = root.optJSONArray("bufferViews") ?: JSONArray()
        val geometryAccessorIndices = mutableSetOf<Int>()
        val uvAccessorIndices = mutableSetOf<Int>()
        var primitiveCount = 0
        var uvPrimitiveCount = 0
        var normalPrimitiveCount = 0
        var tangentPrimitiveCount = 0
        var colorPrimitiveCount = 0
        var vertexCount = 0L
        var triangleCount = 0L

        for (meshIndex in 0 until meshes.length()) {
            val mesh = meshes.optJSONObject(meshIndex) ?: continue
            val primitives = mesh.optJSONArray("primitives") ?: JSONArray()
            for (primitiveIndex in 0 until primitives.length()) {
                val primitive = primitives.optJSONObject(primitiveIndex) ?: continue
                primitiveCount++
                val attributes = primitive.optJSONObject("attributes") ?: JSONObject()

                val uvIndex = attributes.optInt("TEXCOORD_0", -1)
                if (uvIndex >= 0) {
                    uvPrimitiveCount++
                    uvAccessorIndices.add(uvIndex)
                }
                if (attributes.optInt("NORMAL", -1) >= 0) normalPrimitiveCount++
                if (attributes.optInt("TANGENT", -1) >= 0) tangentPrimitiveCount++
                if (attributes.optInt("COLOR_0", -1) >= 0) colorPrimitiveCount++

                val keys = attributes.keys()
                while (keys.hasNext()) {
                    val accessorIndex = attributes.optInt(keys.next(), -1)
                    if (accessorIndex >= 0) geometryAccessorIndices.add(accessorIndex)
                }

                val positionIndex = attributes.optInt("POSITION", -1)
                val positions = accessors.optJSONObject(positionIndex)
                val primitiveVertices = positions?.optLong("count", 0L)?.coerceAtLeast(0L) ?: 0L
                vertexCount += primitiveVertices

                val indexAccessorIndex = primitive.optInt("indices", -1)
                val indexAccessor = accessors.optJSONObject(indexAccessorIndex)
                if (indexAccessorIndex >= 0) geometryAccessorIndices.add(indexAccessorIndex)
                val elementCount = indexAccessor?.optLong("count", primitiveVertices)
                    ?.coerceAtLeast(0L) ?: primitiveVertices
                when (primitive.optInt("mode", 4)) {
                    4 -> triangleCount += elementCount / 3L
                    5, 6 -> triangleCount += if (elementCount > 2L) elementCount - 2L else 0L
                }
            }
        }

        val validUvCount = uvAccessorIndices.count { accessorIndex ->
            isValidUvAccessor(accessorIndex, accessors, bufferViews, data, binaryOffset, binaryLength)
        }
        val geometryBytes = geometryAccessorIndices.sumOf { accessorIndex ->
            accessorByteSize(accessorIndex, accessors)
        }

        return AssetInspection(
            meshCount = meshes.length(),
            primitiveCount = primitiveCount,
            uvPrimitiveCount = uvPrimitiveCount,
            uvAccessorCount = uvAccessorIndices.size,
            validUvAccessorCount = validUvCount,
            normalPrimitiveCount = normalPrimitiveCount,
            tangentPrimitiveCount = tangentPrimitiveCount,
            colorPrimitiveCount = colorPrimitiveCount,
            nodeCount = root.optJSONArray("nodes")?.length() ?: 0,
            materialCount = root.optJSONArray("materials")?.length() ?: 0,
            vertexCount = vertexCount,
            triangleCount = triangleCount,
            geometryVramBytes = geometryBytes,
        )
    }

    private fun accessorByteSize(index: Int, accessors: JSONArray): Long {
        val accessor = accessors.optJSONObject(index) ?: return 0L
        val componentCount = when (accessor.optString("type")) {
            "SCALAR" -> 1L
            "VEC2" -> 2L
            "VEC3" -> 3L
            "VEC4" -> 4L
            "MAT2" -> 4L
            "MAT3" -> 9L
            "MAT4" -> 16L
            else -> return 0L
        }
        val componentBytes = when (accessor.optInt("componentType", 0)) {
            5120, 5121 -> 1L
            5122, 5123 -> 2L
            5125, 5126 -> 4L
            else -> return 0L
        }
        val count = accessor.optLong("count", 0L).coerceAtLeast(0L)
        val bytesPerElement = componentCount * componentBytes
        if (count > Long.MAX_VALUE / bytesPerElement) return 0L
        return count * bytesPerElement
    }

    private fun isValidUvAccessor(
        accessorIndex: Int,
        accessors: JSONArray,
        bufferViews: JSONArray,
        data: ByteArray,
        binaryOffset: Int,
        binaryLength: Int,
    ): Boolean {
        val accessor = accessors.optJSONObject(accessorIndex) ?: return false
        if (accessor.optString("type") != "VEC2") return false

        val componentType = accessor.optInt("componentType", 0)
        val componentBytes = when (componentType) {
            5126 -> 4
            5121 -> if (accessor.optBoolean("normalized", false)) 1 else return false
            5123 -> if (accessor.optBoolean("normalized", false)) 2 else return false
            else -> return false
        }
        val count = accessor.optLong("count", 0L)
        if (count <= 0L || binaryOffset < 0 || binaryLength <= 0) return false

        val viewIndex = accessor.optInt("bufferView", -1)
        val view = bufferViews.optJSONObject(viewIndex) ?: return false
        if (view.optInt("buffer", 0) != 0) return false

        val elementBytes = componentBytes * 2L
        val stride = view.optInt("byteStride", elementBytes.toInt()).toLong()
        if (stride < elementBytes) return false
        val viewOffset = view.optLong("byteOffset", 0L)
        val viewLength = view.optLong("byteLength", -1L)
        val accessorOffset = accessor.optLong("byteOffset", 0L)
        if (viewOffset < 0L || viewLength < 0L || accessorOffset < 0L) return false

        val lastEndInView = accessorOffset + (count - 1L) * stride + elementBytes
        if (lastEndInView > viewLength) return false
        val absoluteStart = binaryOffset.toLong() + viewOffset + accessorOffset
        val absoluteEnd = absoluteStart + (count - 1L) * stride + elementBytes
        if (absoluteStart < 0L || absoluteEnd > data.size.toLong()) return false
        if (viewOffset + viewLength > binaryLength.toLong()) return false

        if (componentType == 5126) {
            val viewBuffer = ByteBuffer.wrap(data).order(ByteOrder.LITTLE_ENDIAN)
            for (vertex in 0 until count) {
                val uvOffset = (absoluteStart + vertex * stride).toInt()
                if (!viewBuffer.getFloat(uvOffset).isFinite() ||
                    !viewBuffer.getFloat(uvOffset + componentBytes).isFinite()
                ) return false
            }
        }
        return true
    }
}

private data class GenerationProgress(
    val status: String,
    val conclusion: String,
    val progress: Int,
    val stage: String,
)

private object GatewaySettingsStore {
    private const val PREF_KEY = "hallsforge_gateway_url"
    fun read(context: Context): String =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getString(PREF_KEY, DEFAULT_GATEWAY_URL) ?: DEFAULT_GATEWAY_URL
    fun write(context: Context, value: String) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putString(PREF_KEY, value).apply()
    }
}

private object HallsForgeGatewayClient {
    const val MAX_SCRIPT_BYTES = 1024 * 1024
    private const val MAX_ASSET_BYTES = 50L * 1024L * 1024L

    fun checkConnection(baseUrl: String): String {
        val health = apiRequest(baseUrl, "GET", "/health").json()
        if (health.optString("status") != "ok" || !health.optBoolean("github_configured")) {
            throw IllegalStateException("HallsForge gateway is online but not configured.")
        }
        return health.optString("engine_version").takeIf { it.isNotBlank() }
            ?: throw IllegalStateException("The gateway did not report its engine version.")
    }

    fun dispatchGeneration(
        baseUrl: String,
        jobId: String,
        script: String,
        textureMode: String = "TEXTURELESS",
        textureIds: List<String> = emptyList(),
    ): Long {
        val mode = textureMode.trim().uppercase()
        require(mode == "TEXTURED" || mode == "TEXTURELESS") {
            "Texture mode must be TEXTURED or TEXTURELESS."
        }
        require((mode == "TEXTURED" && textureIds.isNotEmpty()) || (mode == "TEXTURELESS" && textureIds.isEmpty())) {
            "TEXTURED mode requires synced ImageKit texture IDs; TEXTURELESS mode must not include them."
        }
        require(textureIds.size <= 128 && textureIds.distinct().size == textureIds.size &&
            textureIds.all { it.matches(Regex("^[a-f0-9]{32}$")) }) {
            "The selected ImageKit texture IDs are invalid."
        }
        val body = JSONObject()
            .put("job_id", jobId)
            .put("script", script)
            .put("texture_mode", mode)
        body.put("texture_ids", JSONArray(textureIds))
        val response = apiRequest(baseUrl, "POST", "/v1/jobs", body).json()
        val runId = response.optLong("run_id", 0L)
        if (runId <= 0L) throw IllegalStateException("The gateway did not return a generation run ID.")
        return runId
    }

    fun getGenerationProgress(baseUrl: String, runId: Long, jobId: String): GenerationProgress {
        val run = apiRequest(baseUrl, "GET", "/v1/jobs/" + runId + "?job_id=" + jobId).json()
        return GenerationProgress(
            status = run.optString("status", "queued"),
            conclusion = run.optString("conclusion", ""),
            progress = run.optInt("progress", 4),
            stage = run.optString("stage", "Waiting for the HallsForge runner"),
        )
    }

    fun getScriptError(baseUrl: String, runId: Long, jobId: String): String? =
        apiRequest(baseUrl, "GET", "/v1/jobs/" + runId + "/error?job_id=" + jobId)
            .json().optString("error").takeIf { it.isNotBlank() }

    fun downloadGeneratedAsset(baseUrl: String, runId: Long, jobId: String, destination: File) {
        val connection = openConnectionWithRetry(baseUrl, "GET", "/v1/jobs/" + runId + "/asset?job_id=" + jobId)
        try {
            val code = connection.responseCode
            if (code !in 200..299) {
                val detail = connection.errorStream?.bufferedReader()?.use { it.readText() }.orEmpty()
                val message = runCatching { JSONObject(detail).optString("detail") }.getOrNull()
                    ?.takeIf { it.isNotBlank() }
                throw IllegalStateException(message ?: "Gateway asset download failed (" + code + ").")
            }
            if (connection.contentLengthLong > MAX_ASSET_BYTES) {
                throw IllegalStateException("Generated GLB exceeds the 50 MB limit.")
            }
            val parent = destination.parentFile ?: throw IllegalStateException("Preview folder is unavailable.")
            if (!parent.exists() && !parent.mkdirs()) throw IllegalStateException("Could not create preview folder.")
            val temporary = File(parent, destination.name + ".part")
            temporary.delete()
            try {
                connection.inputStream.use { input ->
                    FileOutputStream(temporary).use { output ->
                        val buffer = ByteArray(8192)
                        var written = 0L
                        while (true) {
                            val count = input.read(buffer)
                            if (count < 0) break
                            written += count
                            if (written > MAX_ASSET_BYTES) throw IllegalStateException("Generated GLB exceeds the 50 MB limit.")
                            output.write(buffer, 0, count)
                        }
                    }
                }
                if (temporary.length() < 20L) throw IllegalStateException("Generated GLB is incomplete.")
                FileInputStream(temporary).use { input ->
                    val header = ByteArray(12)
                    if (input.read(header) != 12 ||
                        String(header, 0, 4, Charsets.US_ASCII) != "glTF" ||
                        java.nio.ByteBuffer.wrap(header, 4, 4).order(java.nio.ByteOrder.LITTLE_ENDIAN).int != 2
                    ) throw IllegalStateException("The gateway returned an invalid GLB 2.0 file.")
                    val declared = java.nio.ByteBuffer.wrap(header, 8, 4)
                        .order(java.nio.ByteOrder.LITTLE_ENDIAN).int.toLong() and 0xffffffffL
                    if (declared != temporary.length()) throw IllegalStateException("GLB header length mismatch.")
                }
                if (destination.exists() && !destination.delete()) throw IllegalStateException("Could not replace the old preview.")
                if (!temporary.renameTo(destination)) throw IllegalStateException("Could not save the generated preview.")
            } catch (exception: Exception) {
                temporary.delete()
                throw exception
            }
        } finally {
            connection.disconnect()
        }
    }

    private data class ApiResponse(val code: Int, val body: String) {
        fun json(): JSONObject = if (body.isBlank()) JSONObject() else JSONObject(body)
    }

    private fun openConnection(baseUrl: String, method: String, path: String,
                               body: JSONObject? = null): HttpURLConnection {
        val root = baseUrl.trim().trimEnd('/')
        val parsed = URL(root)
        val localHttp = parsed.protocol == "http" &&
            parsed.host in setOf("localhost", "127.0.0.1", "10.0.2.2")
        require(parsed.protocol == "https" || localHttp) { "HallsForge gateway must use HTTPS." }
        val connection = (URL(root + path).openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            requestMethod = method
            connectTimeout = 20000
            readTimeout = 120000
            setRequestProperty("Accept", "application/json, model/gltf-binary")
            setRequestProperty("User-Agent", "HallsForge-Android")
            if (body != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        if (body != null) connection.outputStream.use {
            it.write(body.toString().toByteArray(Charsets.UTF_8))
        }
        return connection
    }

    private fun openConnectionWithRetry(baseUrl: String, method: String, path: String,
                                        body: JSONObject? = null): HttpURLConnection {
        // Render Free can return a transient gateway response while its instance wakes.
        // POST retries reuse the same job ID; the server makes that operation idempotent.
        val retryDelaysMs = longArrayOf(1000, 2000, 4000, 8000, 12000, 15000, 15000)
        val transientCodes = setOf(502, 503, 504, 520, 521, 522, 524)
        var lastFailure: IOException? = null

        for (attempt in 0..retryDelaysMs.size) {
            var connection: HttpURLConnection? = null
            try {
                connection = openConnection(baseUrl, method, path, body)
                val code = connection.responseCode
                if (code !in transientCodes) return connection

                lastFailure = IOException("Temporary gateway response: " + code)
                connection.disconnect()
            } catch (exception: IOException) {
                connection?.disconnect()
                lastFailure = exception
            }

            if (attempt < retryDelaysMs.size) {
                try {
                    Thread.sleep(retryDelaysMs[attempt])
                } catch (interrupted: InterruptedException) {
                    Thread.currentThread().interrupt()
                    throw IllegalStateException("Gateway connection retry was interrupted.", interrupted)
                }
            }
        }

        throw IllegalStateException(
            "HallsForge gateway is still waking up or temporarily unavailable. Please try again.",
            lastFailure
        )
    }

    private fun apiRequest(baseUrl: String, method: String, path: String,
                           body: JSONObject? = null): ApiResponse {
        val connection = openConnectionWithRetry(baseUrl, method, path, body)
        try {
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val payload = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(payload).optString("detail") }.getOrNull()
                    ?.takeIf { it.isNotBlank() }
                throw IllegalStateException(detail ?: "HallsForge gateway request failed (" + code + ").")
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
