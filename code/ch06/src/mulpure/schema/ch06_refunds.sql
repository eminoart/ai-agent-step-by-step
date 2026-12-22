CREATE TABLE purchases (
    order_no TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    sku TEXT NOT NULL REFERENCES products (sku),
    quantity INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    status TEXT NOT NULL,
    delivered_on TEXT
);

CREATE TABLE refund_requests (
    request_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    order_no TEXT NOT NULL REFERENCES purchases (order_no),
    requested_on TEXT NOT NULL,
    inspection TEXT NOT NULL,
    message TEXT NOT NULL
);

-- 실제로 돈이 나간 기록. 신청 하나에 환불은 한 번
CREATE TABLE refunds (
    request_id TEXT PRIMARY KEY,
    order_no TEXT NOT NULL REFERENCES purchases (order_no),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    amount INTEGER NOT NULL CHECK (amount > 0),
    reason TEXT NOT NULL
);
