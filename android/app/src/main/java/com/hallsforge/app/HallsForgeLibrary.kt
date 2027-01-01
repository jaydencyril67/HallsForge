package com.hallsforge.app

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Text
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
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

internal data class LibraryScriptSummary(
    val slug: String,
    val name: String,
    val category: String,
    val description: String,
    val engineVersion: String,
    val version: Int,
)

internal object HallsForgeLibraryClient {
    private const val MAX_SCRIPT_BYTES = 48 * 1024

    fun list(baseUrl: String): List<LibraryScriptSummary> {
        val root = request(baseUrl, "/v1/library/scripts")
        val items = root.optJSONArray("scripts") ?: return emptyList()
        return buildList {
            for (index in 0 until items.length()) {
                val item = items.optJSONObject(index) ?: continue
                val slug = item.optString("slug")
                val name = item.optString("name")
                if (slug.isBlank() || name.isBlank()) continue
                add(
                    LibraryScriptSummary(
                        slug = slug,
                        name = name,
                        category = item.optString("category", "General"),
                        description = item.optString("description", ""),
                        engineVersion = item.optString("engine_version", ""),
                        version = item.optInt("version", 1),
                    )
                )
            }
        }
    }

    fun fetchScript(baseUrl: String, slug: String): String {
        val encoded = URLEncoder.encode(slug, Charsets.UTF_8.name())
        val root = request(baseUrl, "/v1/library/scripts/" + encoded)
        val script = root.optJSONObject("script")?.optString("script").orEmpty()
        if (script.isBlank()) throw IllegalStateException("The selected library entry has no generation script.")
        if (script.toByteArray(Charsets.UTF_8).size > MAX_SCRIPT_BYTES) {
            throw IllegalStateException("The selected library script exceeds the 48 KB limit.")
        }
        return script
    }

    private fun request(baseUrl: String, path: String): JSONObject {
        val root = baseUrl.trim().trimEnd('/')
        val parsed = URL(root)
        val localHttp = parsed.protocol == "http" &&
            parsed.host in setOf("localhost", "127.0.0.1", "10.0.2.2")
        require(parsed.protocol == "https" || localHttp) { "HallsForge gateway must use HTTPS." }

        val connection = (URL(root + path).openConnection() as HttpURLConnection).apply {
            instanceFollowRedirects = false
            requestMethod = "GET"
            connectTimeout = 15000
            readTimeout = 25000
            setRequestProperty("Accept", "application/json")
            setRequestProperty("User-Agent", "HallsForge-Android")
        }
        try {
            val code = connection.responseCode
            val stream = if (code in 200..299) connection.inputStream else connection.errorStream
            val body = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() }.orEmpty()
            if (code !in 200..299) {
                val detail = runCatching { JSONObject(body).optString("detail") }
                    .getOrNull()?.takeIf { it.isNotBlank() }
                throw IllegalStateException(detail ?: "Asset Library request failed (" + code + ").")
            }
            return if (body.isBlank()) JSONObject() else JSONObject(body)
        } finally {
            connection.disconnect()
        }
    }
}

private val LibraryInk = Color(0xFF101116)
private val LibraryPanel = Color(0xFF191B22)
private val LibraryInner = Color(0xFF14161C)
private val LibraryAccent = Color(0xFFE7E0F5)
private val LibraryMuted = Color(0xFFA1A4AE)
private val LibraryBright = Color(0xFFF3F3F5)
private val LibraryHairline = Color(0xFF2A2D35)

