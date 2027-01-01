package com.hallsforge.app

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
import androidx.compose.foundation.layout.weight
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

internal data class AdminScript(
    val slug: String,
    val name: String,
    val category: String,
    val description: String,
    val script: String,
    val engineVersion: String,
    val version: Int,
    val published: Boolean,
)

internal object HallsForgeAdminClient {
    fun authenticate(baseUrl: String, token: String): String {
        val result = request(baseUrl, "POST", "/v1/admin/session", token)
        if (!result.optBoolean("authenticated")) error("Administrator authentication failed.")
        return result.optString("administrator", "Administrator")
    }

    fun list(baseUrl: String, token: String): List<AdminScript> {
        val array = request(baseUrl, "GET", "/v1/admin/library/scripts", token).optJSONArray("scripts") ?: JSONArray()
        return buildList {
            for (i in 0 until array.length()) {
                val item = array.optJSONObject(i) ?: continue
                add(item.toAdminScript())
            }
        }
    }

    fun save(baseUrl: String, token: String, script: AdminScript, isNew: Boolean, publish: Boolean) {
        val body = JSONObject()
            .put("name", script.name)
            .put("category", script.category)
            .put("description", script.description)
            .put("script", script.script)
            .put("engine_version", script.engineVersion)
            .put("published", publish)
        if (isNew) {
            body.put("slug", script.slug)
            request(baseUrl, "POST", "/v1/admin/library/scripts", token, body)
        } else {
            request(baseUrl, "PUT", "/v1/admin/library/scripts/" +
                URLEncoder.encode(script.slug, Charsets.UTF_8.name()), token, body)
        }
    }

    fun delete(baseUrl: String, token: String, slug: String) {
        request(baseUrl, "DELETE", "/v1/admin/library/scripts/" +
            URLEncoder.encode(slug, Charsets.UTF_8.name()), token)
    }

    private fun JSONObject.toAdminScript() = AdminScript(
        slug = optString("slug"),
        name = optString("name"),
        category = optString("category"),
        description = optString("description"),
        script = optString("script"),
        engineVersion = optString("engine_version"),
        version = optInt("version", 1),
        published = optBoolean("published"),
    )

    private fun request(
        baseUrl: String,
        method: String,
        path: String,
        token: String,
        payload: JSONObject? = null,
    ): JSONObject {
        val root = baseUrl.trim().trimEnd('/')
        val parsed = URL(root)
        val localHttp = parsed.protocol == "http" &&
            parsed.host in setOf("localhost", "127.0.0.1", "10.0.2.2")
        require(parsed.protocol == "https" || localHttp) { "HallsForge gateway must use HTTPS." }
        val connection = (URL(root + path).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = 15000
            readTimeout = 30000
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Authorization", "Bearer " + token)
            if (payload != null) {
                doOutput = true
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
            }
        }
        try {
            if (payload != null) connection.outputStream.use {
                it.write(payload.toString().toByteArray(Charsets.UTF_8))
            }
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(body).optString("detail") }.getOrNull()
                throw IllegalStateException(detail?.takeIf { it.isNotBlank() } ?: "Admin request failed ($code).")
            }
            return if (body.isBlank()) JSONObject() else JSONObject(body)
        } finally {
            connection.disconnect()
        }
    }
}

private val AdminInk = Color(0xFF101116)
private val AdminPanel = Color(0xFF191B22)
private val AdminInner = Color(0xFF14161C)
private val AdminAccent = Color(0xFFE7E0F5)
private val AdminMuted = Color(0xFFA1A4AE)
private val AdminBright = Color(0xFFF3F3F5)
private val AdminLine = Color(0xFF2A2D35)

