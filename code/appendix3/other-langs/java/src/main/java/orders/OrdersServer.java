package orders;

import io.modelcontextprotocol.json.McpJsonDefaults;
import io.modelcontextprotocol.server.McpServer;
import io.modelcontextprotocol.server.transport.StdioServerTransportProvider;
import io.modelcontextprotocol.spec.McpSchema.CallToolResult;
import io.modelcontextprotocol.spec.McpSchema.TextContent;
import io.modelcontextprotocol.spec.McpSchema.Tool;
import java.util.List;

/** 2025-11-25판까지의 서버. */
public final class OrdersServer {
    public static void main(String[] args) {
        var transport = new StdioServerTransportProvider(
                McpJsonDefaults.getMapper());
        var tool = Tool.builder(Orders.TOOL, Orders.INPUT)
                .description(Orders.DESCRIPTION).build();
        McpServer.sync(transport)
                .serverInfo("mulpure-orders", "1.0.0")
                .toolCall(tool, (exchange, request) -> {
                    try {
                        var answer = Orders.answer(request.arguments());
                        return CallToolResult.builder()
                                .content(List.of(
                                        new TextContent(answer.text())))
                                .isError(answer.isError()).build();
                    } catch (Exception error) {
                        throw new RuntimeException(error);
                    }
                })
                .build();
    }
}
