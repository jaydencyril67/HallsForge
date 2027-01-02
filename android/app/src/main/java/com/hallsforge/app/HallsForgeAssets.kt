package com.hallsforge.app

import android.content.Context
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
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

internal data class HallsForgeSavedAsset(
    val id: String,
    val name: String,
    val createdAtMillis: Long,
    val file: File,
    val sourceScript: String,
    val jobId: String,
) {
    val sizeBytes: Long get() = file.length()
}

/**
 * Durable on-device asset catalogue. Generated files live in app-private filesDir,
 * not cacheDir, so Android cache cleanup and subsequent generations cannot overwrite them.
 */
internal object HallsForgeAssetStore {
    private const val ROOT = "hallsforge_assets"
    private const val MAX_GLB_BYTES = 50L * 1024L * 1024L
    private const val MAX_SCRIPT_BYTES = 48 * 1024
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
            "The source script exceeds the 48 KB storage limit."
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
    var renaming by remember { mutableStateOf<HallsForgeSavedAsset?>(null) }
    var renameValue by remember { mutableStateOf("") }
    var deleting by remember { mutableStateOf<HallsForgeSavedAsset?>(null) }
    val filtered = remember(assets, query) {
        assets.filter { query.isBlank() || it.name.contains(query, ignoreCase = true) }
    }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(9.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().height(31.dp),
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
            Row(horizontalArrangement = Arrangement.spacedBy(9.dp), verticalAlignment = Alignment.CenterVertically) {
                Text("Back", color = AssetsMuted, fontSize = 10.sp,
                    modifier = Modifier.clickable(onClick = onBack).padding(4.dp))
                Text(
                    if (loading) "Loading…" else "Refresh",
                    color = if (loading) AssetsMuted else AssetsAccent,
                    fontSize = 10.sp,
                    modifier = Modifier.clickable(enabled = !loading, onClick = onRefresh).padding(4.dp),
                )
                Text("Create", color = AssetsBright, fontSize = 10.sp,
                    modifier = Modifier.clickable(onClick = onCreate).padding(4.dp))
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
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(11.dp))
                    .background(Color(0xFF160D0D)).border(1.dp, Color(0xFF462222), RoundedCornerShape(11.dp))
                    .padding(11.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                Text("Asset library issue", color = Color(0xFFFF9A9A), fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                Text(error, color = AssetsMuted, fontSize = 10.sp, lineHeight = 14.sp)
                Text("Retry", color = AssetsAccent, fontSize = 10.sp,
                    modifier = Modifier.clickable(onClick = onRefresh).padding(vertical = 3.dp))
            }
        }
        notice?.let {
            Text(it, color = AssetsAccent, fontSize = 9.sp, lineHeight = 13.sp)
        }

        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (loading && assets.isEmpty()) {
                Text("Loading saved assets…", color = AssetsMuted, fontSize = 10.sp)
            } else if (filtered.isEmpty()) {
                Column(
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp))
                        .background(AssetsPanel).border(1.dp, AssetsLine, RoundedCornerShape(14.dp))
                        .padding(horizontal = 16.dp, vertical = 22.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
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

            filtered.forEach { asset ->
                Column(
                    modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                        .background(AssetsPanel).border(1.dp, AssetsLine, RoundedCornerShape(13.dp))
                        .padding(11.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(9.dp)) {
                        Box(
                            modifier = Modifier.clip(RoundedCornerShape(9.dp))
                                .background(AssetsInner).border(1.dp, AssetsLine, RoundedCornerShape(9.dp))
                                .padding(horizontal = 10.dp, vertical = 9.dp),
                        ) {
                            Text("3D", color = AssetsAccent, fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                        }
                        Column(modifier = Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                            Text(asset.name, color = AssetsBright, fontSize = 13.sp,
                                fontWeight = FontWeight.Medium, maxLines = 2)
                            Text(
                                formatSavedAssetDate(asset.createdAtMillis) + "  ·  " + formatSavedAssetBytes(asset.sizeBytes),
                                color = AssetsMuted,
                                fontSize = 8.sp,
                            )
                        }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        SavedAssetAction("PREVIEW", Modifier.weight(1f), true) { onOpen(asset) }
                        SavedAssetAction("DOWNLOAD", Modifier.weight(1f), true) { onDownload(asset) }
                        SavedAssetAction("SOURCE", Modifier.weight(1f), asset.sourceScript.isNotBlank()) { onUseScript(asset) }
                    }
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        SavedAssetAction("RENAME", Modifier.weight(1f), true) {
                            renameValue = asset.name
                            renaming = asset
                        }
                        SavedAssetAction("DELETE", Modifier.weight(1f), true, destructive = true) {
                            deleting = asset
                        }
                    }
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
                    modifier = Modifier.fillMaxWidth()
                        .background(AssetsInner, RoundedCornerShape(8.dp))
                        .padding(11.dp),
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
