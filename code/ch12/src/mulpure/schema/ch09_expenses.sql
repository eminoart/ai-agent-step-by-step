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

-- 확정한 판정은 빠뜨린 코드가 있어도 데이터베이스가 막는다
CREATE TRIGGER findings_keep_insert BEFORE INSERT ON findings
WHEN EXISTS (
    SELECT 1 FROM findings
    WHERE charge_id = NEW.charge_id AND confirmed_by IS NOT NULL
)
BEGIN SELECT RAISE(ABORT, '이미 확정한 항목'); END;

CREATE TRIGGER findings_keep_update BEFORE UPDATE ON findings
WHEN OLD.confirmed_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, '이미 확정한 항목'); END;

CREATE TRIGGER findings_keep_delete BEFORE DELETE ON findings
WHEN OLD.confirmed_by IS NOT NULL
BEGIN SELECT RAISE(ABORT, '이미 확정한 항목'); END;
