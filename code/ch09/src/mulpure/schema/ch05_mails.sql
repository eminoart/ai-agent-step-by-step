CREATE TABLE partners (
    partner_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);

CREATE TABLE partner_prices (
    partner_id TEXT NOT NULL REFERENCES partners (partner_id),
    sku TEXT NOT NULL REFERENCES products (sku),
    unit_price INTEGER NOT NULL,
    PRIMARY KEY (partner_id, sku)
);

CREATE TABLE partner_orders (
    po_no TEXT PRIMARY KEY,
    partner_id TEXT NOT NULL REFERENCES partners (partner_id),
    sku TEXT NOT NULL REFERENCES products (sku),
    quantity INTEGER NOT NULL,
    due_on TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE mails (
    mail_id TEXT PRIMARY KEY,
    sender TEXT NOT NULL,
    subject TEXT NOT NULL,
    received_on TEXT NOT NULL,
    body TEXT NOT NULL
);

CREATE TABLE mail_work (
    work_id INTEGER PRIMARY KEY,
    mail_id TEXT NOT NULL REFERENCES mails (mail_id),
    kind TEXT NOT NULL,
    text TEXT NOT NULL
);
