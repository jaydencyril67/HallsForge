package com.hallsforge.app

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.pm.ServiceInfo
import android.os.Build
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.Data
import androidx.work.ExistingWorkPolicy
import androidx.work.ForegroundInfo
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.io.File
import java.io.FileInputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit

internal object HallsForgeTextureSync {
    private const val PREFS = "hallsforge_settings"
    private const val GATEWAY_KEY = "hallsforge_gateway_url"

    fun enqueue(context: Context, textureId: String, gatewayUrl: String? = null, append: Boolean = false) {
        val endpoint = gatewayUrl?.takeIf { it.isNotBlank() }
            ?: context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
                .getString(GATEWAY_KEY, "https://hallsforge-gateway.onrender.com").orEmpty()
        if (endpoint.isBlank()) return
        val request = OneTimeWorkRequestBuilder<HallsForgeTextureUploadWorker>()
            .setInputData(Data.Builder().putString("texture_id", textureId).putString("gateway_url", endpoint.trimEnd('/')).build())
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .setBackoffCriteria(BackoffPolicy.EXPONENTIAL, 30, TimeUnit.SECONDS)
            .addTag("hallsforge-texture-upload")
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(
            "hallsforge-texture-" + textureId,
            if (append) ExistingWorkPolicy.APPEND_OR_REPLACE else ExistingWorkPolicy.KEEP,
            request,
        )
    }

    fun enqueuePending(context: Context, gatewayUrl: String? = null) {
        HallsForgeTextureStore.list(context).filter {
            it.cloudStatus != "SYNCED"
        }.forEach { enqueue(context, it.id, gatewayUrl) }
    }

    /**
     * Mark first, then remove the remote file and local bytes. A worker already
     * uploading observes DELETING after its upload and removes that late file.
     */
    fun deleteTexture(context: Context, texture: HallsForgeTexture, gatewayUrl: String): Boolean {
        // ImageKit catalogue entries can be opened on a device that never held
        // the original bytes or local metadata. Only mark local state when a
        // genuine local record exists; remote-only entries still delete by their
        // verified ImageKit file ID through the gateway.
        val beforeDelete = HallsForgeTextureStore.list(context).firstOrNull { it.id == texture.id }
        val uploadInFlight = beforeDelete?.cloudStatus == "UPLOADING" &&
            beforeDelete.imageKitFileId.isNullOrBlank()
        if (beforeDelete != null) {
            HallsForgeTextureStore.setCloudSyncState(context, texture.id, "DELETING")
        }
        val current = HallsForgeTextureStore.list(context).firstOrNull { it.id == texture.id }
        val fileId = current?.imageKitFileId ?: texture.imageKitFileId
        val hasRemoteFile = !fileId.isNullOrBlank()
        if (hasRemoteFile) {
            val endpoint = gatewayUrl.trimEnd('/')
            require(endpoint.startsWith("https://")) { "A secure HallsForge gateway URL is required to delete uploaded textures." }
            requestJson(
                "POST",
                endpoint + "/v1/textures/delete",
                JSONObject()
                    .put("id", texture.id)
                    .put("folder_name", texture.folderName)
                    .put("file_id", fileId),
            )
        }
        // Keep the local metadata until an in-flight worker receives its ImageKit
        // receipt and can remove the remote file safely.
        if (!uploadInFlight) HallsForgeTextureStore.delete(context, texture.id)
        return hasRemoteFile
    }

    private fun requestJson(method: String, endpoint: String, body: JSONObject?): JSONObject {
        val connection = (URL(endpoint).openConnection() as HttpURLConnection)
        connection.requestMethod = method
        connection.connectTimeout = 20_000
        connection.readTimeout = 30_000
        connection.setRequestProperty("Accept", "application/json")
        if (body != null) {
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        try {
            val code = connection.responseCode
            val response = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(response).optString("detail") }.getOrNull().orEmpty()
                throw IllegalStateException(detail.ifBlank { "ImageKit texture deletion failed (" + code + ")." })
            }
            return if (response.isBlank()) JSONObject() else JSONObject(response)
        } finally {
            connection.disconnect()
        }
    }
}

