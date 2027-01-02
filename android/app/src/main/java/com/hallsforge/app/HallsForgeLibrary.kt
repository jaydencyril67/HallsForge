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
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.lazy.grid.GridCells
import androidx.compose.foundation.lazy.grid.GridItemSpan
import androidx.compose.foundation.lazy.grid.LazyVerticalGrid
import androidx.compose.foundation.lazy.grid.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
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
    private const val MAX_SCRIPT_BYTES = 1024 * 1024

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
            throw IllegalStateException("The selected library script exceeds the 1 MB limit.")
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

private val LibraryInk = Color(0xFF000000)
private val LibraryPanel = Color(0xFF1B1914)
private val LibraryInner = Color(0xFF100E0A)
private val LibraryAccent = Color(0xFFFFC36B)
private val LibraryMuted = Color(0xFFAAA397)
private val LibraryBright = Color(0xFFFFF7E8)
private val LibraryHairline = Color(0xFF3A3325)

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
    var pageMenuExpanded by remember { mutableStateOf(false) }
    var selectedCategory by remember { mutableStateOf("All") }
    val categories = remember(scripts) { listOf("All") + scripts.map { it.category }.distinct().sorted() }
    val filtered = remember(scripts, query, selectedCategory) {
        scripts.filter {
            (selectedCategory == "All" || it.category == selectedCategory) &&
                (query.isBlank() || it.name.contains(query, true) ||
                    it.description.contains(query, true) || it.category.contains(query, true))
        }
    }

    Column(modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(8.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth().height(34.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                Text("Script library", color = LibraryBright, fontSize = 18.sp, fontWeight = FontWeight.Medium)
                Text(
                    scripts.size.toString() + if (scripts.size == 1) " available script" else " available scripts",
                    color = LibraryMuted,
                    fontSize = 9.sp,
                )
            }
            Box {
                Box(
                    modifier = Modifier.size(34.dp).clip(RoundedCornerShape(10.dp))
                        .background(LibraryInner).border(1.dp, LibraryHairline, RoundedCornerShape(10.dp))
                        .clickable { pageMenuExpanded = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("⋮", color = LibraryBright, fontSize = 21.sp, fontWeight = FontWeight.Bold)
                }
                DropdownMenu(
                    expanded = pageMenuExpanded,
                    onDismissRequest = { pageMenuExpanded = false },
                    modifier = Modifier.background(LibraryPanel),
                ) {
                    DropdownMenuItem(
                        text = { Text("All categories", color = LibraryBright, fontSize = 12.sp) },
                        onClick = { selectedCategory = "All"; pageMenuExpanded = false },
                    )
                    categories.filter { it != "All" }.forEach { category ->
                        DropdownMenuItem(
                            text = {
                                Text(
                                    (if (selectedCategory == category) "✓  " else "") + category,
                                    color = if (selectedCategory == category) LibraryAccent else LibraryBright,
                                    fontSize = 12.sp,
                                )
                            },
                            onClick = { selectedCategory = category; pageMenuExpanded = false },
                        )
                    }
                    DropdownMenuItem(
                        text = { Text(if (loading) "Refreshing…" else "Refresh library", color = LibraryBright, fontSize = 12.sp) },
                        enabled = !loading,
                        onClick = { pageMenuExpanded = false; onRefresh() },
                    )
                    DropdownMenuItem(
                        text = { Text("Back", color = LibraryBright, fontSize = 12.sp) },
                        onClick = { pageMenuExpanded = false; onBack() },
                    )
                }
            }
        }

        Box(
            modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp)).background(LibraryInner)
                .border(1.dp, LibraryHairline, RoundedCornerShape(10.dp))
                .padding(horizontal = 12.dp, vertical = 11.dp),
        ) {
            androidx.compose.foundation.text.BasicTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                textStyle = androidx.compose.ui.text.TextStyle(color = LibraryBright, fontSize = 12.sp),
                decorationBox = { inner ->
                    if (query.isBlank()) Text("Search scripts", color = LibraryMuted, fontSize = 11.sp)
                    inner()
                },
            )
        }

        if (selectedCategory != "All") {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Text("CATEGORY  ·  " + selectedCategory.uppercase(), color = LibraryAccent,
                    fontSize = 8.sp, fontWeight = FontWeight.SemiBold, maxLines = 1)
                Text("CLEAR", color = LibraryMuted, fontSize = 8.sp,
                    modifier = Modifier.clickable { selectedCategory = "All" }.padding(4.dp))
            }
        }

        if (error != null) {
            Column(
                modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFF160D0D)).border(1.dp, Color(0xFF462222), RoundedCornerShape(10.dp))
                    .padding(10.dp),
                verticalArrangement = Arrangement.spacedBy(5.dp),
            ) {
                Text("Script library issue", color = Color(0xFFFF9A9A), fontSize = 11.sp, fontWeight = FontWeight.SemiBold)
                Text(error, color = LibraryMuted, fontSize = 9.sp, lineHeight = 13.sp)
                Text("Retry", color = LibraryAccent, fontSize = 9.sp,
                    modifier = Modifier.clickable(onClick = onRefresh).padding(vertical = 3.dp))
            }
        }

        LazyVerticalGrid(
            columns = GridCells.Fixed(2),
            modifier = Modifier.weight(1f).fillMaxWidth(),
            contentPadding = PaddingValues(bottom = 10.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (loading && scripts.isEmpty()) {
                item(span = { GridItemSpan(2) }) {
                    Text("Loading scripts…", color = LibraryMuted, fontSize = 10.sp)
                }
            } else if (filtered.isEmpty()) {
                item(span = { GridItemSpan(2) }) {
                    Column(
                        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(13.dp))
                            .background(LibraryPanel).border(1.dp, LibraryHairline, RoundedCornerShape(13.dp))
                            .padding(horizontal = 16.dp, vertical = 22.dp),
                        horizontalAlignment = Alignment.CenterHorizontally,
                        verticalArrangement = Arrangement.spacedBy(7.dp),
                    ) {
                        Text(
                            if (scripts.isEmpty()) "Your script library is ready." else "No matching scripts.",
                            color = LibraryBright, fontSize = 14.sp, fontWeight = FontWeight.Medium,
                        )
                        Text(
                            if (scripts.isEmpty()) "Published generation scripts will appear here automatically."
                            else "Try another search or choose a different category from the menu.",
                            color = LibraryMuted, fontSize = 10.sp, lineHeight = 15.sp,
                        )
                    }
                }
            } else {
                items(filtered, key = { it.slug }) { item ->
                    ScriptLibraryCard(
                        item = item,
                        enabled = !loading,
                        onSelect = { onSelect(item) },
                    )
                }
            }
        }
    }
}