@Composable
internal fun HallsForgeLibraryScreen(
    scripts: List<LibraryScriptSummary>,
    loading: Boolean,
    error: String?,
    onRefresh: () -> Unit,
    onBack: () -> Unit,
    onSelect: (LibraryScriptSummary) -> Unit,
) {
    var query by remember { mutableStateOf("") }
    var selectedCategory by remember { mutableStateOf("All") }
    val categories = remember(scripts) {
        listOf("All") + scripts.map { it.category }.distinct().sorted()
    }
    val filtered = scripts.filter {
        (selectedCategory == "All" || it.category == selectedCategory) &&
            (query.isBlank() ||
                it.name.contains(query, ignoreCase = true) ||
                it.description.contains(query, ignoreCase = true) ||
                it.category.contains(query, ignoreCase = true))
    }

    Column(
        modifier = Modifier.fillMaxSize(),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                "‹  Back to Create",
                color = LibraryAccent,
                fontSize = 12.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier.clip(RoundedCornerShape(9.dp))
                    .clickable(onClick = onBack)
                    .padding(horizontal = 10.dp, vertical = 9.dp),
            )
            Text(
                if (loading) "Updating…" else "Refresh",
                color = LibraryMuted,
                fontSize = 11.sp,
                modifier = Modifier.clip(RoundedCornerShape(9.dp))
                    .clickable(enabled = !loading, onClick = onRefresh)
                    .padding(horizontal = 10.dp, vertical = 9.dp),
            )
        }

        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text("LIVE CATALOGUE · SUPABASE", color = LibraryAccent, fontSize = 10.sp, fontWeight = FontWeight.SemiBold, letterSpacing = 0.3.sp)
            Text("Asset Library", color = LibraryBright, fontSize = 27.sp, fontWeight = FontWeight.SemiBold)
            Text(
                "Choose a premade HallsForge script. Published changes appear here without an APK update.",
                color = LibraryMuted,
                fontSize = 12.sp,
                lineHeight = 18.sp,
            )
        }

        Box(
            modifier = Modifier.fillMaxWidth()
                .clip(RoundedCornerShape(11.dp))
                .background(LibraryInner)
                .border(1.dp, LibraryHairline, RoundedCornerShape(11.dp))
                .padding(horizontal = 13.dp, vertical = 11.dp),
        ) {
            androidx.compose.foundation.text.BasicTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(color = LibraryBright, fontSize = 13.sp),
                decorationBox = { inner ->
                    if (query.isBlank()) {
                        Text("Search assets or categories…", color = LibraryMuted, fontSize = 12.sp)
                    }
                    inner()
                },
            )
        }

        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(7.dp),
        ) {
            categories.forEach { category ->
                val selected = category == selectedCategory
                Box(
                    modifier = Modifier.clip(CircleShape)
                        .background(if (selected) LibraryAccent else LibraryPanel)
                        .border(1.dp, if (selected) LibraryAccent else LibraryHairline, CircleShape)
                        .clickable { selectedCategory = category }
                        .padding(horizontal = 12.dp, vertical = 7.dp),
                ) {
                    Text(
                        category,
                        color = if (selected) LibraryInk else LibraryMuted,
                        fontSize = 10.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                }
            }
        }

        if (loading && scripts.isEmpty()) {
            Text("Connecting to the live asset catalogue…", color = LibraryMuted, fontSize = 12.sp)
        }
        if (error != null) {
            Column(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                    .background(LibraryPanel).border(1.dp, LibraryHairline, RoundedCornerShape(13.dp))
                    .padding(14.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                Text("Library connection issue", color = Color(0xFFFFC6C6), fontSize = 13.sp, fontWeight = FontWeight.SemiBold)
                Text(error, color = LibraryMuted, fontSize = 11.sp, lineHeight = 16.sp)
                Text(
                    "Try again",
                    color = LibraryAccent,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.SemiBold,
                    modifier = Modifier.clickable(onClick = onRefresh).padding(vertical = 5.dp),
                )
            }
        }

        Column(
            modifier = Modifier.weight(1f).fillMaxWidth().verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(9.dp),
        ) {
            if (filtered.isEmpty() && !loading && error == null) {
                Text(
                    if (scripts.isEmpty()) "No published scripts are available yet."
                    else "No library entries match this search.",
                    color = LibraryMuted,
                    fontSize = 12.sp,
                    modifier = Modifier.padding(vertical = 12.dp),
                )
            }
            filtered.forEach { item ->
                Column(
                    modifier = Modifier.fillMaxWidth()
                        .clip(RoundedCornerShape(14.dp))
                        .background(LibraryPanel)
                        .border(1.dp, LibraryHairline, RoundedCornerShape(14.dp))
                        .clickable(enabled = !loading) { onSelect(item) }
                        .padding(14.dp),
                    verticalArrangement = Arrangement.spacedBy(7.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(item.category.uppercase(), color = LibraryAccent, fontSize = 9.sp, fontWeight = FontWeight.Bold, letterSpacing = 0.35.sp)
                        Text("v${item.version} · Engine ${item.engineVersion}", color = LibraryMuted, fontSize = 9.sp)
                    }
                    Text(item.name, color = LibraryBright, fontSize = 16.sp, fontWeight = FontWeight.SemiBold)
                    if (item.description.isNotBlank()) {
                        Text(item.description, color = LibraryMuted, fontSize = 11.sp, lineHeight = 16.sp)
                    }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.End,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            if (loading) "Loading…" else "Use script  →",
                            color = LibraryAccent,
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }
        }
    }
}
