package com.hallsforge.app

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.provider.OpenableColumns
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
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
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.io.FileOutputStream
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

internal val HallsForgeTextureMapTypes = listOf(
    "Normal",
    "Displacement",
    "Albedo/Base Color",
    "Metallic",
    "Roughness",
    "Ambient Occlusion/AO",
)

internal data class HallsForgeTexture(
    val id: String,
    val name: String,
    val file: File,
    val mimeType: String,
    val sizeBytes: Long,
    val widthPx: Int,
    val heightPx: Int,
    val createdAtMillis: Long,
    val sha256: String,
    val mapGroup: String,
    val mapType: String,
    val enabledForUse: Boolean,
    val cloudStatus: String = "PENDING",
    val uploadProgress: Int = 0,
    val cloudError: String? = null,
    val imageKitFileId: String? = null,
    val imageKitUrl: String? = null,
)

internal data class HallsForgeTextureImportResult(
    val texture: HallsForgeTexture,
    val duplicate: Boolean,
)

/**
 * Private, persistent texture catalogue. Original image bytes are kept unchanged;
 * the app stores only metadata alongside them. Textures are not wired into the
 * geometry generator or GLB export in this first-stage library implementation.
 */
internal object HallsForgeTextureStore {
    private const val ROOT = "hallsforge_textures"
    private const val MAX_TEXTURE_BYTES = 25L * 1024L * 1024L
    private const val MAX_DIMENSION = 16384
    private const val MAX_PIXELS = 67_108_864L
    private val idPattern = Regex("^[a-f0-9]{32}$")

    private data class ImageInfo(val mimeType: String, val width: Int, val height: Int)

    fun list(context: Context): List<HallsForgeTexture> {
        val root = root(context)
        return root.listFiles()?.asSequence()
            ?.mapNotNull { directory -> runCatching { readTexture(directory) }.getOrNull() }
            ?.sortedWith(compareByDescending<HallsForgeTexture> { it.createdAtMillis }.thenBy { it.name.lowercase(Locale.ROOT) })
            ?.toList()
            ?: emptyList()
    }

    /**
     * Create a short-lived ZIP bundle of all stored textures for one or more
     * isolated generation jobs. The original library files are never rewritten.
     */
    fun createBundle(context: Context): File {
        val enabled = list(context)
        require(enabled.isNotEmpty()) {
            "No textures have been uploaded yet. Import at least one texture in the Texture Library."
        }
        require(enabled.size <= 128) { "A generation can include at most 128 uploaded texture files." }
        val totalBytes = enabled.sumOf { it.sizeBytes }
        require(totalBytes <= 40L * 1024L * 1024L) {
            "Stored textures exceed the 40 MB generation bundle limit. Remove unused images from the library before generating."
        }
        val totalPixels = enabled.sumOf { it.widthPx.toLong() * it.heightPx.toLong() }
        require(totalPixels <= 64_000_000L) {
            "Stored textures exceed the 64-million decoded-pixel generation budget. Remove unused images from the library before generating."
        }

        val manifest = JSONObject()
            .put("schema_version", 1)
            .put("textures", org.json.JSONArray())
        val records = manifest.getJSONArray("textures")
        enabled.forEach { texture ->
            records.put(
                JSONObject()
                    .put("id", texture.id)
                    .put("name", texture.name)
                    .put("file_name", "textures/" + texture.id + "/" + texture.file.name)
                    .put("mime_type", texture.mimeType)
                    .put("sha256", texture.sha256)
                    .put("width_px", texture.widthPx)
                    .put("height_px", texture.heightPx)
                    .put("map_group", texture.mapGroup)
                    .put("map_type", texture.mapType)
                    .put("enabled", true)
            )
        }

        val destination = File(
            context.cacheDir,
            "hallsforge-textures-" + UUID.randomUUID().toString().replace("-", "") + ".zip",
        )
        try {
            ZipOutputStream(FileOutputStream(destination)).use { zip ->
                zip.setLevel(1)
                enabled.forEach { texture ->
                    val entryName = "textures/" + texture.id + "/" + texture.file.name
                    zip.putNextEntry(ZipEntry(entryName))
                    FileInputStream(texture.file).use { input -> input.copyTo(zip, 32 * 1024) }
                    zip.closeEntry()
                }
                zip.putNextEntry(ZipEntry("manifest.json"))
                zip.write(manifest.toString().toByteArray(Charsets.UTF_8))
                zip.closeEntry()
            }
            require(destination.isFile && destination.length() in 1L..(40L * 1024L * 1024L)) {
                "The generated texture bundle exceeds 40 MB."
            }
            return destination
        } catch (exception: Exception) {
            destination.delete()
            throw exception
        }
    }

