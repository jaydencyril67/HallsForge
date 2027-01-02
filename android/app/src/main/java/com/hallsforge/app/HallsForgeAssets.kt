package com.hallsforge.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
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
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

internal data class HallsForgeSavedAsset(
    val id: String,
    val name: String,
    val createdAtMillis: Long,
    val file: File,
    val sourceScript: String,
    val jobId: String,
) {
    val sizeBytes: Long get() = file.length()
    val thumbnailFile: File get() = File(file.parentFile, "thumbnail.jpg")
}

/**
 * Durable on-device asset catalogue. Generated files live in app-private filesDir,
 * not cacheDir, so Android cache cleanup and subsequent generations cannot overwrite them.
 */
internal object HallsForgeAssetStore {
    private const val ROOT = "hallsforge_assets"
    private const val MAX_GLB_BYTES = 50L * 1024L * 1024L
    private const val MAX_SCRIPT_BYTES = 1024 * 1024
    private val idPattern = Regex("^[a-f0-9]{32}$")

    fun list(context: Context): List<HallsForgeSavedAsset> {
        val root = root(context)
        val entries = root.listFiles()?.asSequence() ?: return emptyList()
        return entries.mapNotNull { directory ->
            runCatching { readAsset(directory) }.getOrNull()
        }.sortedByDescending { it.createdAtMillis }.toList()
    }

    /**
     * Import the single preview file used by releases before the persistent asset catalogue.
     * Only runs once, and only when no newer catalogue entries already exist.
     */
    fun migrateLegacyPreview(context: Context): HallsForgeSavedAsset? {
        val preferences = context.getSharedPreferences("hallsforge_settings", Context.MODE_PRIVATE)
        val migrationKey = "hallsforge_legacy_preview_migrated"
        if (preferences.getBoolean(migrationKey, false)) return null

        val legacyFile = File(context.cacheDir, "preview.glb")
        if (!legacyFile.isFile || list(context).isNotEmpty()) {
            preferences.edit().putBoolean(migrationKey, true).apply()
            return null
        }

        return try {
            val migrated = save(
                context = context,
                source = legacyFile,
                name = "Recovered HallsForge Asset",
                sourceScript = "",
                jobId = "legacy-preview",
            )
            preferences.edit().putBoolean(migrationKey, true).apply()
            legacyFile.delete()
            migrated
        } catch (exception: Exception) {
            preferences.edit().putBoolean(migrationKey, true).apply()
            throw IllegalStateException(
                "The previous preview file could not be imported: " +
                    (exception.message ?: "unknown storage error"),
                exception,
            )
        }
    }

    fun save(
        context: Context,
        source: File,
        name: String,
        sourceScript: String,
        jobId: String,
    ): HallsForgeSavedAsset {
        require(source.isFile) { "The generated GLB could not be found." }
        validateGlb(source)
        require(sourceScript.toByteArray(Charsets.UTF_8).size <= MAX_SCRIPT_BYTES) {
            "The source script exceeds the 1 MB storage limit."
        }

        val root = root(context)
        if (!root.exists() && !root.mkdirs()) {
            throw IllegalStateException("Could not create the HallsForge asset library.")
        }
        val id = UUID.randomUUID().toString().replace("-", "")
        val directory = File(root, id)
        if (!directory.mkdir()) {
            throw IllegalStateException("Could not create a storage folder for this asset.")
        }

        try {
            val temporary = File(directory, "asset.glb.part")
            val destination = File(directory, "asset.glb")
            FileInputStream(source).use { input ->
                FileOutputStream(temporary).use { output -> input.copyTo(output) }
            }
            validateGlb(temporary)
            if (!temporary.renameTo(destination)) {
                throw IllegalStateException("Could not finalize the saved GLB file.")
            }

            val createdAt = System.currentTimeMillis()
            val metadata = JSONObject()
                .put("schema_version", 1)
                .put("id", id)
                .put("name", cleanName(name))
                .put("created_at", createdAt)
                .put("job_id", jobId.take(96))
                .put("source_script", sourceScript)
                .put("size_bytes", destination.length())
            writeMetadata(directory, metadata)

            return HallsForgeSavedAsset(
                id = id,
                name = metadata.getString("name"),
                createdAtMillis = createdAt,
                file = destination,
                sourceScript = sourceScript,
                jobId = jobId,
            )
        } catch (exception: Exception) {
            directory.deleteRecursively()
            throw exception
        }
    }

