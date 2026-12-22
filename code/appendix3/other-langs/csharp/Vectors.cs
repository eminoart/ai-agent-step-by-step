// vectors.json의 입력으로 계산한 값을 한 줄에 하나씩 찍는다.
using System.Text.Encodings.Web;
using System.Text.Json;

static class Vectors
{
    static readonly JsonSerializerOptions Readable = new()
    {
        Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
    };

    public static void Print(string path)
    {
        using var cases = JsonDocument.Parse(File.ReadAllText(path));
        foreach (var c in cases.RootElement
            .GetProperty("fingerprint").EnumerateArray())
        {
            using var args = JsonDocument.Parse(Text(c, "args_json")!);
            var body = JsonSerializer.SerializeToElement(new object?[]
            {
                Text(c, "tool"), args.RootElement,
                Text(c, "policy_version"), Text(c, "reason"),
            });
            Print(Text(c, "name")!,
                Fingerprint.Sha256(Fingerprint.Canonical(body)),
                // 견줄 값: 라이브러리의 함수를 그대로 썼을 때
                Fingerprint.Sha256(JsonSerializer.Serialize(body)));
        }
        foreach (var c in cases.RootElement
            .GetProperty("order_key").EnumerateArray())
        {
            var (request, sku) = (Text(c, "request_id"), Text(c, "sku"));
            string? value = null;
            try
            {
                value = Fingerprint.OrderKey(request, sku);
            }
            catch (ArgumentException)
            {
                // 재료가 비면 만들지 않는다
            }
            Print($"키: {Text(c, "name")}", value, $"{request}/{sku}");
        }
    }

    static string? Text(JsonElement row, string name) =>
        row.GetProperty(name).GetString();

    static void Print(string name, string? value, string plain) =>
        Console.WriteLine(JsonSerializer.Serialize(
            new { name, value, plain }, Readable));
}
