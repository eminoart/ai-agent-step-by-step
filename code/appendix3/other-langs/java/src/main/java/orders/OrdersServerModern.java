package orders;

import io.modelcontextprotocol.json.McpJsonDefaults;
import io.modelcontextprotocol.modern.McpSchema.CallToolResult;
import io.modelcontextprotocol.modern.McpSchema.Implementation;
import io.modelcontextprotocol.modern.McpSchema.TextContent;
import io.modelcontextprotocol.modern.McpSchema.Tool;
import io.modelcontextprotocol.modern.server.McpRequestContext;
import io.modelcontextprotocol.modern.server.McpServer;
import io.modelcontextprotocol.modern.server.McpSyncResponse;
import io.modelcontextprotocol.modern.server.feature.McpSyncTool;
import io.modelcontextprotocol.modern.server.feature.McpSyncToolRepository;
import io.modelcontextprotocol.modern.server.feature.ToolsFeature;
import io.modelcontextprotocol.modern.server.feature.ToolsPage;
import io.modelcontextprotocol.modern.server.transport.StdioMcpTransport;
import java.util.List;

/** 2026-07-28판 서버. 이 API는 3.0 전까지 바뀔 수 있다고 적혀 있다. */
public final class OrdersServerModern implements McpSyncToolRepository {
    private final McpSyncTool tool = McpSyncTool.of(
            Tool.builder(Orders.TOOL, Orders.INPUT)
                    .description(Orders.DESCRIPTION).build(),
            (context, request) -> {
                try {
                    var answer = Orders.answer(request.arguments());
                    return McpSyncResponse.result(CallToolResult.builder()
                            .addContent(TextContent.builder(
                                    answer.text()).build())
                            .isError(answer.isError()).build());
                } catch (Exception error) {
                    throw new RuntimeException(error);
                }
            });

    @Override
    public ToolsPage list(McpRequestContext context, String cursor) {
        return ToolsPage.of(List.of(tool.definition()));
    }

    @Override
    public McpSyncTool find(McpRequestContext context, String name) {
        return Orders.TOOL.equals(name) ? tool : null;
    }

    public static void main(String[] args) {
        var server = McpServer.builder()
                .serverInfo(Implementation.builder(
                        "mulpure-orders", "1.0.0").build())
                .feature(ToolsFeature.ofSync(new OrdersServerModern()))
                .build();
        new StdioMcpTransport(server, McpJsonDefaults.getMapper())
                .start().block();
    }
}
