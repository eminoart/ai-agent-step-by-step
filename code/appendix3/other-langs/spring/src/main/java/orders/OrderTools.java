package orders;

import io.modelcontextprotocol.spec.McpSchema.CallToolResult;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.springframework.ai.mcp.annotation.McpTool;
import org.springframework.ai.mcp.annotation.McpToolParam;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** 주문 조회 도구 하나. 3장 servers/orders.py와 같은 일을 한다. */
@Component
class OrderTools {
    private final ObjectMapper json;
    private final Path file;

    OrderTools(ObjectMapper json, @Value("${orders.file}") String file) {
        this.json = json;
        // 스프링이 Path로 바꾸면 ../로 시작하는 경로를 읽지 못한다
        this.file = Path.of(file);
    }

    @McpTool(name = "get_order",
            description = "주문 하나의 상태, 운송장 번호, 결제 금액을 본다.",
            annotations = @McpTool.McpAnnotations(readOnlyHint = true))
    CallToolResult getOrder(
            @McpToolParam(description = "고객 번호. 예: C101")
            String customer_id,
            @McpToolParam(description = "주문 번호. 예: MO-26001")
            String order_no) {
        return Guard.run("get_order", () -> find(customer_id, order_no));
    }

    private String find(String customerId, String orderNo) {
        for (JsonNode order : json.readTree(readFile())) {
            if (order.get("order_no").asString().equals(orderNo)
                    && order.get("customer_id").asString()
                            .equals(customerId)) {
                return order.toString();
            }
        }
        throw new Guard.Rejected(customerId + "의 주문 가운데 "
                + orderNo + "이(가) 없음");
    }

    private String readFile() {
        try {
            return Files.readString(file);
        } catch (IOException error) {
            throw new UncheckedIOException(error);
        }
    }
}