internal class HallsForgeTextureUploadWorker(
    appContext: Context,
    params: WorkerParameters,
) : CoroutineWorker(appContext, params) {
    private val textureId = inputData.getString("texture_id").orEmpty()
    private val gateway = inputData.getString("gateway_url").orEmpty().trimEnd('/')

    override suspend fun doWork(): Result = withContext(Dispatchers.IO) {
        if (textureId.isBlank() || gateway.isBlank()) return@withContext Result.failure()
        val texture = HallsForgeTextureStore.list(applicationContext).firstOrNull { it.id == textureId }
            ?: return@withContext Result.success()
        if (texture.cloudStatus == "SYNCED") return@withContext Result.success()
        try {
            if (texture.cloudStatus == "DELETING") {
                val pendingFileId = texture.imageKitFileId
                if (!pendingFileId.isNullOrBlank()) {
                    requestJson(
                        "POST",
                        gateway + "/v1/textures/delete",
                        JSONObject()
                            .put("id", texture.id)
                            .put("folder_name", texture.folderName)
                            .put("file_id", pendingFileId),
                    )
                }
                HallsForgeTextureStore.delete(applicationContext, textureId)
                return@withContext Result.success()
            }
            HallsForgeTextureStore.setCloudSyncState(applicationContext, textureId, "UPLOADING", 0)
            val beforeUpload = HallsForgeTextureStore.list(applicationContext).firstOrNull { it.id == textureId }
            if (beforeUpload == null) return@withContext Result.success()
            if (beforeUpload.cloudStatus == "DELETING") {
                val pendingFileId = beforeUpload.imageKitFileId
                if (!pendingFileId.isNullOrBlank()) {
                    requestJson(
                        "POST",
                        gateway + "/v1/textures/delete",
                        JSONObject()
                            .put("id", texture.id)
                            .put("folder_name", texture.folderName)
                            .put("file_id", pendingFileId),
                    )
                }
                HallsForgeTextureStore.delete(applicationContext, textureId)
                return@withContext Result.success()
            }
            setForeground(createForeground(texture, "Preparing " + texture.name, 0))
            val upload = if (!texture.imageKitFileId.isNullOrBlank() && !texture.imageKitUrl.isNullOrBlank()) {
                JSONObject()
                    .put("fileId", texture.imageKitFileId)
                    .put("url", texture.imageKitUrl)
            } else {
                val auth = requestJson("GET", gateway + "/v1/textures/upload-auth", null)
                uploadToImageKit(
                    texture,
                    auth.getString("token"),
                    auth.getString("signature"),
                    auth.getLong("expire"),
                    auth.getString("publicKey"),
                )
            }
            val latest = HallsForgeTextureStore.list(applicationContext).firstOrNull { it.id == textureId }
            if (latest == null) {
                requestJson(
                    "POST",
                    gateway + "/v1/textures/delete",
                    JSONObject()
                        .put("id", texture.id)
                        .put("folder_name", texture.folderName)
                        .put("file_id", upload.getString("fileId")),
                )
                return@withContext Result.success()
            }
            // Persist the ImageKit receipt before continuing. DELETING is
            // preserved by the store, so a concurrent removal can clean this file.
            try {
                HallsForgeTextureStore.setCloudSyncState(
                    applicationContext, textureId, "SYNCING_CATALOGUE", 100,
                    fileId = upload.getString("fileId"), url = upload.getString("url"),
                )
            } catch (_: Exception) {
                // The user may have removed the local record between the check
                // above and receipt persistence. Do not leave its upload orphaned.
                requestJson(
                    "POST",
                    gateway + "/v1/textures/delete",
                    JSONObject()
                        .put("id", texture.id)
                        .put("folder_name", texture.folderName)
                        .put("file_id", upload.getString("fileId")),
                )
                return@withContext Result.success()
            }
            val afterReceipt = HallsForgeTextureStore.list(applicationContext).firstOrNull { it.id == textureId }
            if (afterReceipt == null || afterReceipt.cloudStatus == "DELETING") {
                requestJson(
                    "POST",
                    gateway + "/v1/textures/delete",
                    JSONObject()
                        .put("id", texture.id)
                        .put("folder_name", texture.folderName)
                        .put("file_id", upload.getString("fileId")),
                )
                HallsForgeTextureStore.delete(applicationContext, textureId)
                return@withContext Result.success()
            }
            val completion = JSONObject()
                .put("id", texture.id)
                .put("name", texture.name)
                .put("file_name", texture.file.name)
                .put("mime_type", texture.mimeType)
                .put("size_bytes", texture.sizeBytes)
                .put("width_px", texture.widthPx)
                .put("height_px", texture.heightPx)
                .put("sha256", texture.sha256)
                .put("folder_name", texture.folderName)
                .put("map_type", texture.mapType)
                .put("enabled_for_use", texture.enabledForUse)
                .put("file_id", upload.getString("fileId"))
                .put("url", upload.getString("url"))
            requestJson("POST", gateway + "/v1/textures/complete", completion)
            HallsForgeTextureStore.setCloudSyncState(
                applicationContext, textureId, "SYNCED", 100,
                fileId = upload.getString("fileId"), url = upload.getString("url"),
            )
            // The gateway has confirmed the catalogue entry and ImageKit receipt.
            // Remove the private upload staging copy; the shared cloud catalogue
            // is now the source of truth for this texture on every device.
            val finalized = HallsForgeTextureStore.list(applicationContext)
                .firstOrNull { it.id == textureId }
            if (finalized?.cloudStatus == "SYNCED" &&
                finalized.imageKitFileId == upload.getString("fileId")) {
                HallsForgeTextureStore.delete(applicationContext, textureId)
            }
            setProgress(Data.Builder().putInt("progress", 100).putString("status", "SYNCED").build())
            Result.success()
        } catch (error: Exception) {
            val message = error.message ?: "ImageKit upload failed."
            val latest = HallsForgeTextureStore.list(applicationContext).firstOrNull { it.id == textureId }
            if (latest == null) return@withContext Result.success()
            if (latest.cloudStatus == "DELETING") {
                if (latest.imageKitFileId.isNullOrBlank()) {
                    HallsForgeTextureStore.delete(applicationContext, textureId)
                    return@withContext Result.success()
                }
                if (runAttemptCount < 8) return@withContext Result.retry()
                return@withContext Result.failure(
                    Data.Builder().putString("error", "ImageKit cleanup is still pending. Retry deletion.").build()
                )
            }
            HallsForgeTextureStore.setCloudSyncState(
                applicationContext, textureId,
                "FAILED",
                texture.uploadProgress,
                message,
            )
            if (runAttemptCount < 8) Result.retry() else Result.failure(
                Data.Builder().putString("error", message.take(400)).build()
            )
        }
    }

    private fun uploadToImageKit(
        texture: HallsForgeTexture,
        token: String,
        signature: String,
        expire: Long,
        publicKey: String,
    ): JSONObject {
        val boundary = "----HallsForge" + UUID.randomUUID().toString().replace("-", "")
        val connection = (URL("https://upload.imagekit.io/api/v1/files/upload").openConnection() as HttpURLConnection)
        connection.requestMethod = "POST"
        connection.doOutput = true
        connection.connectTimeout = 20_000
        connection.readTimeout = 120_000
        connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary)
        connection.setRequestProperty("Accept", "application/json")
        connection.setChunkedStreamingMode(64 * 1024)
        try {
            connection.outputStream.use { output ->
                fun field(name: String, value: String) {
                    output.write(("--" + boundary + "\r\n").toByteArray())
                    output.write(("Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n").toByteArray())
                    output.write(value.toByteArray(Charsets.UTF_8))
                    output.write("\r\n".toByteArray())
                }
                field("fileName", texture.id + "." + texture.file.extension)
                field("token", token)
                field("signature", signature)
                field("expire", expire.toString())
                field("publicKey", publicKey)
                field("folder", "/HallsForge/Textures/" + texture.folderName)
                field("useUniqueFileName", "false")
                field("overwriteFile", "true")
                output.write(("--" + boundary + "\r\n").toByteArray())
                output.write(("Content-Disposition: form-data; name=\"file\"; filename=\"" + texture.id + "." + texture.file.extension + "\"\r\n").toByteArray())
                output.write(("Content-Type: " + texture.mimeType + "\r\n\r\n").toByteArray())
                FileInputStream(texture.file).use { input ->
                    val buffer = ByteArray(64 * 1024)
                    var sent = 0L
                    var lastProgress = -1
                    val digest = MessageDigest.getInstance("SHA-256")
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        output.write(buffer, 0, count)
                        digest.update(buffer, 0, count)
                        sent += count
                        val percent = ((sent * 100) / texture.sizeBytes).toInt().coerceIn(0, 100)
                        if (percent != lastProgress && (percent % 2 == 0 || percent == 100)) {
                            lastProgress = percent
                            HallsForgeTextureStore.setCloudSyncState(applicationContext, texture.id, "UPLOADING", percent)
                            setProgressAsync(Data.Builder().putInt("progress", percent).putString("status", "UPLOADING").build())
                            setForegroundAsync(createForeground(texture, "Uploading " + texture.name, percent))
                        }
                    }
                    if (sent != texture.sizeBytes) throw IllegalStateException("Texture file changed during upload.")
                    val uploadedHash = digest.digest().joinToString("") { byte ->
                        "%02x".format(byte.toInt() and 0xff)
                    }
                    if (uploadedHash != texture.sha256) {
                        throw IllegalStateException("The local texture checksum changed; re-import the original image.")
                    }
                }
                output.write("\r\n--".toByteArray())
                output.write(boundary.toByteArray())
                output.write("--\r\n".toByteArray())
            }
            val code = connection.responseCode
            val body = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(body).optString("message") }.getOrNull().orEmpty()
                throw IllegalStateException(detail.ifBlank { "ImageKit upload failed (" + code + ")." })
            }
            val result = JSONObject(body)
            if (result.optString("fileId").isBlank() || result.optString("url").isBlank()) {
                throw IllegalStateException("ImageKit returned an incomplete upload result.")
            }
            return result
        } finally {
            connection.disconnect()
        }
    }

    private fun requestJson(method: String, endpoint: String, body: JSONObject?): JSONObject {
        val connection = (URL(endpoint).openConnection() as HttpURLConnection)
        connection.requestMethod = method
        connection.connectTimeout = 20_000
        connection.readTimeout = 30_000
        connection.setRequestProperty("Accept", "application/json")
        if (body != null) {
            connection.doOutput = true
            connection.setRequestProperty("Content-Type", "application/json; charset=utf-8")
            connection.outputStream.use { it.write(body.toString().toByteArray(Charsets.UTF_8)) }
        }
        try {
            val code = connection.responseCode
            val response = (if (code in 200..299) connection.inputStream else connection.errorStream)
                ?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = formatApiError(response)
                throw IllegalStateException(
                    "Texture gateway request failed (" + code + "): " +
                        detail.ifBlank { "The gateway rejected the request." }
                )
            }
            return JSONObject(response)
        } finally {
            connection.disconnect()
        }
    }

    /**
     * FastAPI/Pydantic returns validation details as an array, not a string.
     * Preserve field names and messages so a 422 can be diagnosed in the app.
     */
    private fun formatApiError(response: String): String {
        if (response.isBlank()) return ""
        return runCatching {
            val json = JSONObject(response)
            val detail = json.opt("detail")
            when (detail) {
                is org.json.JSONArray -> (0 until detail.length()).mapNotNull { index ->
                    val issue = detail.optJSONObject(index) ?: return@mapNotNull null
                    val location = issue.optJSONArray("loc")
                    val field = if (location == null) "" else
                        (0 until location.length()).joinToString(".") { location.optString(it) }
                    val message = issue.optString("msg").ifBlank { issue.optString("type") }
                    if (field.isBlank()) message else "$field: $message"
                }.joinToString("; ")
                is JSONObject -> detail.optString("message").ifBlank { detail.toString() }
                is String -> detail
                else -> json.optString("message")
            }
        }.getOrElse { response.take(600) }.take(600)
    }

    private fun createForeground(texture: HallsForgeTexture, title: String, progress: Int): ForegroundInfo {
        val manager = applicationContext.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channelId = "hallsforge_texture_uploads"
        if (Build.VERSION.SDK_INT >= 26) {
            manager.createNotificationChannel(
                NotificationChannel(channelId, "Texture uploads", NotificationManager.IMPORTANCE_LOW)
            )
        }
        val notification = if (Build.VERSION.SDK_INT >= 26) {
            Notification.Builder(applicationContext, channelId)
                .setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentTitle("HallsForge texture library")
                .setContentText(title)
                .setProgress(100, progress, progress == 0)
                .setOngoing(true)
                .build()
        } else {
            @Suppress("DEPRECATION")
            Notification.Builder(applicationContext)
                .setSmallIcon(android.R.drawable.stat_sys_upload)
                .setContentTitle("HallsForge texture library")
                .setContentText(title)
                .setOngoing(true)
                .build()
        }
        return if (Build.VERSION.SDK_INT >= 29) {
            ForegroundInfo(6107 + (texture.id.hashCode() and 0x0fff), notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            ForegroundInfo(6107 + (texture.id.hashCode() and 0x0fff), notification)
        }
    }
}
