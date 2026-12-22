package orders;

import java.util.List;
import org.springframework.context.annotation.Profile;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Isolation;
import org.springframework.transaction.annotation.Transactional;

/** 환불 기록. 같은 키의 요청은 한 번만 처리한다. */
@Repository
@Profile("refund")
class RefundDesk {
    private static final List<String> REASONS =
            List.of("변심", "하자", "오배송", "출고 전 취소");

    record Request(
            String requestId, int quantity, String reason, long amount) {}

    record Payment(String orderNo, long paid, long refunded) {}

    record Refund(String requestId, String orderNo, int quantity,
            long amount, String reason) {}

    record Found(boolean found, String result) {}

    record Done(String requestId, int quantity, String reason, long amount,
            String result) {
        boolean isFor(Request request) {
            return request.equals(
                    new Request(requestId, quantity, reason, amount));
        }
    }

    private final JdbcClient db;

    RefundDesk(JdbcClient db) {
        this.db = db;
    }

    /**
     * 환불과 키를 한 트랜잭션에 적는다. 하나만 남는 일이 없다.
     * MySQL과 MariaDB는 기본 격리 수준에서 잠근 뒤에도 앞의 환불이 보이지 않는다.
     */
    @Transactional(isolation = Isolation.READ_COMMITTED)
    String refund(String key, Request request) {
        if (key == null || key.isBlank()) {
            throw new Guard.Rejected("멱등성 키가 없음");
        }
        if (!REASONS.contains(request.reason())) {
            throw new Guard.Rejected("까닭은 " + REASONS + " 가운데 하나");
        }
        Payment payment = lockPayment(request.requestId());
        List<Done> before = done(key);
        if (!before.isEmpty()) {
            // 같은 요청이면 앞의 결과를 그대로 돌려준다
            if (before.getFirst().isFor(request)) {
                return before.getFirst().result();
            }
            throw new Guard.Rejected("같은 키를 다른 내용에 이미 씀");
        }
        if (isRefunded(request.requestId())) {
            throw new Guard.Rejected("이미 환불한 신청");
        }
        // 결제 시스템이 스스로 지키는 한도. 회사 정책은 모른다
        long left = payment.paid() - payment.refunded();
        if (request.quantity() <= 0 || request.amount() <= 0
                || request.amount() > left) {
            throw new Guard.Rejected("환불할 수 있는 금액은 " + left + "원");
        }
        db.sql("""
                INSERT INTO refunds
                    (request_id, order_no, quantity, reason, amount)
                VALUES (?, ?, ?, ?, ?)""")
                .params(request.requestId(), payment.orderNo(),
                        request.quantity(), request.reason(),
                        request.amount())
                .update();
        String result = "%s: %,d원 환불됨".formatted(
                request.requestId(), request.amount());
        db.sql("INSERT INTO refund_keys VALUES (?, ?, ?)")
                .params(key, request.requestId(), result).update();
        return result;
    }

    /** 주문의 결제 줄을 잠근다. 같은 주문의 환불은 차례로 처리된다. */
    private Payment lockPayment(String requestId) {
        String orderNo = db.sql(
                "SELECT order_no FROM refund_requests WHERE request_id = ?")
                .param(requestId).query(String.class).optional()
                .orElseThrow(() -> new Guard.Rejected("없는 신청"));
        long paid = db.sql(
                "SELECT paid FROM payments WHERE order_no = ? FOR UPDATE")
                .param(orderNo).query(Long.class).single();
        // 잠근 뒤에 더해야 먼저 끝난 환불이 들어간다
        long refunded = db.sql("""
                SELECT coalesce(sum(amount), 0) FROM refunds
                WHERE order_no = ?""")
                .param(orderNo).query(Long.class).single();
        return new Payment(orderNo, paid, refunded);
    }

    private List<Done> done(String key) {
        return db.sql("""
                SELECT r.request_id, quantity, reason, amount, result
                FROM refund_keys k
                JOIN refunds r ON r.request_id = k.request_id
                WHERE idempotency_key = ?""")
                .param(key).query(Done.class).list();
    }

    private boolean isRefunded(String requestId) {
        return db.sql("SELECT count(*) FROM refunds WHERE request_id = ?")
                .param(requestId).query(Long.class).single() > 0;
    }

    /** 답이 끊긴 쪽이 처리됐는지 물을 때 쓴다. */
    Found find(String key) {
        List<Done> before = done(key);
        return before.isEmpty() ? new Found(false, "")
                : new Found(true, before.getFirst().result());
    }

    List<Refund> all() {
        return db.sql("""
                SELECT request_id, order_no, quantity, amount, reason
                FROM refunds ORDER BY refund_no""")
                .query(Refund.class).list();
    }
}