    fun importTexture(context: Context, uri: Uri): HallsForgeTextureImportResult {
        val root = root(context)
        if (!root.exists() && !root.mkdirs()) {
            throw IllegalStateException("Could not create the HallsForge texture library.")
        }

        val id = UUID.randomUUID().toString().replace("-", "")
        val directory = File(root, id)
        if (!directory.mkdir()) {
            throw IllegalStateException("Could not create a storage folder for this texture.")
        }

        try {
            val temporary = File(directory, "texture.part")
            val digest = MessageDigest.getInstance("SHA-256")
            var written = 0L
            val input = context.contentResolver.openInputStream(uri)
                ?: throw IllegalStateException("Android could not open the selected image.")

            input.use { source ->
                FileOutputStream(temporary).use { output ->
                    val buffer = ByteArray(32 * 1024)
                    while (true) {
                        val count = source.read(buffer)
                        if (count < 0) break
                        if (count == 0) continue
                        written += count.toLong()
                        require(written <= MAX_TEXTURE_BYTES) {
                            "Each imported texture must be 25 MB or smaller."
                        }
                        digest.update(buffer, 0, count)
                        output.write(buffer, 0, count)
                    }
                    output.fd.sync()
                }
            }
            require(written > 0L) { "The selected image is empty." }

            val imageInfo = inspectImage(temporary)
            val hash = digest.digest().joinToString("") { byte ->
                val value = byte.toInt() and 0xff
                "0123456789abcdef"[value ushr 4].toString() +
                    "0123456789abcdef"[value and 0x0f].toString()
            }

            val duplicate = list(context).firstOrNull { it.sha256 == hash }
            if (duplicate != null) {
                directory.deleteRecursively()
                return HallsForgeTextureImportResult(duplicate, true)
            }

            val originalName = displayName(context, uri)
            val cleanName = cleanName(originalName)
            val classification = inferClassification(cleanName)
            val extension = when (imageInfo.mimeType) {
                "image/jpeg" -> "jpg"
                "image/png" -> "png"
                "image/webp" -> "webp"
                else -> throw IllegalArgumentException("Only JPG, PNG and WebP images are supported.")
            }
            val destination = File(directory, "texture." + extension)
            if (!temporary.renameTo(destination)) {
                throw IllegalStateException("Could not finalize the imported texture.")
            }

            val createdAt = System.currentTimeMillis()
            val metadata = JSONObject()
                .put("schema_version", 1)
                .put("id", id)
                .put("name", cleanName)
                .put("file_name", destination.name)
                .put("mime_type", imageInfo.mimeType)
                .put("width_px", imageInfo.width)
                .put("height_px", imageInfo.height)
                .put("size_bytes", destination.length())
                .put("created_at", createdAt)
                .put("sha256", hash)
                .put("map_group", classification.first)
                .put("map_type", classification.second)
                .put("enabled_for_use", true)
            writeMetadata(directory, metadata)

            val saved = readTexture(directory)
                ?: throw IllegalStateException("The imported texture could not be reopened.")
            return HallsForgeTextureImportResult(saved, false)
        } catch (exception: Exception) {
            directory.deleteRecursively()
            throw exception
        }
    }

    fun setCloudSyncState(
        context: Context,
        id: String,
        status: String,
        progress: Int = 0,
        error: String? = null,
        fileId: String? = null,
        url: String? = null,
    ) {
        val metadata = metadataFor(context, id)
        metadata.put("cloud_status", status)
        metadata.put("upload_progress", progress.coerceIn(0, 100))
        if (error.isNullOrBlank()) metadata.remove("cloud_error") else metadata.put("cloud_error", error.take(500))
        if (!fileId.isNullOrBlank()) metadata.put("imagekit_file_id", fileId)
        if (!url.isNullOrBlank()) metadata.put("imagekit_url", url)
        writeMetadata(File(root(context), id), metadata)
    }

    fun rename(context: Context, id: String, name: String): HallsForgeTexture {
        val metadata = metadataFor(context, id)
        metadata.put("name", cleanName(name))
        writeMetadata(File(root(context), id), metadata)
        return readTexture(File(root(context), id))
            ?: throw IllegalStateException("The texture could not be reopened after renaming.")
    }

