CREATE TABLE inquiries (
    inquiry_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    subject TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE inquiry_messages (
    inquiry_id TEXT NOT NULL REFERENCES inquiries (inquiry_id),
    no INTEGER NOT NULL,
    sender TEXT NOT NULL,
    sent_on TEXT NOT NULL,
    text TEXT NOT NULL,
    PRIMARY KEY (inquiry_id, no)
);

CREATE TABLE reply_rules (
    rule_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL
);

CREATE TABLE reply_drafts (
    draft_id INTEGER PRIMARY KEY,
    inquiry_id TEXT NOT NULL REFERENCES inquiries (inquiry_id),
    body TEXT NOT NULL,
    evidence TEXT NOT NULL,
    created_at TEXT NOT NULL
);