    /** Store a compact offline thumbnail captured from the same 3D renderer as the model preview. */
    fun saveThumbnail(context: Context, id: String, bitmap: Bitmap): File {
        requireValidId(id)
        require(bitmap.width > 0 && bitmap.height > 0) { "The model preview image is empty." }

        val directory = File(root(context), id)
        val assetFile = File(directory, "asset.glb")
        if (!directory.isDirectory || !assetFile.isFile ||
            !directory.canonicalFile.parentFile.equals(root(context).canonicalFile)
        ) {
            throw IllegalStateException("The saved asset folder could not be verified.")
        }

        val destination = File(directory, "thumbnail.jpg")
        val temporary = File(directory, "thumbnail.jpg.part")
        val maxDimension = 640
        val scale = minOf(1.0, maxDimension.toDouble() / maxOf(bitmap.width, bitmap.height))
        val outputBitmap = if (scale < 1.0) {
            Bitmap.createScaledBitmap(
                bitmap,
                (bitmap.width * scale).toInt().coerceAtLeast(1),
                (bitmap.height * scale).toInt().coerceAtLeast(1),
                true,
            )
        } else bitmap

        try {
            val compressed = FileOutputStream(temporary).use { output ->
                val result = outputBitmap.compress(Bitmap.CompressFormat.JPEG, 86, output)
                output.fd.sync()
                result
            }
            require(compressed && temporary.length() in 1L..2_000_000L) {
                "The model thumbnail could not be compressed."
            }
            try {
                Files.move(
                    temporary.toPath(),
                    destination.toPath(),
                    StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING,
                )
            } catch (_: AtomicMoveNotSupportedException) {
                Files.move(
                    temporary.toPath(),
                    destination.toPath(),
                    StandardCopyOption.REPLACE_EXISTING,
                )
            }
        } catch (exception: Exception) {
            temporary.delete()
            throw IllegalStateException("Could not save the model thumbnail.", exception)
        } finally {
            if (outputBitmap !== bitmap) outputBitmap.recycle()
        }
        return destination
    }

    fun rename(context: Context, id: String, name: String): HallsForgeSavedAsset {
        requireValidId(id)
        val directory = File(root(context), id)
        val metadataFile = File(directory, "asset.json")
        if (!metadataFile.isFile) throw IllegalStateException("The saved asset could not be found.")
        val metadata = JSONObject(metadataFile.readText(Charsets.UTF_8))
        metadata.put("name", cleanName(name))
        writeMetadata(directory, metadata)
        return readAsset(directory)
            ?: throw IllegalStateException("The saved asset could not be reopened after rename.")
    }

    fun delete(context: Context, id: String): Boolean {
        requireValidId(id)
        val directory = File(root(context), id)
        if (!directory.exists()) return false
        if (!directory.canonicalFile.parentFile.equals(root(context).canonicalFile)) {
            throw IllegalStateException("The asset folder is outside the HallsForge library.")
        }
        return directory.deleteRecursively()
    }

    private fun readAsset(directory: File): HallsForgeSavedAsset? {
        if (!directory.isDirectory || !idPattern.matches(directory.name)) return null
        val metadataFile = File(directory, "asset.json")
        val assetFile = File(directory, "asset.glb")
        if (!metadataFile.isFile || !assetFile.isFile) return null
        validateGlb(assetFile)
        val metadata = JSONObject(metadataFile.readText(Charsets.UTF_8))
        val id = metadata.optString("id", directory.name)
        if (id != directory.name || !idPattern.matches(id)) return null
        val sourceScript = metadata.optString("source_script", "")
        if (sourceScript.toByteArray(Charsets.UTF_8).size > MAX_SCRIPT_BYTES) return null
        return HallsForgeSavedAsset(
            id = id,
            name = cleanName(metadata.optString("name", "HallsForge Asset")),
            createdAtMillis = metadata.optLong("created_at", directory.lastModified()),
            file = assetFile,
            sourceScript = sourceScript,
            jobId = metadata.optString("job_id", ""),
        )
    }

    private fun root(context: Context): File =
        File(context.applicationContext.filesDir, ROOT)

    private fun cleanName(value: String): String =
        value.trim().take(80).ifBlank { "HallsForge Asset" }

    private fun requireValidId(id: String) {
        require(idPattern.matches(id)) { "Invalid HallsForge asset identifier." }
    }