    fun organize(
        context: Context,        id: String,
        group: String,
        mapType: String,
    ): HallsForgeTexture {
        require(mapType in HallsForgeTextureMapTypes) { "Choose a supported texture map type." }
        val metadata = metadataFor(context, id)
        metadata.put("map_group", cleanGroup(group))
        metadata.put("map_type", mapType)
        writeMetadata(File(root(context), id), metadata)
        return readTexture(File(root(context), id))
            ?: throw IllegalStateException("The texture could not be reopened after organizing.")
    }

    fun updateDetails(
        context: Context,
        id: String,
        name: String,
        group: String,
        mapType: String,
    ): HallsForgeTexture {
        require(mapType in HallsForgeTextureMapTypes) { "Choose a supported texture map type." }
        val metadata = metadataFor(context, id)
        metadata.put("name", cleanName(name))
        metadata.put("map_group", cleanGroup(group))
        metadata.put("map_type", mapType)
        writeMetadata(File(root(context), id), metadata)
        return readTexture(File(root(context), id))
            ?: throw IllegalStateException("The texture could not be reopened after updating its details.")
    }

    fun setEnabled(context: Context, id: String, enabled: Boolean): HallsForgeTexture {
        val metadata = metadataFor(context, id)
        metadata.put("enabled_for_use", enabled)
        writeMetadata(File(root(context), id), metadata)
        return readTexture(File(root(context), id))
            ?: throw IllegalStateException("The texture could not be reopened after updating its status.")
    }

    fun delete(context: Context, id: String): Boolean {
        requireValidId(id)
        val root = root(context)
        val directory = File(root, id)
        if (!directory.exists()) return false
        if (!directory.canonicalFile.parentFile.equals(root.canonicalFile)) {
            throw IllegalStateException("The texture folder is outside the HallsForge library.")
        }
        return directory.deleteRecursively()
    }

    private fun metadataFor(context: Context, id: String): JSONObject {
        requireValidId(id)
        val directory = File(root(context), id)
        if (!directory.canonicalFile.parentFile.equals(root(context).canonicalFile)) {
            throw IllegalStateException("The texture folder is outside the HallsForge library.")
        }
        val file = File(directory, "texture.json")
        if (!file.isFile) throw IllegalStateException("The selected texture could not be found.")
        return JSONObject(file.readText(Charsets.UTF_8))
    }

    private fun readTexture(directory: File): HallsForgeTexture? {
        if (!directory.isDirectory || !idPattern.matches(directory.name)) return null
        val metadataFile = File(directory, "texture.json")
        if (!metadataFile.isFile) return null
        val metadata = JSONObject(metadataFile.readText(Charsets.UTF_8))
        val id = metadata.optString("id", directory.name)
        if (id != directory.name || !idPattern.matches(id)) return null
        val fileName = metadata.optString("file_name")
        if (fileName !in setOf("texture.jpg", "texture.png", "texture.webp")) return null
        val image = File(directory, fileName)
        if (!image.isFile || image.canonicalFile.parentFile != directory.canonicalFile) return null
        val mime = metadata.optString("mime_type")
        if (mime !in setOf("image/jpeg", "image/png", "image/webp")) return null
        val width = metadata.optInt("width_px")
        val height = metadata.optInt("height_px")
        if (width !in 1..MAX_DIMENSION || height !in 1..MAX_DIMENSION) return null
        val size = image.length()
        if (size !in 1L..MAX_TEXTURE_BYTES) return null
        val legacyMapType = metadata.optString("map_type", "Albedo/Base Color")
        val mapType = canonicalMapType(legacyMapType)
        return HallsForgeTexture(
            id = id,
            name = cleanName(metadata.optString("name", "HallsForge Texture")),
            file = image,
            mimeType = mime,
            sizeBytes = size,
            widthPx = width,
            heightPx = height,
            createdAtMillis = metadata.optLong("created_at", directory.lastModified()),
            sha256 = metadata.optString("sha256"),
            mapGroup = cleanGroup(metadata.optString("map_group", "Unassigned")),
            mapType = mapType,
            enabledForUse = metadata.optBoolean("enabled_for_use", true),
            cloudStatus = metadata.optString("cloud_status", "PENDING"),
            uploadProgress = metadata.optInt("upload_progress", 0).coerceIn(0, 100),
            cloudError = metadata.optString("cloud_error").takeIf { it.isNotBlank() },
            imageKitFileId = metadata.optString("imagekit_file_id").takeIf { it.isNotBlank() },
            imageKitUrl = metadata.optString("imagekit_url").takeIf { it.isNotBlank() },
        )
    }

