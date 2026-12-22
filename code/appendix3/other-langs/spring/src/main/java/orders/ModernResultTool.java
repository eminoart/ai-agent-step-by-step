package orders;

import io.modelcontextprotocol.modern.McpSchema.CallToolResult;
import io.modelcontextprotocol.modern.McpSchema.TextContent;
import org.springframework.ai.mcp.annotation.McpTool;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;

/** 함정 보기: 새 판의 결과 클래스는 옛 판 설정에서 오류를 성공으로 바꾼다. */
@Component
@Profile("trap")
class ModernResultTool {
    @McpTool(name = "always_fails", description = "언제나 실패한다.")
    CallToolResult alwaysFails() {
        return CallToolResult.builder()
                .addContent(TextContent.builder(
                        "Error executing tool always_fails").build())
                .isError(true).build();
    }
}
