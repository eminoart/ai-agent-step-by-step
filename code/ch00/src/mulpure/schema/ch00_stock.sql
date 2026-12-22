CREATE TABLE products (
    sku TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    option_name TEXT NOT NULL,
    category TEXT NOT NULL,
    pack_size INTEGER NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE stock (
    sku TEXT NOT NULL REFERENCES products (sku),
    warehouse TEXT NOT NULL,
    on_hand INTEGER NOT NULL,
    reserved INTEGER NOT NULL,
    PRIMARY KEY (sku, warehouse)
);
