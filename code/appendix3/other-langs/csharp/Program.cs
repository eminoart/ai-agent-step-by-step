// 주문 조회 도구 하나를 가진 MCP 서버. 3장 servers/orders.py와 같은 일을 한다.
using System.ComponentModel;
using System.Text.Json;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using ModelContextProtocol.Protocol;
using ModelContextProtocol.Server;

if (args is ["vectors", var path])
{
    Vectors.Print(path);
    return;
}

var builder = Host.CreateApplicationBuilder(args);
// 로그는 모두 표준 오류로. 표준 출력은 MCP가 쓴다
builder.Logging.AddConsole(
    o => o.LogToStandardErrorThreshold = LogLevel.Trace);
builder.Services.AddMcpServer(
        o => o.ServerInfo = new()
        {
            Name = "mulpure-orders", Version = "1.0.0",
        })
    .WithStdioServerTransport()
    .WithTools<OrderTools>()
    .WithRequestFilters(f => f.AddCallToolFilter(OrderTools.CheckArgs));
await builder.Build().RunAsync();

[McpServerToolType]
public sealed class OrderTools
{
    [McpServerTool(Name = "get_order", ReadOnly = true)]
    [Description("주문 하나의 상태, 운송장 번호, 결제 금액을 본다.")]
    public static CallToolResult GetOrder(
        [Description("고객 번호. 예: C101")] string customer_id,
        [Description("주문 번호. 예: MO-26001")] string order_no)
        => Guard("get_order", () => Find(customer_id, order_no));

    /// <summary>빠진 인자는 Guard에 오기 전에 실패하므로 먼저 본다.</summary>
    public static McpRequestHandler<CallToolRequestParams, CallToolResult>
        CheckArgs(McpRequestHandler<CallToolRequestParams, CallToolResult> next)
        => async (request, stop) =>
        {
            foreach (var name in new[] { "customer_id", "order_no" })
            {
                JsonElement value = default;
                request.Params?.Arguments?.TryGetValue(name, out value);
                if (value.ValueKind != JsonValueKind.String && !SdkErrors)
                    return Text($"{name}은(는) 글자로 꼭 적어야 함", true);
            }
            return await next(request, stop);
        };

    // SDK가 하는 대로 두고 견줄 때
    static bool SdkErrors =>
        Environment.GetEnvironmentVariable("SDK_ERRORS") is not null;

    static string Find(string customerId, string orderNo)
    {
        var file = Environment.GetEnvironmentVariable("ORDERS_FILE")
            ?? "../orders.json";
        using var orders = JsonDocument.Parse(File.ReadAllText(file));
        foreach (var order in orders.RootElement.EnumerateArray())
        {
            if (order.GetProperty("order_no").GetString() == orderNo
                && order.GetProperty("customer_id").GetString() == customerId)
                return order.GetRawText();
        }
        throw new NotFound($"{customerId}의 주문 가운데 {orderNo}이(가) 없음");
    }

    /// <summary>모델이 고칠 수 있는 실패는 문장으로, 나머지는 정한 한 줄로만.</summary>
    static CallToolResult Guard(string tool, Func<string> work)
    {
        try
        {
            return Text(work());
        }
        catch (NotFound error)
        {
            return Text(error.Message, isError: true);
        }
        catch (Exception error) when (!SdkErrors)
        {
            // 까닭은 서버 로그(표준 오류)에만 남긴다
            Console.Error.WriteLine(error);
            return Text($"Error executing tool {tool}", isError: true);
        }
    }

    // 예외로 던지면 SDK가 앞에 영어 문장을 붙이므로 결과를 직접 만든다
    static CallToolResult Text(string text, bool isError = false) => new()
    {
        Content = [new TextContentBlock { Text = text }],
        IsError = isError,
    };

    sealed class NotFound(string message) : Exception(message);
}
