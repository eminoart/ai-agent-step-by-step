// 6장의 승인 지문과 8장의 멱등성 키. 파이썬과 같은 값이 나와야 한다.
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

static class Fingerprint
{
    // 파이썬 json.dumps(ensure_ascii=False, sort_keys=True)와 같은 글
    public static string Canonical(JsonElement value) => value.ValueKind switch
    {
        JsonValueKind.Array =>
            $"[{string.Join(", ", value.EnumerateArray().Select(Canonical))}]",
        JsonValueKind.Object => "{" + string.Join(", ", value.EnumerateObject()
            .OrderBy(p => Encoding.UTF8.GetBytes(p.Name), ByCodePoint)
            .Select(p => $"{Quote(p.Name)}: {Canonical(p.Value)}")) + "}",
        JsonValueKind.String => Quote(value.GetString()!),
        JsonValueKind.Number => Number(value),
        _ => value.GetRawText(), // true, false, null
    };

    // 기본 정렬은 나라별 규칙이나 UTF-16 순서라 파이썬과 다르다
    static readonly Comparer<byte[]> ByCodePoint =
        Comparer<byte[]>.Create((a, b) => a.AsSpan().SequenceCompareTo(b));

    static string Number(JsonElement value)
    {
        var raw = value.GetRawText();
        return raw.AsSpan().IndexOfAny('.', 'e', 'E') < 0
            ? raw
            : value.GetDouble().ToString("R", CultureInfo.InvariantCulture);
    }

    static string Quote(string text)
    {
        var quoted = new StringBuilder("\"");
        foreach (var c in text)
        {
            quoted.Append(c switch
            {
                '"' => "\\\"",
                '\\' => "\\\\",
                '\n' => "\\n",
                '\r' => "\\r",
                '\t' => "\\t",
                '\b' => "\\b",
                '\f' => "\\f",
                < ' ' => $"\\u{(int)c:x4}",
                _ => c.ToString(),
            });
        }
        return quoted.Append('"').ToString();
    }

    public static string Sha256(string text) =>
        Convert.ToHexStringLower(
            SHA256.HashData(Encoding.UTF8.GetBytes(text)));

    public static string OrderKey(string? requestId, string? sku)
    {
        ArgumentException.ThrowIfNullOrEmpty(requestId);
        ArgumentException.ThrowIfNullOrEmpty(sku);
        return $"{requestId}/{sku}";
    }
}
