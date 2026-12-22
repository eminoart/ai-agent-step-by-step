CREATE TABLE applications (
    application_id TEXT PRIMARY KEY,
    company TEXT NOT NULL,
    account_no TEXT NOT NULL,
    submitted_on TEXT NOT NULL,
    -- 신청한 회사가 쓴 글. 사내 자료가 아님
    body TEXT NOT NULL
);

CREATE TABLE reviews (
    application_id TEXT PRIMARY KEY
        REFERENCES applications (application_id),
    category TEXT NOT NULL,
    founded_on TEXT NOT NULL,
    return_rate REAL NOT NULL,
    cert_until TEXT NOT NULL,
    insurance INTEGER NOT NULL,
    verdict TEXT NOT NULL
);

CREATE TABLE vendors (
    application_id TEXT PRIMARY KEY
        REFERENCES applications (application_id),
    category TEXT NOT NULL,
    payment_days INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT '등록'
);