    private fun inspectImage(file: File): ImageInfo {
        val options = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(file.absolutePath, options)
        val mime = options.outMimeType?.lowercase(Locale.ROOT)
        require(mime == "image/jpeg" || mime == "image/png" || mime == "image/webp") {
            "Unsupported image. Import a JPG, PNG or WebP texture."
        }
        val width = options.outWidth
        val height = options.outHeight
        require(width in 1..MAX_DIMENSION && height in 1..MAX_DIMENSION) {
            "Texture dimensions must be between 1 and 16,384 pixels per side."
        }
        require(width.toLong() * height.toLong() <= MAX_PIXELS) {
            "This image has too many pixels for safe mobile texture storage."
        }
        return ImageInfo(mime!!, width, height)
    }

    private fun displayName(context: Context, uri: Uri): String {
        val resolverName = runCatching {
            context.contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
                ?.use { cursor ->
                    if (cursor.moveToFirst()) cursor.getString(0) else null
                }
        }.getOrNull()
        return resolverName?.takeIf { it.isNotBlank() }
            ?: uri.lastPathSegment?.substringAfterLast('/')?.takeIf { it.isNotBlank() }
            ?: "HallsForge Texture"
    }

    /**
     * Classify imported images into the six supported PBR map roles only.
     * Matching uses complete filename tokens to avoid accidental substring hits.
     */
    private fun inferClassification(name: String): Pair<String, String> {
        val stem = name.replace(Regex("(?i)\\.(jpg|jpeg|png|webp)$"), "")
        val normalized = stem.lowercase(Locale.ROOT)
            .replace(Regex("[^a-z0-9]+"), "_")
            .trim('_')
        val tokens = normalized.split('_').filter { it.isNotBlank() }

        val rules = listOf(
            "Normal" to listOf("normal", "opengl_normal", "normal_opengl", "normal_gl"),
            "Displacement" to listOf("displacement", "height"),
            "Albedo/Base Color" to listOf("albedo", "basecolor", "base_color", "diffuse", "color", "colour"),
            "Metallic" to listOf("metallic", "metalness", "metal"),
            "Roughness" to listOf("roughness", "rough"),
            "Ambient Occlusion/AO" to listOf("ambient_occlusion", "ambientocclusion", "occlusion", "ao"),
        )
        val match = rules.firstNotNullOfOrNull { (role, keywords) ->
            keywords.firstOrNull { keyword ->
                val parts = keyword.split('_')
                tokens.windowed(parts.size).any { it == parts }
            }?.let { role to it }
        }
        val mapType = match?.first ?: "Albedo/Base Color"
        val keyword = match?.second
        val groupTokens = if (keyword == null) tokens else {
            val parts = keyword.split('_')
            val index = tokens.windowed(parts.size).indexOfFirst { it == parts }
            if (index >= 0) tokens.filterIndexed { i, _ -> i !in index until index + parts.size } else tokens
        }
        val cleanedGroupTokens = when (mapType) {
            "Normal" -> groupTokens.filterNot { it in setOf("opengl", "gl") }
            "Ambient Occlusion/AO" -> groupTokens.filterNot { it == "ao" }
            else -> groupTokens
        }
        val group = cleanedGroupTokens.joinToString(" ").ifBlank { "Unassigned" }
        return cleanGroup(group) to mapType
    }

    private fun canonicalMapType(value: String): String {
        val normalized = value.lowercase(Locale.ROOT)
            .replace(Regex("[^a-z0-9]+"), "_")
            .trim('_')
        return when {
            normalized.startsWith("normal") -> "Normal"
            normalized in setOf("displacement", "height", "height_displacement", "disp") -> "Displacement"
            normalized in setOf("albedo", "base_color", "basecolor", "albedo_base_color", "diffuse", "color", "colour") ->
                "Albedo/Base Color"
            normalized in setOf("metallic", "metalness", "metal") -> "Metallic"
            normalized in setOf("roughness", "rough") -> "Roughness"
            normalized in setOf("ambient_occlusion", "ambient_occlusion_ao", "occlusion", "ao") ->
                "Ambient Occlusion/AO"
            else -> "Albedo/Base Color"
        }
    }

    private fun cleanName(value: String): String =
        value.trim()
            .replace(Regex("(?i)\\.(jpg|jpeg|png|webp)$"), "")
            .take(80)
            .ifBlank { "HallsForge Texture" }

    private fun cleanGroup(value: String): String =
        value.trim().replace(Regex("\\s+"), " ").take(60).ifBlank { "Unassigned" }

    private fun requireValidId(id: String) {
        require(idPattern.matches(id)) { "Invalid HallsForge texture identifier." }
    }

    private fun root(context: Context): File =
        File(context.applicationContext.filesDir, ROOT)