    private fun writeMetadata(directory: File, metadata: JSONObject) {
        val temporary = File(directory, "asset.json.part")
        val destination = File(directory, "asset.json")
        FileOutputStream(temporary).use { output ->
            output.write(metadata.toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
        }
        try {
            try {
                Files.move(
                    temporary.toPath(),
                    destination.toPath(),
                    StandardCopyOption.ATOMIC_MOVE,
                    StandardCopyOption.REPLACE_EXISTING,
                )
            } catch (_: AtomicMoveNotSupportedException) {
                Files.move(
                    temporary.toPath(),
                    destination.toPath(),
                    StandardCopyOption.REPLACE_EXISTING,
                )
            }
        } catch (exception: Exception) {
            temporary.delete()
            throw IllegalStateException("Could not save the asset details.", exception)
        }
    }

    private fun validateGlb(file: File) {
        require(file.isFile && file.length() in 20L..MAX_GLB_BYTES) {
            "The GLB is incomplete or exceeds the 50 MB storage limit."
        }
        val header = ByteArray(12)
        FileInputStream(file).use { input ->
            require(input.read(header) == header.size) { "The GLB header is incomplete." }
        }
        val buffer = ByteBuffer.wrap(header).order(ByteOrder.LITTLE_ENDIAN)
        require(String(header, 0, 4, Charsets.US_ASCII) == "glTF" && buffer.getInt(4) == 2) {
            "Only valid GLB 2.0 assets can be saved."
        }
        val declaredLength = buffer.getInt(8).toLong() and 0xffffffffL
        require(declaredLength == file.length()) { "The GLB size does not match its header." }
    }
}

private val AssetsInk = Color(0xFF000000)
private val AssetsPanel = Color(0xFF1A1721)
private val AssetsInner = Color(0xFF100D17)
private val AssetsBright = Color(0xFFF6F1FC)
private val AssetsMuted = Color(0xFFA9A1B5)
private val AssetsLine = Color(0xFF393044)
private val AssetsAccent = Color(0xFFC39BFF)

@Composable
internal fun HallsForgeAssetsScreen(
    assets: List<HallsForgeSavedAsset>,
    loading: Boolean,
    error: String?,
    notice: String?,
    onRefresh: () -> Unit,
    onBack: () -> Unit,
    onCreate: () -> Unit,
    onOpen: (HallsForgeSavedAsset) -> Unit,
    onDownload: (HallsForgeSavedAsset) -> Unit,
    onUseScript: (HallsForgeSavedAsset) -> Unit,
    onRename: (HallsForgeSavedAsset, String) -> Unit,
    onDelete: (HallsForgeSavedAsset) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var pageMenuExpanded by remember { mutableStateOf(false) }
    var renaming by remember { mutableStateOf<HallsForgeSavedAsset?>(null) }
    var renameValue by remember { mutableStateOf("") }
    var deleting by remember { mutableStateOf<HallsForgeSavedAsset?>(null) }
    val filtered = remember(assets, query) {
        assets.filter { query.isBlank() || it.name.contains(query, ignoreCase = true) }
    }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().height(34.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                Text("My assets", color = AssetsBright, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                Text(
                    assets.size.toString() + if (assets.size == 1) " saved model" else " saved models",
                    color = AssetsMuted,
                    fontSize = 9.sp,
                )
            }
            Box {
                Box(
                    modifier = Modifier.size(34.dp).clip(RoundedCornerShape(10.dp))
                        .background(AssetsInner).border(1.dp, AssetsLine, RoundedCornerShape(10.dp))
                        .clickable { pageMenuExpanded = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("⋮", color = AssetsBright, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                }
                DropdownMenu(
                    expanded = pageMenuExpanded,
                    onDismissRequest = { pageMenuExpanded = false },
                    modifier = Modifier.background(AssetsPanel),
                ) {
                    DropdownMenuItem(
                        text = { Text("Create asset", color = AssetsBright, fontSize = 12.sp) },
                        onClick = { pageMenuExpanded = false; onCreate() },
                    )
                    DropdownMenuItem(
                        text = { Text(if (loading) "Refreshing…" else "Refresh library", color = AssetsBright, fontSize = 12.sp) },
                        enabled = !loading,
                        onClick = { pageMenuExpanded = false; onRefresh() },
                    )
                    DropdownMenuItem(
                        text = { Text("Back", color = AssetsBright, fontSize = 12.sp) },
                        onClick = { pageMenuExpanded = false; onBack() },
                    )
                }
            }
        }

        Box(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                .background(AssetsInner).border(1.dp, AssetsLine, RoundedCornerShape(10.dp))
                .padding(horizontal = 12.dp, vertical = 11.dp),
        ) {
            BasicTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(color = AssetsBright, fontSize = 12.sp),
                decorationBox = { inner ->
                    if (query.isBlank()) Text("Search saved assets", color = AssetsMuted, fontSize = 11.sp)
                    inner()
                },
            )
        }

        if (error != null) {
            Column(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFF160D0D)).border(1.dp, Color(0xFF462222), RoundedCornerShape(10.dp))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Text("Asset library issue", color = Color(0xFFFF9A9A), fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                Text(error, color = AssetsMuted, fontSize = 9.sp, lineHeight = 13.sp)
                Text("Retry", color = AssetsAccent, fontSize = 9.sp,
                    modifier = Modifier.clickable(onClick = onRefresh).padding(vertical = 3.dp))
            }
        }
        notice?.let { Text(it, color = AssetsAccent, fontSize = 9.sp, lineHeight = 13.sp) }

        LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(bottom = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (loading && assets.isEmpty()) {
                item { Text("Loading saved assets…", color = AssetsMuted, fontSize = 10.sp) }
            } else if (filtered.isEmpty()) {
                item(span = { GridItemSpan(2) }) {
                    Column(
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                            .background(AssetsPanel).border(1.dp, AssetsLine, RoundedCornerShape(13.dp))
                            .padding(horizontal = 16.dp, vertical = 22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(7.dp),
                    ) {
                        Text(if (assets.isEmpty()) "Your asset library is ready." else "No matching assets.",
                            color = AssetsBright, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                        Text(
                            if (assets.isEmpty()) "Every successful generation is saved here automatically. Open it later to preview or export again."
                            else "Try a different asset name.",
                            color = AssetsMuted, fontSize = 10.sp, lineHeight = 15.sp,
                        )
                        if (assets.isEmpty()) {
                            Text("CREATE YOUR FIRST ASSET", color = AssetsAccent, fontSize = 10.sp,
                                fontWeight = FontWeight.SemiBold,
                                modifier = Modifier.clickable(onClick = onCreate).padding(7.dp))
                        }
                    }
                }
            } else {
                items(filtered, key = { it.id }) { asset ->
                    SavedAssetCard(
                        asset = asset,
                        onOpen = { onOpen(asset) },
                        onDownload = { onDownload(asset) },
                        onUseScript = { onUseScript(asset) },
                        onRename = {
                            renameValue = asset.name
                            renaming = asset
                        },
                        onDelete = { deleting = asset },
                    )
                }
            }
        }
    }

    renaming?.let { asset ->
        AlertDialog(
            onDismissRequest = { renaming = null },
            containerColor = AssetsPanel,
            titleContentColor = AssetsBright,
            textContentColor = AssetsMuted,
            title = { Text("Rename asset") },
            text = {
                BasicTextField(
                    value = renameValue,
                    onValueChange = { renameValue = it.take(80) },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().background(AssetsInner, RoundedCornerShape(8.dp)).padding(11.dp),
                    textStyle = androidx.compose.ui.text.TextStyle(color = AssetsBright, fontSize = 13.sp),
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    val updated = renameValue.trim()
                    if (updated.isNotBlank()) onRename(asset, updated)
                    renaming = null
                }) { Text("Save", color = AssetsAccent) }
            },
            dismissButton = {
                TextButton(onClick = { renaming = null }) { Text("Cancel", color = AssetsMuted) }
            },
        )
    }

    deleting?.let { asset ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            containerColor = AssetsPanel,
            titleContentColor = AssetsBright,
            textContentColor = AssetsMuted,
            title = { Text("Delete saved asset?") },
            text = { Text("“" + asset.name + "” and its local GLB file will be removed from this device. This cannot be undone.") },
            confirmButton = {
                TextButton(onClick = {
                    onDelete(asset)
                    deleting = null
                }) { Text("Delete", color = Color(0xFFFF9999)) }
            },
            dismissButton = {
                TextButton(onClick = { deleting = null }) { Text("Cancel", color = AssetsMuted) }
            },
        )
    }
}

