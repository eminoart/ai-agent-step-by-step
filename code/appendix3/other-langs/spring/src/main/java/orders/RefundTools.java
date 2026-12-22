package orders;

import io.modelcontextprotocol.spec.McpSchema.CallToolResult;
import org.springframework.ai.mcp.annotation.McpTool;
import org.springframework.ai.mcp.annotation.McpToolParam;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;
import tools.jackson.databind.ObjectMapper;

/** 돈이 나가는 도구. refund 프로필로 띄울 때만 생긴다. */
@Component
@Profile("refund")
class RefundTools {
    private final RefundDesk desk;
    private final ObjectMapper json;

    RefundTools(RefundDesk desk, ObjectMapper json) {
        this.desk = desk;
        this.json = json;
    }

    @McpTool(name = "refund",
            description = "신청 하나를 환불한다."
                    + " 고객의 결제 수단으로 돈이 나간다.",
            annotations = @McpTool.McpAnnotations(idempotentHint = true))
    CallToolResult refund(
            @McpToolParam(description = "모델이 아니라 코드가 적는 값")
            String idempotency_key,
            @McpToolParam(description = "예: R-01") String request_id,
            @McpToolParam(description = "돌려받는 수량") int quantity,
            @McpToolParam(description = "변심, 하자, 오배송, 출고 전 취소")
            String reason,
            @McpToolParam(description = "환불할 금액(원)") long amount) {
        var request = new RefundDesk.Request(
                request_id, quantity, reason, amount);
        return Guard.run("refund",
                () -> desk.refund(idempotency_key, request));
    }

    @McpTool(name = "find_refund",
            description = "멱등성 키로 처리된 환불을 찾는다.",
            annotations = @McpTool.McpAnnotations(readOnlyHint = true))
    CallToolResult findRefund(
            @McpToolParam(description = "환불할 때 보낸 키")
            String idempotency_key) {
        return Guard.run("find_refund", () -> json.writeValueAsString(
                desk.find(idempotency_key)));
    }

    @McpTool(name = "list_refunds",
            description = "환불한 기록을 모두 본다.",
            annotations = @McpTool.McpAnnotations(readOnlyHint = true))
    CallToolResult listRefunds() {
        return Guard.run("list_refunds",
                () -> json.writeValueAsString(desk.all()));
    }
}
