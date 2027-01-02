package com.hallsforge.app

import android.widget.Toast

import android.Manifest
import android.content.ContentUris
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.provider.MediaStore
import android.util.Size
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
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.AlertDialog
import androidx.compose.ui.platform.LocalContext
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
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
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.nio.file.AtomicMoveNotSupportedException
import java.nio.file.Files
import java.nio.file.StandardCopyOption
import java.security.MessageDigest
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.UUID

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
    val folderName: String,
    val mapType: String,
    val enabledForUse: Boolean,
    val cloudStatus: String = "PENDING",
    val uploadProgress: Int = 0,
    val cloudError: String? = null,
    val imageKitFileId: String? = null,
    val imageKitUrl: String? = null,
)

internal object HallsForgeTextureCloudClient {
    fun list(baseUrl: String): Pair<List<HallsForgeTexture>, List<String>> {
        val root = baseUrl.trim().trimEnd('/')
        val parsed = java.net.URL(root)
        val localHttp = parsed.protocol == "http" && parsed.host in setOf("localhost", "127.0.0.1", "10.0.2.2")
        require(parsed.protocol == "https" || localHttp) { "HallsForge gateway must use HTTPS." }
        val connection = (java.net.URL(root + "/v1/textures/catalogue").openConnection() as java.net.HttpURLConnection).apply {
            requestMethod = "GET"; connectTimeout = 15000; readTimeout = 25000
            setRequestProperty("Accept", "application/json")
            setRequestProperty("User-Agent", "HallsForge-Android")
        }
        try {
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(body).optString("detail") }.getOrNull().orEmpty()
                throw IllegalStateException(detail.ifBlank { "Texture Library request failed ($code)." })
            }
            val records = JSONObject(body).optJSONArray("textures") ?: org.json.JSONArray()
            val textures = buildList {
                for (index in 0 until records.length()) {
                    val item = records.optJSONObject(index) ?: continue
                    val id = item.optString("id"); val url = item.optString("url")
                    val folder = item.optString("folder_name").uppercase(Locale.ROOT)
                    val name = item.optString("name")
                    if (!id.matches(Regex("^[a-f0-9]{32}$")) || name.isBlank() || !url.startsWith("https://") || !url.contains("ik.imagekit.io/") || folder.isBlank()) continue
                    val timestamp = runCatching { java.time.Instant.parse(item.optString("updated_at")).toEpochMilli() }.getOrDefault(0L)
                    add(HallsForgeTexture(id, name, File(""), item.optString("mime_type", "image/jpeg"), item.optLong("size_bytes"), item.optInt("width_px"), item.optInt("height_px"), timestamp, item.optString("sha256"), folder, item.optString("map_type", "Albedo/Base Color"), item.optBoolean("enabled_for_use", true), "SYNCED", imageKitFileId = item.optString("file_id").takeIf { it.isNotBlank() }, imageKitUrl = url))
                }
            }.sortedWith(compareBy<HallsForgeTexture> { it.folderName }.thenBy { it.name.lowercase(Locale.ROOT) })
            val folders = (0 until records.length()).mapNotNull { records.optJSONObject(it)?.optString("folder_name")?.takeIf { it.isNotBlank() } }.map { it.uppercase(Locale.ROOT) }.distinct().sorted()
            return textures to folders
        } finally { connection.disconnect() }
    }
}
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
    private const val FOLDERS_FILE = "folders.json"

    fun listFolders(context: Context): List<String> {
        val storageRoot = root(context)
        if (!storageRoot.exists()) return emptyList()
        val saved = runCatching {
            val file = File(storageRoot, FOLDERS_FILE)
            if (!file.isFile) emptyList() else {
                val array = org.json.JSONArray(file.readText(Charsets.UTF_8))
                (0 until array.length()).mapNotNull { index ->
                    array.optString(index).takeIf { it.isNotBlank() }
                }
            }
        }.getOrDefault(emptyList())
        val discovered = list(context).map { it.folderName }
        return (saved + discovered).map { cleanFolderName(it) }
            .distinctBy { it.lowercase(Locale.ROOT) }.sorted()
    }

    fun createFolder(context: Context, value: String): String {
        val name = cleanFolderName(value)
        val current = listFolders(context)
        require(current.none { it.equals(name, ignoreCase = true) }) {
            "A folder named $name already exists."
        }
        val storageRoot = root(context)
        if (!storageRoot.exists() && !storageRoot.mkdirs()) {
            throw IllegalStateException("Could not create the texture library storage.")
        }
        val destination = File(storageRoot, FOLDERS_FILE)
        val temporary = File(storageRoot, FOLDERS_FILE + ".part")
        val updated = (current + name).distinctBy { it.lowercase(Locale.ROOT) }.sorted()
        FileOutputStream(temporary).use { output ->
            output.write(org.json.JSONArray(updated).toString().toByteArray(Charsets.UTF_8))
            output.fd.sync()
        }
        try {
            try {
                Files.move(temporary.toPath(), destination.toPath(), StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING)
            } catch (_: AtomicMoveNotSupportedException) {
                Files.move(temporary.toPath(), destination.toPath(), StandardCopyOption.REPLACE_EXISTING)
            }
        } catch (exception: Exception) {
            temporary.delete()
            throw IllegalStateException("Could not save the texture folder.", exception)
        }
        return name
    }

    private fun cleanFolderName(value: String): String {
        val normalized = value.trim().replace(Regex("\\s+"), "_").uppercase(Locale.ROOT)
        require(normalized.isNotBlank()) { "Enter a folder name." }
        require(normalized.length <= 60) { "Folder names must be 60 characters or fewer." }
        require(Regex("^[A-Z0-9][A-Z0-9_-]*$").matches(normalized)) {
            "Use letters, numbers, underscores or hyphens in folder names."
        }
        return normalized
    }

    fun list(context: Context): List<HallsForgeTexture> {
        val root = root(context)
        return root.listFiles()?.asSequence()
            ?.mapNotNull { directory -> runCatching { readTexture(directory) }.getOrNull() }
            ?.sortedWith(compareByDescending<HallsForgeTexture> { it.createdAtMillis }.thenBy { it.name.lowercase(Locale.ROOT) })
            ?.toList()
            ?: emptyList()
    }

    fun importTexture(context: Context, uri: Uri, folderName: String): HallsForgeTextureImportResult {
        val assignedFolder = cleanFolderName(folderName)
        require(listFolders(context).any { it.equals(assignedFolder, ignoreCase = true) }) {
            "Create or select a texture folder before importing images."
        }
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

            val duplicate = list(context).firstOrNull {
                it.sha256 == hash && it.folderName.equals(assignedFolder, ignoreCase = true)
            }
            if (duplicate != null) {
                directory.deleteRecursively()
                return HallsForgeTextureImportResult(duplicate, true)
            }

            val originalName = displayName(context, uri)
            val cleanName = cleanName(originalName)
            val mapType = inferMapType(cleanName)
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
                .put("folder_name", assignedFolder)
                .put("map_group", assignedFolder)
                .put("map_type", mapType)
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
        // Deletion wins over an upload worker's late progress/status writes.
        val deleting = metadata.optString("cloud_status") == "DELETING" && status != "DELETING"
        if (!deleting) {
            metadata.put("cloud_status", status)
            metadata.put("upload_progress", progress.coerceIn(0, 100))
            if (error.isNullOrBlank()) metadata.remove("cloud_error") else metadata.put("cloud_error", error.take(500))
        }
        if (!fileId.isNullOrBlank()) metadata.put("imagekit_file_id", fileId)
        if (!url.isNullOrBlank()) metadata.put("imagekit_url", url)
        writeMetadata(File(root(context), id), metadata)
    }

    fun setEnabled(context: Context, id: String, enabled: Boolean): HallsForgeTexture {
        val metadata = metadataFor(context, id)
        metadata.put("enabled_for_use", enabled)
        markCloudMetadataDirty(metadata)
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

    private fun markCloudMetadataDirty(metadata: JSONObject) {
        if (metadata.optString("imagekit_file_id").isNotBlank()) {
            metadata.put("cloud_status", "PENDING")
            metadata.put("upload_progress", 0)
            metadata.remove("cloud_error")
        }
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
            folderName = cleanFolderName(metadata.optString("folder_name", metadata.optString("map_group", "UNASSIGNED"))),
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
     * Infer the PBR role from keywords anywhere in the filename.
     * Matching is case-insensitive and ignores separators, so names such as
     * 1hDisplacement, Displacement01 and Vdisplacement9 are all recognized.
     */
    private fun inferMapType(name: String): String {
        val stem = name.replace(Regex("(?i)\\.(jpg|jpeg|png|webp)$"), "")
        val compact = stem.lowercase(Locale.ROOT).replace(Regex("[^a-z0-9]"), "")
        val rules = listOf(
            "Normal" to listOf("normal"),
            "Displacement" to listOf("displacement", "height"),
            "Albedo/Base Color" to listOf("albedo", "basecolor", "diffuse", "color", "colour"),
            "Metallic" to listOf("metallic", "metalness", "metal"),
            "Roughness" to listOf("roughness", "rough"),
            "Ambient Occlusion/AO" to listOf("ambientocclusion", "occlusion"),
        )
        rules.firstOrNull { (_, keywords) -> keywords.any(compact::contains) }?.let {
            return it.first
        }

        // Treat AO as an abbreviation when separated by punctuation or digits,
        // without matching unrelated words that merely contain the letters "ao".
        val aoPattern = Regex("(^|[^a-z])ao([^a-z]|$)", RegexOption.IGNORE_CASE)
        return if (aoPattern.containsMatchIn(stem)) {
            "Ambient Occlusion/AO"
        } else {
            "Albedo/Base Color"
        }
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
    folders: List<String>,
    loading: Boolean,
    error: String?,
    notice: String?,
    onImport: (String, List<Uri>) -> Unit,
    onCreateFolder: (String) -> Unit,
    onRefresh: () -> Unit,
    onBack: () -> Unit,
    onRetryUpload: (HallsForgeTexture) -> Unit,
    onDelete: (HallsForgeTexture) -> Unit,
) {
    var openFolder by remember { mutableStateOf<String?>(null) }
    var query by remember { mutableStateOf("") }
    var selectedMap by remember { mutableStateOf("All maps") }
    var showCreateFolder by remember { mutableStateOf(false) }
    var newFolderName by remember { mutableStateOf("") }
    var folderNameError by remember { mutableStateOf<String?>(null) }
    var details by remember { mutableStateOf<HallsForgeTexture?>(null) }
    var deleting by remember { mutableStateOf<HallsForgeTexture?>(null) }
    var filePickerFolder by remember { mutableStateOf<String?>(null) }
    val toastContext = LocalContext.current

    LaunchedEffect(folderNameError) {
        folderNameError?.let { Toast.makeText(toastContext, it, Toast.LENGTH_SHORT).show() }
    }

    val folderTextures = remember(textures, openFolder) {
        textures.filter { openFolder != null && it.folderName.equals(openFolder, ignoreCase = true) }
    }
    val visibleTextures = remember(folderTextures, query, selectedMap) {
        folderTextures.filter { texture ->
            (selectedMap == "All maps" || texture.mapType == selectedMap) &&
                (query.isBlank() || texture.name.contains(query, true) ||
                    texture.mapType.contains(query, true))
        }
    }
    val visibleFolders = remember(folders, query) {
        folders.filter { query.isBlank() || it.contains(query, true) }
    }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().height(48.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp), modifier = Modifier.weight(1f)) {
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    if (openFolder == null) {
                        Text("‹", color = TextureAccent, fontSize = 22.sp,
                            modifier = Modifier.clickable(onClick = onBack).padding(end = 2.dp))
                        Text("Texture library", color = TextureBright, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                    } else {
                        Text("‹ FOLDERS", color = TextureAccent, fontSize = 10.sp, fontWeight = FontWeight.SemiBold,
                            modifier = Modifier.clickable {
                                openFolder = null
                                query = ""
                                selectedMap = "All maps"
                            }.padding(end = 4.dp))
                        Text(openFolder ?: "", color = TextureBright, fontSize = 16.sp,
                            fontWeight = FontWeight.Medium, maxLines = 1)
                    }
                }
                if (openFolder == null) {
                    Text(folders.size.toString() + if (folders.size == 1) " folder" else " folders",
                        color = TextureMuted, fontSize = 9.sp)
                } else {
                    Text(
                        folderTextures.size.toString() + (if (folderTextures.size == 1) " texture" else " textures") +
                            "  ·  " + folderTextures.count { it.cloudStatus == "SYNCED" } + " synced",
                        color = TextureMuted,
                        fontSize = 9.sp,
                    )
                }
            }
            Box(
                modifier = Modifier.size(38.dp).clip(RoundedCornerShape(10.dp))
                    .background(TextureInner)
                    .border(1.dp, TextureLine, RoundedCornerShape(10.dp))
                    .clickable {
                        val folder = openFolder
                        if (folder == null) {
                            newFolderName = ""
                            folderNameError = null
                            showCreateFolder = true
                        } else {
                            filePickerFolder = folder
                        }
                    },
                contentAlignment = Alignment.Center,
            ) {
                Text("+", color = TextureAccent, fontSize = 26.sp, fontWeight = FontWeight.Medium)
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
                    if (query.isBlank()) Text(
                        if (openFolder == null) "Search folders" else "Search textures in " + openFolder,
                        color = TextureMuted, fontSize = 11.sp
                    )
                    inner()
                },
            )
        }

        if (openFolder != null) {
            Row(
                modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                TextureFilterChip("All maps", selectedMap == "All maps") { selectedMap = "All maps" }
                HallsForgeTextureMapTypes.forEach { mapType ->
                    TextureFilterChip(mapType, selectedMap == mapType) { selectedMap = mapType }
                }
            }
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
        notice?.let { Text(it, color = TextureAccent, fontSize = 9.sp, lineHeight = 13.sp) }

        LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(bottom = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (openFolder == null) {
                if (loading && folders.isEmpty()) {
                    item(span = { GridItemSpan(2) }) {
                        Text("Loading texture folders…", color = TextureMuted, fontSize = 10.sp)
                    }
                } else if (visibleFolders.isEmpty()) {
                    item(span = { GridItemSpan(2) }) {
                        Column(
                            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                                .background(TexturePanel).border(1.dp, TextureLine, RoundedCornerShape(13.dp))
                                .padding(horizontal = 16.dp, vertical = 24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Text("Your texture library is ready.", color = TextureBright, fontSize = 14.sp,
                                fontWeight = FontWeight.Medium)
                            Text("Create a group folder first. Then open it to upload JPG, PNG or WebP textures.",
                                color = TextureMuted, fontSize = 10.sp, lineHeight = 15.sp)
                            TextureTextAction("CREATE GROUP FOLDER", onClick = {
                                newFolderName = ""
                                folderNameError = null
                                showCreateFolder = true
                            }, block = true)
                        }
                    }
                } else {
                    items(visibleFolders, key = { "folder:" + it }) { folder ->
                        val entries = textures.filter { it.folderName.equals(folder, ignoreCase = true) }
                        TextureFolderCard(
                            folder = folder,
                            textureCount = entries.size,
                            syncedCount = entries.count { it.cloudStatus == "SYNCED" },
                            onClick = {
                                openFolder = folder
                                query = ""
                                selectedMap = "All maps"
                            },
                        )
                    }
                }
            } else {
                if (loading && folderTextures.isEmpty()) {
                    item(span = { GridItemSpan(2) }) {
                        Text("Loading textures…", color = TextureMuted, fontSize = 10.sp)
                    }
                } else if (visibleTextures.isEmpty()) {
                    item(span = { GridItemSpan(2) }) {
                        Column(
                            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                                .background(TexturePanel).border(1.dp, TextureLine, RoundedCornerShape(13.dp))
                                .padding(horizontal = 16.dp, vertical = 24.dp),
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.spacedBy(8.dp),
                        ) {
                            Text("This folder is empty.", color = TextureBright, fontSize = 14.sp,
                                fontWeight = FontWeight.Medium)
                            Text("Upload JPG, PNG or WebP images here. Every image uploaded here automatically belongs to this folder.",
                                color = TextureMuted, fontSize = 10.sp, lineHeight = 15.sp)
                            TextureTextAction("UPLOAD TEXTURES", onClick = { filePickerFolder = openFolder }, block = true)
                        }
                    }
                } else {
                    items(visibleTextures, key = { it.id }) { texture ->
                        TextureCard(
                            texture = texture,
                            onPreview = { details = texture },
                            onDelete = { deleting = texture },
                            onRetryUpload = { onRetryUpload(texture) },
                        )
                    }
                }
            }
        }

        Text(
            if (openFolder == null) "Folders keep their own textures together in ImageKit."
            else "Textures uploaded here are stored in ImageKit under HallsForge / Textures / " + openFolder + ".",
            color = TextureMuted, fontSize = 8.sp, lineHeight = 11.sp,
        )
    }

    if (showCreateFolder) {
        AlertDialog(
            onDismissRequest = { showCreateFolder = false },
            containerColor = TexturePanel,
            title = { Text("Create group folder", color = TextureBright) },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Folder name", color = TextureMuted, fontSize = 9.sp)
                    TextureTextInput(
                        value = newFolderName,
                        onValueChange = {
                            newFolderName = it.uppercase(Locale.ROOT).replace(Regex("\\s+"), "_").take(60)
                            folderNameError = null
                        },
                        placeholder = "e.g. WOOD TEXTURES",
                    )
                    Text("Names are saved in uppercase. Spaces become underscores. Duplicate folder names are not allowed.",
                        color = TextureMuted, fontSize = 9.sp, lineHeight = 13.sp)
                    folderNameError?.let { Text(it, color = Color(0xFFFF9A9A), fontSize = 9.sp) }
                }
            },
            confirmButton = {
                TextButton(onClick = {
                    val normalized = newFolderName.trim().replace(Regex("\\s+"), "_").uppercase(Locale.ROOT)
                    when {
                        normalized.isBlank() -> folderNameError = "Enter a folder name."
                        folders.any { it.equals(normalized, ignoreCase = true) } ->
                            folderNameError = "A folder named " + normalized + " already exists."
                        !Regex("^[A-Z0-9][A-Z0-9_-]*$").matches(normalized) ->
                            folderNameError = "Use letters, numbers, underscores or hyphens."
                        else -> {
                            onCreateFolder(normalized)
                            showCreateFolder = false
                            newFolderName = ""
                        }
                    }
                }) { Text("CREATE", color = TextureAccent) }
            },
            dismissButton = {
                TextButton(onClick = { showCreateFolder = false }) { Text("CANCEL", color = TextureMuted) }
            },
        )
    }

    filePickerFolder?.let { folder ->
        TextureSourceFilePickerDialog(
            folderName = folder,
            onDismiss = { filePickerFolder = null },
            onImport = { selected ->
                filePickerFolder = null
                onImport(folder, selected)
            },
        )
    }

    details?.let { texture -> TextureDetailsDialog(texture, onDismiss = { details = null }) }
    deleting?.let { texture ->
        AlertDialog(
            onDismissRequest = { deleting = null },
            containerColor = TexturePanel,
            title = { Text("Remove texture?", color = TextureBright) },
            text = { Text("Permanently delete " + texture.name + " from this device and its uploaded ImageKit copy? If cloud deletion fails, the local copy will be kept.", color = TextureMuted) },
            confirmButton = {
                TextButton(onClick = { onDelete(texture); deleting = null }) {
                    Text("REMOVE", color = Color(0xFFFF9A9A))
                }
            },
            dismissButton = {
                TextButton(onClick = { deleting = null }) { Text("CANCEL", color = TextureMuted) }
            },
        )
    }
}