@Composable
private fun ScriptLibraryCard(
    item: LibraryScriptSummary,
    enabled: Boolean,
    onSelect: () -> Unit,
) {
    var menuExpanded by remember(item.slug) { mutableStateOf(false) }
    Column(
        modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(LibraryPanel).border(1.dp, LibraryHairline, RoundedCornerShape(12.dp))
            .padding(8.dp),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        Box(modifier = Modifier.fillMaxWidth()) {
            Box(
                modifier = Modifier.fillMaxWidth().aspectRatio(1.08f).clip(RoundedCornerShape(8.dp))
                    .background(LibraryInner).border(1.dp, LibraryHairline, RoundedCornerShape(8.dp))
                    .clickable(enabled = enabled, onClick = onSelect),
                contentAlignment = Alignment.Center,
            ) {
                Column(
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    Text("{ }", color = LibraryAccent, fontSize = 30.sp, fontWeight = FontWeight.SemiBold)
                    Text("GENERATION SCRIPT", color = LibraryMuted, fontSize = 7.sp, fontWeight = FontWeight.SemiBold)
                }
            }
            Box(modifier = Modifier.align(Alignment.TopEnd).padding(4.dp)) {
                Box(
                    modifier = Modifier.size(30.dp).clip(RoundedCornerShape(8.dp))
                        .background(Color(0xCC08090B)).clickable { menuExpanded = true },
                    contentAlignment = Alignment.Center,
                ) {
                    Text("⋮", color = LibraryBright, fontSize = 20.sp, fontWeight = FontWeight.Bold)
                }
                DropdownMenu(
                    expanded = menuExpanded,
                    onDismissRequest = { menuExpanded = false },
                    modifier = Modifier.background(LibraryPanel),
                ) {
                    DropdownMenuItem(
                        text = { Text("Use script", color = if (enabled) LibraryAccent else LibraryMuted, fontSize = 12.sp) },
                        enabled = enabled,
                        onClick = { menuExpanded = false; onSelect() },
                    )
                }
            }
        }
        Text(item.name, color = LibraryBright, fontSize = 11.sp, fontWeight = FontWeight.Medium,
            maxLines = 2, lineHeight = 14.sp)
        Text(item.category.uppercase(), color = LibraryAccent, fontSize = 7.sp,
            fontWeight = FontWeight.SemiBold, maxLines = 1)
        Text("v" + item.version + "  ·  Engine " + item.engineVersion,
            color = LibraryMuted, fontSize = 7.sp, maxLines = 1)
        if (item.description.isNotBlank()) {
            Text(item.description, color = LibraryMuted, fontSize = 8.sp, lineHeight = 11.sp, maxLines = 3)
        }
    }
}
