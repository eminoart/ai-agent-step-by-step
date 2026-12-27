CREATE TABLE charges (
    charge_id TEXT PRIMARY KEY,
    bundle_id TEXT NOT NULL,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    charged_on TEXT NOT NULL,
    shop TEXT NOT NULL,
    category TEXT NOT NULL,
    amount INTEGER NOT NULL,
    memo TEXT NOT NULL
);

CREATE TABLE receipts (
    charge_id TEXT PRIMARY KEY REFERENCES charges (charge_id),
    body TEXT NOT NULL
);

CREATE TABLE trips (
    trip_id TEXT PRIMARY KEY,
    bundle_id TEXT NOT NULL,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    region TEXT NOT NULL,
    start_on TEXT NOT NULL,
    end_on TEXT NOT NULL
);

-- 에이전트는 제안만 적는다. confirmed_by는 재무 담당자가 채운다
CREATE TABLE findings (
    charge_id TEXT PRIMARY KEY REFERENCES charges (charge_id),
    approval_no TEXT NOT NULL,
    paid INTEGER NOT NULL,
    note TEXT NOT NULL,
    verdict TEXT NOT NULL,
    confirmed_by TEXT
);