    private fun writeMetadata(directory: File, metadata: JSONObject) {
        val temporary = File(directory, "texture.json.part")
        val destination = File(directory, "texture.json")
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
            throw IllegalStateException("Could not save the texture details.", exception)
        }
    }
}

private val TextureInk = Color(0xFF000000)
private val TexturePanel = Color(0xFF151A20)
private val TextureInner = Color(0xFF0B1016)
private val TextureBright = Color(0xFFF0F6FC)
private val TextureMuted = Color(0xFFA0ACB8)
private val TextureLine = Color(0xFF2D3946)
private val TextureAccent = Color(0xFF77C8F2)

@Composable
internal fun HallsForgeTexturesScreen(
    textures: List<HallsForgeTexture>,
    loading: Boolean,
    error: String?,
    notice: String?,
    onImport: () -> Unit,
    onRefresh: () -> Unit,
    onBack: () -> Unit,
    onUpdateDetails: (HallsForgeTexture, String, String, String) -> Unit,
    onDelete: (HallsForgeTexture) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var selectedMap by remember { mutableStateOf("All maps") }
    var selectedGroup by remember { mutableStateOf("All groups") }
    var viewMode by remember { mutableStateOf("GROUPED") }
    var details by remember { mutableStateOf<HallsForgeTexture?>(null) }
    var editing by remember { mutableStateOf<HallsForgeTexture?>(null) }
    var deleting by remember { mutableStateOf<HallsForgeTexture?>(null) }

    val groups = remember(textures) {
        listOf("All groups") + textures.map { it.mapGroup }.distinct().sorted()
    }
    val filtered = remember(textures, query, selectedMap, selectedGroup) {
        textures.filter { texture ->
            (selectedMap == "All maps" || texture.mapType == selectedMap) &&
                (selectedGroup == "All groups" || texture.mapGroup == selectedGroup) &&
                (query.isBlank() || texture.name.contains(query, true) ||
                    texture.mapGroup.contains(query, true) || texture.mapType.contains(query, true))
        }
    }
    val grouped = remember(filtered) { filtered.groupBy { it.mapGroup }.toSortedMap() }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().height(34.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                Text("Texture library", color = TextureBright, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                Text(
                    textures.size.toString() + if (textures.size == 1) " stored texture" else " stored textures",
                    color = TextureMuted,
                    fontSize = 9.sp,
                )
            }
            Box(
                modifier = Modifier.size(34.dp).clip(RoundedCornerShape(10.dp))
                    .background(TextureInner)
                    .border(1.dp, TextureLine, RoundedCornerShape(10.dp))
                    .clickable(onClick = onImport),
                contentAlignment = Alignment.Center,
            ) {
                Text("+", color = TextureAccent, fontSize = 25.sp, fontWeight = FontWeight.Medium)
            }
        }

        Box(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                .background(TextureInner).border(1.dp, TextureLine, RoundedCornerShape(10.dp))
                .padding(horizontal = 12.dp, vertical = 11.dp),
        ) {
            BasicTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(color = TextureBright, fontSize = 12.sp),
                decorationBox = { inner ->
                    if (query.isBlank()) Text("Search textures or material groups", color = TextureMuted, fontSize = 11.sp)
                    inner()
                },
            )
        }
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            TextureFilterChip("All maps", selectedMap == "All maps") { selectedMap = "All maps" }
            HallsForgeTextureMapTypes.forEach { mapType ->
                TextureFilterChip(mapType, selectedMap == mapType) { selectedMap = mapType }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            groups.forEach { group ->
                TextureFilterChip(group, selectedGroup == group) { selectedGroup = group }
            }
        }

        Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            TextureFilterChip("GROUPED BY MATERIAL", viewMode == "GROUPED") { viewMode = "GROUPED" }
            TextureFilterChip("ALL MAPS", viewMode == "ALL") { viewMode = "ALL" }
        }

        if (error != null) {
            Column(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFF160D0D)).border(1.dp, Color(0xFF462222), RoundedCornerShape(10.dp))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Text("Texture library issue", color = Color(0xFFFF9A9A), fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                Text(error, color = TextureMuted, fontSize = 9.sp, lineHeight = 13.sp)
                TextureTextAction("Retry", onClick = onRefresh)
            }
        }
        notice?.let {
            Text(it, color = TextureAccent, fontSize = 9.sp, lineHeight = 13.sp)
        }

        LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(bottom = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (loading && textures.isEmpty()) {
                item { Text("Loading texture library…", color = TextureMuted, fontSize = 10.sp) }
            } else if (filtered.isEmpty()) {
                item {
                    Column(
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                            .background(TexturePanel).border(1.dp, TextureLine, RoundedCornerShape(13.dp))
                            .padding(horizontal = 16.dp, vertical = 22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(7.dp),
                    ) {
                        Text(
                            if (textures.isEmpty()) "Your texture library is ready." else "No matching textures.",
                            color = TextureBright,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Text(
                            if (textures.isEmpty()) "Import JPG, PNG or WebP images once, then organize them into reusable material map groups."
                            else "Change your search or map filters to see other textures.",
                            color = TextureMuted,
                            fontSize = 10.sp,
                            lineHeight = 15.sp,
                        )
                        if (textures.isEmpty()) TextureTextAction("IMPORT YOUR FIRST TEXTURE", onClick = onImport)
                    }
                }
            } else if (viewMode == "GROUPED") {
                grouped.forEach { (groupName, entries) ->
                    item(key = "group:" + groupName, span = { GridItemSpan(2) }) {
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(top = 5.dp, bottom = 1.dp),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(groupName.uppercase(Locale.ROOT), color = TextureBright, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
                            Text(entries.size.toString() + if (entries.size == 1) " MAP" else " MAPS",
                                color = TextureMuted, fontSize = 8.sp)
                        }
                    }
                    items(entries, key = { it.id }, span = { GridItemSpan(1) }) { texture ->
                        TextureCard(
                            texture = texture,
                            onPreview = { details = texture },
                            onOrganize = { editing = texture },
                            onDelete = { deleting = texture },
                        )
                    }
                }
            } else {
                items(filtered, key = { it.id }, span = { GridItemSpan(1) }) { texture ->
                    TextureCard(
                        texture = texture,
                        onPreview = { details = texture },
                        onOrganize = { editing = texture },
                        onDelete = { deleting = texture },
                    )
                }
            }
        }

        Text(
            "Uploaded textures stay in this library. Choose whether to include them from the generation page.",
            color = TextureMuted,
            fontSize = 8.sp,
            lineHeight = 11.sp,
        )
    }

    details?.let { texture ->
        TextureDetailsDialog(texture, onDismiss = { details = null }, onOrganize = {
            details = null
            editing = texture
        })
    }
    editing?.let { texture ->
        TextureOrganizeDialog(
            texture = texture,
            onDismiss = { editing = null },
            onSave = { name, group, mapType ->
                onUpdateDetails(texture, name, group, mapType)
                editing = null
            },
        )
    }
    deleting?.let { texture ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            containerColor = TexturePanel,
            title = { Text("Remove texture?", color = TextureBright) },
            text = { Text("Remove " + texture.name + " and its stored image from this device?", color = TextureMuted) },
            confirmButton = {
                TextButton(onClick = {
                    onDelete(texture)
                    deleting = null
                }) { Text("REMOVE", color = Color(0xFFFF9A9A)) }
            },
            dismissButton = {
                TextButton(onClick = { deleting = null }) { Text("CANCEL", color = TextureMuted) }
            },
        )
    }
}

