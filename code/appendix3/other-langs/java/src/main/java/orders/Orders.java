package orders;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Map;
import tools.jackson.core.type.TypeReference;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** 주문 조회 도구 하나. 두 판의 서버가 함께 쓴다. */
final class Orders {
    static final String TOOL = "get_order";
    static final String DESCRIPTION =
            "주문 하나의 상태, 운송장 번호, 결제 금액을 본다.";
    private static final ObjectMapper JSON = new ObjectMapper();

    // Map.of는 켤 때마다 순서가 달라질 수 있어 도구 설명이 흔들린다
    static final Map<String, Object> INPUT = JSON.readValue("""
            {"type": "object",
             "properties": {
               "customer_id": {"type": "string",
                 "description": "고객 번호. 예: C101"},
               "order_no": {"type": "string",
                 "description": "주문 번호. 예: MO-26001"}},
             "required": ["customer_id", "order_no"]}""",
            new TypeReference<>() {});

    record Answer(String text, boolean isError) {}

    static final class NotFound extends RuntimeException {
        NotFound(String message) {
            super(message);
        }
    }

    interface Work {
        String run() throws Exception;
    }

    static Answer answer(Map<String, Object> args) throws Exception {
        return guard(() -> getOrder(
                (String) args.get("customer_id"),
                (String) args.get("order_no")));
    }

    static String getOrder(String customerId, String orderNo)
            throws Exception {
        String file = System.getenv()
                .getOrDefault("ORDERS_FILE", "../orders.json");
        JsonNode orders = JSON.readTree(Files.readString(Path.of(file)));
        for (JsonNode order : orders) {
            if (order.get("order_no").asString().equals(orderNo)
                    && order.get("customer_id").asString()
                            .equals(customerId)) {
                return order.toString();
            }
        }
        throw new NotFound(customerId + "의 주문 가운데 "
                + orderNo + "이(가) 없음");
    }

    /** 모델이 고칠 수 있는 실패는 문장으로, 나머지는 정한 한 줄로만 보낸다. */
    static Answer guard(Work work) throws Exception {
        try {
            return new Answer(work.run(), false);
        } catch (NotFound error) {
            return new Answer(error.getMessage(), true);
        } catch (Exception error) {
            // SDK가 하는 대로 두고 견줄 때
            if (System.getenv("SDK_ERRORS") != null) throw error;
            error.printStackTrace(); // 까닭은 서버 로그(표준 오류)에만 남긴다
            return new Answer("Error executing tool " + TOOL, true);
        }
    }

    private Orders() {}
}
