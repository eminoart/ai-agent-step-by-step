CREATE TABLE IF NOT EXISTS payments (
    order_no VARCHAR(20) PRIMARY KEY,
    paid BIGINT NOT NULL
);
CREATE TABLE IF NOT EXISTS refund_requests (
    request_id VARCHAR(20) PRIMARY KEY,
    order_no VARCHAR(20) NOT NULL REFERENCES payments (order_no)
);
-- 실제로 돈이 나간 기록. 신청 하나에 환불은 한 번
CREATE TABLE IF NOT EXISTS refunds (
    refund_no BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    request_id VARCHAR(20) NOT NULL UNIQUE,
    order_no VARCHAR(20) NOT NULL REFERENCES payments (order_no),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    amount BIGINT NOT NULL CHECK (amount > 0),
    reason VARCHAR(20) NOT NULL
);
-- 처리한 요청의 멱등성 키와 그때 보낸 결과
CREATE TABLE IF NOT EXISTS refund_keys (
    idempotency_key VARCHAR(100) PRIMARY KEY,
    request_id VARCHAR(20) NOT NULL REFERENCES refunds (request_id),
    result VARCHAR(500) NOT NULL
);

-- 6장의 신청에서 셋만 옮김. R-31은 R-08과 같은 주문의 두 번째 신청
MERGE INTO payments VALUES ('MO-24101', 84000), ('MO-24102', 36000),
    ('MO-24108', 65000);
MERGE INTO refund_requests VALUES ('R-01', 'MO-24101'),
    ('R-02', 'MO-24102'), ('R-08', 'MO-24108'), ('R-31', 'MO-24108');