@Composable
private fun SavedAssetCard(
    asset: HallsForgeSavedAsset,
    onOpen: () -> Unit,
    onDownload: () -> Unit,
    onUseScript: () -> Unit,
    onRename: () -> Unit,
    onDelete: () -> Unit,
) {
    var menuExpanded by remember(asset.id) { mutableStateOf(false) }
    val thumbnailFile = asset.thumbnailFile
    val thumbnailImage by produceState<androidx.compose.ui.graphics.ImageBitmap?>(
        initialValue = null,
        asset.id,
        thumbnailFile.lastModified(),
        thumbnailFile.length(),
    ) {
        value = withContext(Dispatchers.IO) {
            if (thumbnailFile.isFile) {
                BitmapFactory.decodeFile(thumbnailFile.absolutePath)?.asImageBitmap()
            } else null
        }
    }
    Column(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(AssetsPanel).border(1.dp, AssetsLine, RoundedCornerShape(12.dp))
            .padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            Box(
                modifier = Modifier.fillMaxWidth().aspectRatio(1.08f).clip(RoundedCornerShape(8.dp))
                    .background(AssetsInner).border(1.dp, AssetsLine, RoundedCornerShape(8.dp))
                    .clickable(onClick = onOpen),
                contentAlignment = Alignment.Center,
            ) {
                if (thumbnailImage != null) {
                    Image(
                        bitmap = thumbnailImage!!,
                        contentDescription = asset.name,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize().clip(RoundedCornerShape(8.dp)),
                    )
                } else {
                    Column(horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        Text("3D", color = AssetsAccent, fontSize = 28.sp, fontWeight = FontWeight.SemiBold)
                        Text("OPEN TO CREATE PREVIEW", color = AssetsMuted, fontSize = 7.sp, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
            Box(modifier = Modifier.align(Alignment.TopEnd).padding(4.dp)) {
                Box(
                    modifier = Modifier.size(30.dp).clip(RoundedCornerShape(8.dp))
                        .background(Color(0xCC08090B)).clickable { menuExpanded = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("⋮", color = AssetsBright, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                }
                DropdownMenu(
                    expanded = menuExpanded,
                    onDismissRequest = { menuExpanded = false },
                    modifier = Modifier.background(AssetsPanel),
                ) {
                    DropdownMenuItem(text = { Text("Preview", color = AssetsBright, fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onOpen() })
                    DropdownMenuItem(text = { Text("Download", color = AssetsBright, fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onDownload() })
                    DropdownMenuItem(text = { Text("Use source script", color = if (asset.sourceScript.isNotBlank()) AssetsBright else AssetsMuted, fontSize = 12.sp) },
                        enabled = asset.sourceScript.isNotBlank(),
                        onClick = { menuExpanded = false; onUseScript() })
                    DropdownMenuItem(text = { Text("Rename", color = AssetsBright, fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onRename() })
                    DropdownMenuItem(text = { Text("Delete", color = Color(0xFFFF9A9A), fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onDelete() })
                }
            }
        }
        Text(asset.name, color = AssetsBright, fontSize = 11.sp, fontWeight = FontWeight.Medium,
            maxLines = 2, lineHeight = 14.sp)
        Text(
            formatSavedAssetDate(asset.createdAtMillis) + " · " + formatSavedAssetBytes(asset.sizeBytes),
            color = AssetsMuted, fontSize = 7.sp, maxLines = 1,
        )
    }
}


@Composable
private fun SavedAssetAction(
    label: String,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    destructive: Boolean = false,
    onClick: () -> Unit,
) {
    val shape = RoundedCornerShape(8.dp)
    Box(
        modifier = modifier.height(34.dp).clip(shape)
            .background(if (enabled) AssetsInner else AssetsPanel)
            .border(1.dp, if (destructive && enabled) Color(0xFF573333) else AssetsLine, shape)
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 4.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(
            label,
            color = when {
                !enabled -> AssetsMuted.copy(alpha = 0.5f)
                destructive -> Color(0xFFFFA0A0)
                else -> AssetsAccent
            },
            fontSize = 8.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
        )
    }
}

private fun formatSavedAssetDate(timestamp: Long): String =
    SimpleDateFormat("dd MMM yyyy · HH:mm", Locale.getDefault()).format(Date(timestamp))

private fun formatSavedAssetBytes(bytes: Long): String {
    if (bytes <= 0L) return "0 B"
    return when {
        bytes >= (1L shl 30) -> String.format(Locale.US, "%.2f GB", bytes / (1L shl 30).toDouble())
        bytes >= (1L shl 20) -> String.format(Locale.US, "%.2f MB", bytes / (1L shl 20).toDouble())
        bytes >= (1L shl 10) -> String.format(Locale.US, "%.1f KB", bytes / (1L shl 10).toDouble())
        else -> bytes.toString() + " B"
    }
}