@Composable
private fun TextureFolderCard(
    folder: String,
    textureCount: Int,
    syncedCount: Int,
    onClick: () -> Unit,
) {
    Column(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(TexturePanel).border(1.dp, TextureLine, RoundedCornerShape(12.dp))
            .clickable(onClick = onClick).padding(13.dp),
        verticalArrangement = Arrangement.spacedBy(9.dp),
    ) {
        Box(
            modifier = Modifier.fillMaxWidth().height(82.dp).clip(RoundedCornerShape(9.dp))
                .background(TextureInner).border(1.dp, TextureLine, RoundedCornerShape(9.dp)),
            contentAlignment = Alignment.Center,
        ) {
            Text(folder.trim().firstOrNull()?.uppercaseChar()?.toString() ?: "?", color = TextureAccent, fontSize = 42.sp, fontWeight = FontWeight.SemiBold)
        }
        Text(folder, color = TextureBright, fontSize = 11.sp, fontWeight = FontWeight.SemiBold, maxLines = 2)
        Text("$textureCount " + if (textureCount == 1) "TEXTURE" else "TEXTURES",
            color = TextureMuted, fontSize = 8.sp)
        Text("$syncedCount SYNCED", color = if (syncedCount == textureCount && textureCount > 0)
            Color(0xFF63D6A5) else TextureAccent, fontSize = 7.sp, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun TextureCard(
    texture: HallsForgeTexture,
    onPreview: () -> Unit,
    onDelete: () -> Unit,
    onRetryUpload: () -> Unit,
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
                texture,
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
                    if (texture.cloudStatus == "DELETING") {
                        DropdownMenuItem(
                            text = { Text("Retry cloud deletion", color = TextureAccent, fontSize = 12.sp) },
                            onClick = { menuExpanded = false; onRetryUpload() },
                        )
                    } else if (texture.cloudStatus != "SYNCED") {
                        DropdownMenuItem(
                            text = { Text("Retry cloud upload", color = TextureAccent, fontSize = 12.sp) },
                            onClick = { menuExpanded = false; onRetryUpload() },
                        )
                    }
                    DropdownMenuItem(
                        text = { Text("Remove", color = Color(0xFFFF9A9A), fontSize = 12.sp) },
                        enabled = texture.cloudStatus != "DELETING",
                        onClick = { menuExpanded = false; onDelete() },
                    )
                }
            }
        }
        Text(texture.name, color = TextureBright, fontSize = 11.sp, fontWeight = FontWeight.Medium,
            maxLines = 2, lineHeight = 14.sp)
        Text(texture.mapType.uppercase(Locale.ROOT), color = TextureAccent, fontSize = 7.sp,
            fontWeight = FontWeight.SemiBold, maxLines = 1)
        Text(texture.widthPx.toString() + " × " + texture.heightPx + "  ·  " + formatTextureBytes(texture.sizeBytes),
            color = TextureMuted, fontSize = 7.sp, maxLines = 1)
        val cloudLabel = when (texture.cloudStatus) {
            "SYNCED" -> "CLOUD SYNCED"
            "DELETING" -> "DELETING FROM IMAGEKIT"
            "UPLOADING" -> "UPLOADING " + texture.uploadProgress + "%"
            "WAITING_NETWORK" -> "WAITING FOR NETWORK"
            "FAILED" -> "UPLOAD FAILED"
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
private fun TextureImage(texture: HallsForgeTexture, modifier: Modifier, large: Boolean = false) {
    val bitmap by produceState<ImageBitmap?>(
        initialValue = null,
        key1 = texture.id,
        key2 = texture.imageKitUrl,
    ) {
        value = withContext(Dispatchers.IO) {
            if (!texture.imageKitUrl.isNullOrBlank()) decodeRemoteTexturePreview(texture.imageKitUrl!!, if (large) 768 else 256) else decodeTexturePreview(texture.file, if (large) 768 else 256)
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

private fun decodeRemoteTexturePreview(imageUrl: String, maximumSide: Int): ImageBitmap? {
    val parsed = runCatching { java.net.URL(imageUrl) }.getOrNull() ?: return null
    if (parsed.protocol != "https" || !parsed.host.endsWith("imagekit.io")) return null
    val connection = (parsed.openConnection() as java.net.HttpURLConnection).apply { connectTimeout = 12000; readTimeout = 20000; instanceFollowRedirects = true }
    return try {
        if (connection.responseCode !in 200..299) return null
        val bytes = connection.inputStream.use { it.readBytes() }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null
        var sample = 1
        while (bounds.outWidth / sample > maximumSide || bounds.outHeight / sample > maximumSide) sample *= 2
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample; inPreferredConfig = Bitmap.Config.ARGB_8888; inDither = true })?.asImageBitmap()
    } catch (_: Exception) { null } finally { connection.disconnect() }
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
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = TexturePanel,
        title = { Text(texture.name, color = TextureBright, fontSize = 16.sp) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                TextureImage(
                    texture,
                    Modifier.fillMaxWidth().aspectRatio(1.45f).clip(RoundedCornerShape(10.dp)),
                    large = true,
                )
                Text(texture.folderName + "  ·  " + texture.mapType, color = TextureAccent, fontSize = 10.sp)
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
            TextButton(onClick = onDismiss) { Text("CLOSE", color = TextureMuted) }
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

private data class TextureSourceImage(
    val uri: Uri,
    val name: String,
    val sizeBytes: Long,
    val folderPath: String,
    val dateAdded: Long,
)

private fun textureImageReadPermissions(): Array<String> = when {
    Build.VERSION.SDK_INT >= 34 -> arrayOf(
        Manifest.permission.READ_MEDIA_IMAGES,
        Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED,
    )
    Build.VERSION.SDK_INT >= 33 -> arrayOf(Manifest.permission.READ_MEDIA_IMAGES)
    else -> arrayOf(Manifest.permission.READ_EXTERNAL_STORAGE)
}

private fun hasTextureImageAccess(context: Context): Boolean = when {
    Build.VERSION.SDK_INT >= 34 ->
        context.checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) == PackageManager.PERMISSION_GRANTED ||
            context.checkSelfPermission(Manifest.permission.READ_MEDIA_VISUAL_USER_SELECTED) == PackageManager.PERMISSION_GRANTED
    Build.VERSION.SDK_INT >= 33 ->
        context.checkSelfPermission(Manifest.permission.READ_MEDIA_IMAGES) == PackageManager.PERMISSION_GRANTED
    else -> context.checkSelfPermission(Manifest.permission.READ_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED
}

private suspend fun queryTextureSourceImages(context: Context): List<TextureSourceImage> =
    withContext(Dispatchers.IO) {
        val collection = MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        val projection = arrayOf(
            MediaStore.Images.Media._ID,
            MediaStore.Images.Media.DISPLAY_NAME,
            MediaStore.Images.Media.SIZE,
            MediaStore.Images.Media.MIME_TYPE,
            MediaStore.Images.Media.RELATIVE_PATH,
            MediaStore.Images.Media.DATE_ADDED,
        )
        val selection = "${MediaStore.Images.Media.MIME_TYPE} IN (?, ?, ?)"
        val args = arrayOf("image/jpeg", "image/png", "image/webp")
        val results = mutableListOf<TextureSourceImage>()
        context.contentResolver.query(
            collection, projection, selection, args,
            "${MediaStore.Images.Media.DATE_ADDED} DESC",
        )?.use { cursor ->
            val idColumn = cursor.getColumnIndexOrThrow(MediaStore.Images.Media._ID)
            val nameColumn = cursor.getColumnIndexOrThrow(MediaStore.Images.Media.DISPLAY_NAME)
            val sizeColumn = cursor.getColumnIndexOrThrow(MediaStore.Images.Media.SIZE)
            val pathColumn = cursor.getColumnIndex(MediaStore.Images.Media.RELATIVE_PATH)
            val dateColumn = cursor.getColumnIndexOrThrow(MediaStore.Images.Media.DATE_ADDED)
            while (cursor.moveToNext()) {
                val id = cursor.getLong(idColumn)
                results += TextureSourceImage(
                    uri = ContentUris.withAppendedId(collection, id),
                    name = cursor.getString(nameColumn) ?: "Texture image",
                    sizeBytes = cursor.getLong(sizeColumn),
                    folderPath = if (pathColumn >= 0) cursor.getString(pathColumn).orEmpty().trimEnd('/') else "Device images",
                    dateAdded = cursor.getLong(dateColumn),
                )
            }
        }
        results
    }

@Composable
private fun TextureSourceFilePickerDialog(
    folderName: String,
    onDismiss: () -> Unit,
    onImport: (List<Uri>) -> Unit,
) {
    val context = LocalContext.current
    var hasAccess by remember { mutableStateOf(hasTextureImageAccess(context)) }
    var images by remember { mutableStateOf<List<TextureSourceImage>>(emptyList()) }
    var loading by remember { mutableStateOf(false) }
    var loadError by remember { mutableStateOf<String?>(null) }
    var search by remember { mutableStateOf("") }
    var location by remember { mutableStateOf("All folders") }
    var locationMenu by remember { mutableStateOf(false) }
    var selected by remember { mutableStateOf<Set<Uri>>(emptySet()) }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestMultiplePermissions(),
    ) { grants ->
        hasAccess = grants.values.any { it } || hasTextureImageAccess(context)
    }

    LaunchedEffect(Unit) {
        if (!hasAccess) permissionLauncher.launch(textureImageReadPermissions())
    }
    LaunchedEffect(hasAccess) {
        if (hasAccess) {
            loading = true
            loadError = null
            try {
                images = queryTextureSourceImages(context)
            } catch (exception: Exception) {
                loadError = exception.message ?: "Could not read images on this device."
            } finally {
                loading = false
            }
        }
    }

    val locations = remember(images) {
        listOf("All folders") + images.map { it.folderPath.ifBlank { "Device images" } }
            .distinct().sorted()
    }
    val visible = remember(images, search, location) {
        images.filter { image ->
            (location == "All folders" || image.folderPath.ifBlank { "Device images" } == location) &&
                (search.isBlank() || image.name.contains(search, ignoreCase = true))
        }
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Column(
            modifier = Modifier.fillMaxSize().background(TexturePanel).padding(horizontal = 14.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text("Choose textures", color = TextureBright, fontSize = 19.sp, fontWeight = FontWeight.SemiBold)
                    Text("HALLSFORGE FILE PICKER  ·  $folderName", color = TextureAccent, fontSize = 9.sp)
                }
                TextButton(onClick = onDismiss) { Text("CLOSE", color = TextureMuted) }
            }
            Column(
                modifier = Modifier.fillMaxWidth().weight(1f),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                if (!hasAccess) {
                    Column(
                        modifier = Modifier.fillMaxWidth().weight(1f),
                        verticalArrangement = Arrangement.Center,
                        horizontalAlignment = Alignment.CenterHorizontally,
                    ) {
                        Text("Allow image access", color = TextureBright, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        Text(
                            "HallsForge needs permission to show your JPG, PNG and WebP files in its own picker. Android will only show a permission prompt, not the device gallery.",
                            color = TextureMuted, fontSize = 9.sp, lineHeight = 14.sp,
                        )
                        TextureTextAction("GRANT IMAGE ACCESS", block = true) {
                            permissionLauncher.launch(textureImageReadPermissions())
                        }
                    }
                } else {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(6.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Box(
                            modifier = Modifier.weight(1f).clip(RoundedCornerShape(8.dp))
                                .background(TextureInner).border(1.dp, TextureLine, RoundedCornerShape(8.dp))
                                .padding(horizontal = 9.dp, vertical = 9.dp),
                        ) {
                            BasicTextField(
                                value = search,
                                onValueChange = { search = it },
                                modifier = Modifier.fillMaxWidth(),
                                singleLine = true,
                                textStyle = androidx.compose.ui.text.TextStyle(color = TextureBright, fontSize = 10.sp),
                                decorationBox = { inner ->
                                    if (search.isBlank()) Text("Search image files", color = TextureMuted, fontSize = 9.sp)
                                    inner()
                                },
                            )
                        }
                        Box {
                            TextureFilterChip(if (location == "All folders") "FOLDERS" else location.substringAfterLast('/').take(12),
                                location != "All folders") { locationMenu = true }
                            DropdownMenu(
                                expanded = locationMenu,
                                onDismissRequest = { locationMenu = false },
                                modifier = Modifier.background(TexturePanel),
                            ) {
                                locations.forEach { path ->
                                    DropdownMenuItem(
                                        text = { Text(if (path == "All folders") path else path.substringAfterLast('/'), color = TextureBright, fontSize = 10.sp) },
                                        onClick = { location = path; locationMenu = false },
                                    )
                                }
                            }
                        }
                    }
                    Text(
                        if (selected.isEmpty()) "${visible.size} image files available"
                        else "${selected.size} selected · ${visible.size} shown",
                        color = TextureMuted, fontSize = 8.sp,
                    )
                    when {
                        loading -> Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
                            Text("Scanning image folders…", color = TextureMuted, fontSize = 10.sp)
                        }
                        loadError != null -> Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
                            Text(loadError!!, color = Color(0xFFFF9A9A), fontSize = 9.sp)
                        }
                        visible.isEmpty() -> Box(Modifier.fillMaxWidth().weight(1f), contentAlignment = Alignment.Center) {
                            Text("No JPG, PNG or WebP images found here.", color = TextureMuted, fontSize = 10.sp)
                        }
                        else -> LazyVerticalGrid(
                            columns = GridCells.Fixed(3),
                            modifier = Modifier.fillMaxWidth().weight(1f),
                            horizontalArrangement = Arrangement.spacedBy(6.dp),
                            verticalArrangement = Arrangement.spacedBy(7.dp),
                        ) {
                            items(visible, key = { it.uri.toString() }) { image ->
                                val isSelected = image.uri in selected
                                Column(
                                    modifier = Modifier.clip(RoundedCornerShape(8.dp))
                                        .background(if (isSelected) Color(0xFF252033) else TextureInner)
                                        .border(1.dp, if (isSelected) TextureAccent else TextureLine, RoundedCornerShape(8.dp))
                                        .clickable {
                                            selected = if (isSelected) selected - image.uri else selected + image.uri
                                        }.padding(4.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp),
                                ) {
                                    TextureSourceThumbnail(
                                        uri = image.uri,
                                        modifier = Modifier.fillMaxWidth().aspectRatio(1f).clip(RoundedCornerShape(5.dp)),
                                    )
                                    Text(image.name, color = TextureBright, fontSize = 7.sp, maxLines = 2, lineHeight = 9.sp)
                                    Text(formatTextureBytes(image.sizeBytes), color = TextureMuted, fontSize = 6.sp, maxLines = 1)
                                    if (isSelected) Text("SELECTED", color = TextureAccent, fontSize = 6.sp, fontWeight = FontWeight.Bold)
                                }
                            }
                        }
                    }
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                TextButton(onClick = onDismiss, modifier = Modifier.weight(1f)) {
                    Text("CANCEL", color = TextureMuted)
                }
                TextButton(
                    enabled = selected.isNotEmpty() && hasAccess,
                    onClick = { onImport(selected.toList()) },
                    modifier = Modifier.weight(1f),
                ) { Text("ADD ${selected.size} TO LIBRARY", color = TextureAccent) }
            }
        }
    }
}
@Composable
private fun TextureSourceThumbnail(uri: Uri, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val bitmap by produceState<androidx.compose.ui.graphics.ImageBitmap?>(
        initialValue = null,
        key1 = uri,
    ) {
        value = withContext(Dispatchers.IO) {
            runCatching {
                context.contentResolver.loadThumbnail(uri, Size(256, 256), null).asImageBitmap()
            }.getOrNull()
        }
    }
    Box(modifier.background(TextureInner), contentAlignment = Alignment.Center) {
        if (bitmap != null) {
            androidx.compose.foundation.Image(
                bitmap = bitmap!!,
                contentDescription = "Texture file preview",
                modifier = Modifier.fillMaxSize(),
                contentScale = androidx.compose.ui.layout.ContentScale.Crop,
            )
        } else {
            Text("IMG", color = TextureMuted, fontSize = 8.sp, fontWeight = FontWeight.SemiBold)
        }
    }
}