@Composable
private fun TextureCard(
    texture: HallsForgeTexture,
    onPreview: () -> Unit,
    onOrganize: () -> Unit,
    onDelete: () -> Unit,
) {
    var menuExpanded by remember(texture.id) { mutableStateOf(false) }

    Column(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(TexturePanel).border(1.dp, TextureLine, RoundedCornerShape(12.dp))
            .padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            TextureImage(
                texture.file,
                Modifier.fillMaxWidth().aspectRatio(1.08f).clip(RoundedCornerShape(8.dp)),
            )
            Box(modifier = Modifier.align(Alignment.TopEnd).padding(4.dp)) {
                Box(
                    modifier = Modifier.size(30.dp).clip(RoundedCornerShape(8.dp))
                        .background(Color(0xCC08090B)).clickable { menuExpanded = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("⋮", color = TextureBright, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                }
                DropdownMenu(
                    expanded = menuExpanded,
                    onDismissRequest = { menuExpanded = false },
                    modifier = Modifier.background(TexturePanel),
                ) {
                    DropdownMenuItem(
                        text = { Text("Preview", color = TextureBright, fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onPreview() },
                    )
                    DropdownMenuItem(
                        text = { Text("Organize", color = TextureBright, fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onOrganize() },
                    )
                    DropdownMenuItem(
                        text = { Text("Remove", color = Color(0xFFFF9A9A), fontSize = 12.sp) },
                        onClick = { menuExpanded = false; onDelete() },
                    )
                }
            }
        }
        Text(
            texture.name,
            color = TextureBright,
            fontSize = 11.sp,
            fontWeight = FontWeight.Medium,
            maxLines = 2,
            lineHeight = 14.sp,
        )
        Text(
            texture.mapType.uppercase(Locale.ROOT),
            color = TextureAccent,
            fontSize = 7.sp,
            fontWeight = FontWeight.SemiBold,
            maxLines = 1,
        )
        Text(
            texture.widthPx.toString() + " × " + texture.heightPx + "  ·  " + formatTextureBytes(texture.sizeBytes),
            color = TextureMuted,
            fontSize = 7.sp,
            maxLines = 1,
        )
        val cloudLabel = when (texture.cloudStatus) {
            "SYNCED" -> "CLOUD SYNCED"
            "UPLOADING" -> "UPLOADING " + texture.uploadProgress + "%"
            "WAITING_NETWORK" -> "WAITING FOR NETWORK"
            "FAILED" -> "UPLOAD RETRYING"
            "SYNCING_CATALOGUE" -> "SAVING CATALOGUE"
            else -> "QUEUED FOR CLOUD"
        }
        Text(cloudLabel, color = if (texture.cloudStatus == "SYNCED") Color(0xFF63D6A5) else TextureAccent,
            fontSize = 7.sp, fontWeight = FontWeight.SemiBold)
        if (texture.cloudStatus == "UPLOADING") {
            Box(Modifier.fillMaxWidth().height(3.dp).clip(RoundedCornerShape(3.dp)).background(TextureLine)) {
                Box(Modifier.fillMaxWidth(texture.uploadProgress / 100f).height(3.dp).background(TextureAccent))
            }
        }
        texture.cloudError?.let { Text(it, color = Color(0xFFFF9A9A), fontSize = 7.sp, maxLines = 2) }
    }
}

@Composable
private fun TextureImage(file: File, modifier: Modifier, large: Boolean = false) {
    val bitmap by produceState<ImageBitmap?>(
        initialValue = null,
        key1 = file.absolutePath,
        key2 = file.length(),
    ) {
        value = withContext(Dispatchers.IO) {
            decodeTexturePreview(file, if (large) 768 else 256)
        }
    }
    Box(
        modifier = modifier.background(TextureInner).border(1.dp, TextureLine, RoundedCornerShape(8.dp)),
        contentAlignment = Alignment.Center,
    ) {
        if (bitmap != null) {
            Image(
                bitmap = bitmap!!,
                contentDescription = "Texture preview",
                modifier = Modifier.fillMaxSize(),
                contentScale = ContentScale.Crop,
            )
        } else {
            Text("2D", color = TextureMuted, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
        }
    }
}

private fun decodeTexturePreview(file: File, maximumSide: Int): ImageBitmap? {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    BitmapFactory.decodeFile(file.absolutePath, bounds)
    if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
    var sample = 1
    while (bounds.outWidth / sample > maximumSide || bounds.outHeight / sample > maximumSide) {
        sample *= 2
    }
    val options = BitmapFactory.Options().apply {
        inSampleSize = sample
        inPreferredConfig = Bitmap.Config.ARGB_8888
        inDither = true
    }
    return BitmapFactory.decodeFile(file.absolutePath, options)?.asImageBitmap()
}

@Composable
private fun TextureDetailsDialog(
    texture: HallsForgeTexture,
    onDismiss: () -> Unit,
    onOrganize: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = TexturePanel,
        title = { Text(texture.name, color = TextureBright, fontSize = 16.sp) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                TextureImage(
                    texture.file,
                    Modifier.fillMaxWidth().aspectRatio(1.45f).clip(RoundedCornerShape(10.dp)),
                    large = true,
                )
                Text(texture.mapType + "  ·  " + texture.mapGroup, color = TextureAccent, fontSize = 10.sp)
                Text(texture.widthPx.toString() + " × " + texture.heightPx + " pixels", color = TextureMuted, fontSize = 9.sp)
                Text(formatTextureBytes(texture.sizeBytes) + "  ·  " + texture.mimeType, color = TextureMuted, fontSize = 9.sp)
                Text(
                    "Imported " + SimpleDateFormat("dd MMM yyyy, HH:mm", Locale.getDefault()).format(Date(texture.createdAtMillis)),
                    color = TextureMuted,
                    fontSize = 9.sp,
                )
                Text(if (texture.enabledForUse) "Ready for Step 2" else "Disabled for Step 2",
                    color = TextureAccent, fontSize = 9.sp)
            }
        },
        confirmButton = {
            TextButton(onClick = onOrganize) { Text("ORGANIZE", color = TextureAccent) }
        },        dismissButton = {
            TextButton(onClick = onDismiss) { Text("CLOSE", color = TextureMuted) }
        },
    )
}

@Composable
private fun TextureOrganizeDialog(
    texture: HallsForgeTexture,
    onDismiss: () -> Unit,
    onSave: (String, String, String) -> Unit,
) {
    var name by remember(texture.id) { mutableStateOf(texture.name) }
    var group by remember(texture.id) { mutableStateOf(texture.mapGroup) }
    var mapType by remember(texture.id) { mutableStateOf(texture.mapType) }

    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = TexturePanel,
        title = { Text("Organize texture", color = TextureBright) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(9.dp)) {
                Text("Texture name", color = TextureMuted, fontSize = 9.sp)
                TextureTextInput(name, { name = it }, "Texture name")
                Text("Material group", color = TextureMuted, fontSize = 9.sp)
                TextureTextInput(group, { group = it }, "e.g. Oak Wood")
                Text("Map role", color = TextureMuted, fontSize = 9.sp)
                Row(
                    modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                ) {
                    HallsForgeTextureMapTypes.forEach { option ->
                        TextureFilterChip(option, mapType == option) { mapType = option }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = { onSave(name, group, mapType) }) {
                Text("SAVE", color = TextureAccent)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("CANCEL", color = TextureMuted) }
        },
    )
}

@Composable
private fun TextureTextInput(value: String, onValueChange: (String) -> Unit, placeholder: String) {
    Box(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(8.dp))
            .background(TextureInner).border(1.dp, TextureLine, RoundedCornerShape(8.dp))
            .padding(horizontal = 10.dp, vertical = 9.dp),
    ) {
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            textStyle = androidx.compose.ui.text.TextStyle(color = TextureBright, fontSize = 11.sp),
            decorationBox = { inner ->
                if (value.isBlank()) Text(placeholder, color = TextureMuted, fontSize = 10.sp)
                inner()
            },
        )
    }
}