@Composable
internal fun HallsForgeAdminStudio(
    visible: Boolean,
    gatewayUrl: String,
    engineVersion: String,
    token: String,
    administrator: String,
    onTokenChange: (String) -> Unit,
    onAdministratorChange: (String) -> Unit,
    onClose: () -> Unit,
    onTest: (String) -> Unit,
) {
    var entries by remember { mutableStateOf<List<AdminScript>>(emptyList()) }
    var selectedSlug by remember { mutableStateOf<String?>(null) }
    var slug by remember { mutableStateOf("") }
    var name by remember { mutableStateOf("") }
    var category by remember { mutableStateOf("Architecture") }
    var description by remember { mutableStateOf("") }
    var source by remember { mutableStateOf("") }
    var published by remember { mutableStateOf(false) }
    var loading by remember { mutableStateOf(false) }
    var message by remember { mutableStateOf<String?>(null) }
    val scope = rememberCoroutineScope()

    fun load() {
        loading = true
        message = null
        scope.launch {
            try {
                entries = withContext(Dispatchers.IO) { HallsForgeAdminClient.list(gatewayUrl, token) }
                message = "Library synchronised."
            } catch (error: Exception) {
                message = error.message ?: "Could not load scripts."
            } finally {
                loading = false
            }
        }
    }

    fun clearEditor() {
        selectedSlug = null
        slug = ""
        name = ""
        category = "Architecture"
        description = ""
        source = ""
        published = false
        message = null
    }

    fun saveDraft(makePublic: Boolean) {
        loading = true
        message = null
        scope.launch {
            try {
                val entry = AdminScript(
                    slug = slug.trim(),
                    name = name.trim(),
                    category = category.trim(),
                    description = description.trim(),
                    script = source,
                    engineVersion = engineVersion,
                    version = 1,
                    published = makePublic,
                )
                withContext(Dispatchers.IO) {
                    HallsForgeAdminClient.save(
                        gatewayUrl, token, entry,
                        isNew = selectedSlug == null,
                        publish = makePublic,
                    )
                    HallsForgeAdminClient.list(gatewayUrl, token)
                }.also { entries = it }
                selectedSlug = slug.trim()
                published = makePublic
                message = if (makePublic) "Script published to the live library." else "Draft saved privately."
            } catch (error: Exception) {
                message = error.message ?: "Could not save the script."
            } finally {
                loading = false
            }
        }
    }

    if (!visible) return

    Column(
        modifier = Modifier.fillMaxSize()
            .background(AdminInk)
            .padding(horizontal = 22.dp, vertical = 16.dp),
        verticalArrangement = Arrangement.spacedBy(11.dp),
    ) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
            Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Text("PRIVATE WORKSPACE", color = AdminAccent, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.6.sp)
                Text("Creator Studio", color = AdminBright, fontSize = 25.sp, fontWeight = FontWeight.SemiBold)
                Text(if (administrator.isBlank()) "Administrator sign-in" else "Signed in as $administrator", color = AdminMuted, fontSize = 11.sp)
            }
            Text("Close", color = AdminAccent, fontSize = 12.sp, modifier = Modifier.clickable(onClick = onClose).padding(8.dp))
        }

        if (administrator.isBlank()) {
            Column(
                Modifier.fillMaxWidth().clip(RoundedCornerShape(15.dp)).background(AdminPanel)
                    .border(1.dp, AdminLine, RoundedCornerShape(15.dp)).padding(15.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                Text("Administrator access", color = AdminBright, fontSize = 15.sp, fontWeight = FontWeight.SemiBold)
                Text("Enter either of the two private administrator tokens configured on the HallsForge gateway. The token stays in this app's memory for this session.", color = AdminMuted, fontSize = 11.sp, lineHeight = 16.sp)
                AdminField(token, onTokenChange, "Administrator token", singleLine = true)
                AdminAction("Sign in", enabled = token.isNotBlank() && !loading) {
                    loading = true
                    scope.launch {
                        try {
                            val result = withContext(Dispatchers.IO) {
                                val identity = HallsForgeAdminClient.authenticate(gatewayUrl, token)
                                identity to HallsForgeAdminClient.list(gatewayUrl, token)
                            }
                            onAdministratorChange(result.first)
                            entries = result.second
                            message = "Welcome, ${result.first}."
                        } catch (error: Exception) {
                            message = error.message ?: "Sign-in failed."
                        } finally {
                            loading = false
                        }
                    }
                }
                message?.let { Text(it, color = Color(0xFFFFC6C6), fontSize = 11.sp) }
            }
            return
        }

        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            AdminAction("Refresh", enabled = !loading) { load() }
            AdminAction("New script", enabled = !loading) { clearEditor() }
            AdminAction("Sign out") {
                onTokenChange("")
                onAdministratorChange("")
                clearEditor()
                entries = emptyList()
            }
        }

        Column(
            Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Text("SCRIPT CATALOGUE · ${entries.size} entries", color = AdminAccent, fontSize = 10.sp, fontWeight = FontWeight.Bold)
            entries.forEach { entry ->
                Row(
                    Modifier.fillMaxWidth().clip(RoundedCornerShape(11.dp)).background(AdminPanel)
                        .border(1.dp, if (selectedSlug == entry.slug) AdminAccent else AdminLine, RoundedCornerShape(11.dp))
                        .clickable {
                            selectedSlug = entry.slug
                            slug = entry.slug
                            name = entry.name
                            category = entry.category
                            description = entry.description
                            source = entry.script
                            published = entry.published
                            message = null
                        }.padding(11.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(entry.name, color = AdminBright, fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                        Text("${entry.slug} · v${entry.version} · Engine ${entry.engineVersion}", color = AdminMuted, fontSize = 9.sp)
                    }
                    Text(if (entry.published) "PUBLISHED" else "DRAFT", color = if (entry.published) Color(0xFF9ED6B0) else AdminMuted, fontSize = 9.sp, fontWeight = FontWeight.Bold)
                }
            }

            Text(if (selectedSlug == null) "CREATE SCRIPT" else "EDIT SCRIPT", color = AdminAccent, fontSize = 10.sp, fontWeight = FontWeight.Bold)
            AdminField(slug, { slug = it.lowercase().replace(" ", "-") }, "script-slug", enabled = selectedSlug == null)
            AdminField(name, { name = it }, "Asset name")
            AdminField(category, { category = it }, "Category")
            AdminField(description, { description = it }, "Description")
            Text("Python source · HallsForge $engineVersion", color = AdminMuted, fontSize = 10.sp)
            AdminField(source, { source = it }, "Write the HallsForge generation script…", singleLine = false, minHeight = 230)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                AdminAction("Save draft", enabled = !loading && slug.isNotBlank() && name.isNotBlank() && source.isNotBlank()) {
                    saveDraft(false)
                }
                AdminAction("Publish", enabled = !loading && slug.isNotBlank() && name.isNotBlank() && source.isNotBlank()) {
                    saveDraft(true)
                }
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                AdminAction("Test in 3D", enabled = source.isNotBlank()) { onTest(source) }
                if (selectedSlug != null) {
                    AdminAction("Delete", enabled = !loading) {
                        loading = true
                        scope.launch {
                            try {
                                val refreshed = withContext(Dispatchers.IO) {
                                    HallsForgeAdminClient.delete(gatewayUrl, token, slug)
                                    HallsForgeAdminClient.list(gatewayUrl, token)
                                }
                                entries = refreshed
                                clearEditor()
                                message = "Script deleted."
                            } catch (error: Exception) {
                                message = error.message ?: "Delete failed."
                            } finally {
                                loading = false
                            }
                        }
                    }
                }
            }
            message?.let { Text(it, color = AdminMuted, fontSize = 11.sp, lineHeight = 16.sp) }
        }
    }

}

