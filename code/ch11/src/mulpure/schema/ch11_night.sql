CREATE TABLE services (
    service TEXT PRIMARY KEY,
    team TEXT NOT NULL,
    core INTEGER NOT NULL,
    usual_rate REAL NOT NULL
);

CREATE TABLE oncall (
    team TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id)
);

-- 점검 수치가 평소와 달랐던 때만 적음. error_rate가 비면 점검도 멈춘 것
CREATE TABLE service_events (
    event_id INTEGER PRIMARY KEY,
    service TEXT NOT NULL REFERENCES services (service),
    began_at TEXT NOT NULL,
    ended_at TEXT NOT NULL,
    error_rate REAL
);

CREATE TABLE reports (
    report_id TEXT PRIMARY KEY,
    received_at TEXT NOT NULL,
    channel TEXT NOT NULL,
    -- 고객과 매장 직원이 쓴 글. 연락처가 섞일 수 있음
    body TEXT NOT NULL
);

-- 고칠 때도 덧붙임. 마지막 줄이 지금 분류
CREATE TABLE labels (
    label_id INTEGER PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES reports (report_id),
    service TEXT NOT NULL REFERENCES services (service),
    severity TEXT NOT NULL,
    sure INTEGER NOT NULL,
    team TEXT NOT NULL,
    labeled_by TEXT NOT NULL
);

-- 당직자를 깨운 기록. joined_to가 있으면 앞의 호출에 붙인 것
CREATE TABLE calls (
    call_id INTEGER PRIMARY KEY,
    report_id TEXT NOT NULL REFERENCES reports (report_id),
    -- 신고: 그 접수의 장애. 알림: 처리가 멈춰 남은 접수가 있음
    kind TEXT NOT NULL,
    service TEXT NOT NULL,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    called_at TEXT NOT NULL,
    message TEXT NOT NULL,
    called_by TEXT NOT NULL,
    joined_to INTEGER REFERENCES calls (call_id)
);

-- 앞 호출에 붙인 신고를 당직자에게 보낸 메시지. 전화처럼 울리지 않음(모의)
CREATE TABLE quiet_messages (
    message_id INTEGER PRIMARY KEY,
    call_id INTEGER NOT NULL REFERENCES calls (call_id),
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    body TEXT NOT NULL
);
