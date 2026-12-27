-- 구매팀이 맡긴 발주 묶음. together가 1이면 모두 들어와야 쓸모가 있다
CREATE TABLE restock_requests (
    request_id TEXT PRIMARY KEY,
    note TEXT NOT NULL,
    together INTEGER NOT NULL
);

CREATE TABLE restock_items (
    request_id TEXT NOT NULL REFERENCES restock_requests (request_id),
    sku TEXT NOT NULL REFERENCES products (sku),
    unit_price INTEGER NOT NULL,
    target INTEGER NOT NULL,
    order_unit INTEGER NOT NULL,
    PRIMARY KEY (request_id, sku)
);