@Composable
private fun AdminField(
    value: String,
    onValueChange: (String) -> Unit,
    hint: String,
    singleLine: Boolean = true,
    enabled: Boolean = true,
    minHeight: Int = 42,
) {
    Box(
        Modifier.fillMaxWidth().height(minHeight.dp).clip(RoundedCornerShape(9.dp))
            .background(AdminInner).border(1.dp, AdminLine, RoundedCornerShape(9.dp))
            .padding(horizontal = 11.dp, vertical = 9.dp),
    ) {
        if (value.isBlank()) Text(hint, color = AdminMuted.copy(alpha = 0.7f), fontSize = 11.sp)
        BasicTextField(
            value = value,
            onValueChange = onValueChange,
            enabled = enabled,
            modifier = Modifier.fillMaxSize(),
            singleLine = singleLine,
            textStyle = TextStyle(color = AdminBright, fontSize = 11.sp, lineHeight = 16.sp, fontFamily = FontFamily.Monospace),
        )
    }
}

@Composable
private fun AdminAction(label: String, enabled: Boolean = true, action: () -> Unit) {
    Box(
        Modifier.clip(RoundedCornerShape(9.dp))
            .background(if (enabled) AdminPanel else AdminInner)
            .border(1.dp, AdminLine, RoundedCornerShape(9.dp))
            .clickable(enabled = enabled, onClick = action)
            .padding(horizontal = 12.dp, vertical = 9.dp),
    ) {
        Text(label, color = if (enabled) AdminAccent else AdminMuted, fontSize = 10.sp, fontWeight = FontWeight.SemiBold)
    }
}
