using System.Text.Json;

namespace TheCornerFC.Web.Site;

// The React parts' entry file (site/client, built by Vite into wwwroot/client). Its name carries a hash
// of its content (islands-AbC123.js), so a release always reaches visitors at once; the parts import it
// by that same name, so React is loaded once. The name is read once from Vite's manifest; without one
// (a build that skipped the React parts) the page asks for islands.js.
public static class ClientAssets
{
    public static string Islands { get; private set; } = "islands.js";

    public static void Load(string webRoot)
    {
        var manifest = Path.Combine(webRoot, "client", ".vite", "manifest.json");
        Islands = EntryOf(File.Exists(manifest) ? File.ReadAllText(manifest) : null) ?? "islands.js";
    }

    // The entry's file in a Vite manifest ({"src/islands.tsx": {"file": "islands-AbC123.js", "isEntry": true}})
    public static string? EntryOf(string? manifestJson)
    {
        if (string.IsNullOrEmpty(manifestJson)) return null;
        try
        {
            using var doc = JsonDocument.Parse(manifestJson);
            foreach (var item in doc.RootElement.EnumerateObject())
                if (item.Value.TryGetProperty("isEntry", out var e) && e.ValueKind == JsonValueKind.True
                    && item.Value.TryGetProperty("file", out var f) && f.GetString() is { } file
                    && System.Text.RegularExpressions.Regex.IsMatch(file, @"^[A-Za-z0-9_-]+\.js$"))
                    return file;
        }
        catch (JsonException) { }
        return null;
    }
}
