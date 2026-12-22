CREATE TABLE customers (
    customer_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL,
    address TEXT NOT NULL
);

CREATE TABLE orders (
    order_no TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    ordered_on TEXT NOT NULL,
    status TEXT NOT NULL,
    tracking_no TEXT
);

CREATE TABLE order_items (
    order_no TEXT NOT NULL REFERENCES orders (order_no),
    sku TEXT NOT NULL REFERENCES products (sku),
    quantity INTEGER NOT NULL,
    unit_price INTEGER NOT NULL,
    PRIMARY KEY (order_no, sku)
);