@Composable
private fun TextureFilterChip(label: String, selected: Boolean, onClick: () -> Unit) {
    Box(
        modifier = Modifier.clip(RoundedCornerShape(18.dp))
            .background(if (selected) TextureAccent else TexturePanel)
            .border(1.dp, if (selected) TextureAccent else TextureLine, RoundedCornerShape(18.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 9.dp, vertical = 6.dp),
    ) {
        Text(
            label,
            color = if (selected) TextureInk else TextureMuted,
            fontSize = 8.sp,
            fontWeight = FontWeight.Medium,
            maxLines = 1,
        )
    }
}

@Composable
private fun TextureAction(
    label: String,
    modifier: Modifier = Modifier,
    danger: Boolean = false,
    onClick: () -> Unit,
) {
    Box(
        modifier = modifier.clip(RoundedCornerShape(7.dp))
            .background(if (danger) Color(0xFF1A1011) else TextureInner)
            .border(1.dp, if (danger) Color(0xFF49272B) else TextureLine, RoundedCornerShape(7.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 3.dp, vertical = 8.dp),
        contentAlignment = Alignment.Center,
    ) {
        Text(label, color = if (danger) Color(0xFFFF9A9A) else TextureAccent, fontSize = 7.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun TextureTextAction(
    label: String,
    block: Boolean = false,
    enabled: Boolean = true,
    onClick: () -> Unit,
) {
    Box(
        modifier = Modifier.fillMaxWidthIf(block)
            .clip(RoundedCornerShape(9.dp))
            .background(if (block) TexturePanel else Color.Transparent)
            .border(if (block) 1.dp else 0.dp, if (block) TextureLine else Color.Transparent, RoundedCornerShape(9.dp))
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = if (block) 12.dp else 4.dp, vertical = if (block) 11.dp else 5.dp),
        contentAlignment = if (block) Alignment.Center else Alignment.Center,
    ) {
        Text(label, color = if (enabled) TextureBright else TextureMuted, fontSize = if (block) 10.sp else 9.sp, fontWeight = FontWeight.SemiBold)
    }
}

private fun Modifier.fillMaxWidthIf(enabled: Boolean): Modifier =
    if (enabled) this.fillMaxWidth() else this
private fun formatTextureBytes(bytes: Long): String = when {
    bytes >= 1024L * 1024L -> String.format(Locale.ROOT, "%.2f MB", bytes / (1024.0 * 1024.0))
    bytes >= 1024L -> String.format(Locale.ROOT, "%.1f KB", bytes / 1024.0)
    else -> bytes.toString() + " B"
}