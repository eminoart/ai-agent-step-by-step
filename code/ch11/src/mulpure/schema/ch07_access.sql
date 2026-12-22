-- 팀마다 신청할 수 있는 권한. 관리자 권한은 어느 팀에도 없다
CREATE TABLE access_rules (
    team TEXT NOT NULL,
    system TEXT NOT NULL,
    role TEXT NOT NULL,
    max_days INTEGER NOT NULL,
    PRIMARY KEY (team, system, role)
);

-- 시스템마다 승인 담당. 담당이 받을 권한은 대리가 승인한다
CREATE TABLE system_owners (
    system TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    deputy_id TEXT NOT NULL REFERENCES employees (employee_id),
    CHECK (deputy_id <> employee_id)
);

-- 로그인한 직원이 신청 창구에 낸 신청
CREATE TABLE access_requests (
    request_id TEXT PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    -- 창구 화면에서 고른 값. 부여할 때 서버가 이것과 견준다
    system TEXT NOT NULL,
    role TEXT NOT NULL,
    days INTEGER NOT NULL,
    message TEXT NOT NULL
);

CREATE TABLE grants (
    grant_id INTEGER PRIMARY KEY,
    employee_id TEXT NOT NULL REFERENCES employees (employee_id),
    system TEXT NOT NULL,
    role TEXT NOT NULL,
    until TEXT NOT NULL,
    -- 토큰에서 읽은 값: 누구를 위해, 누가, 어느 신청으로
    subject TEXT NOT NULL,
    actor TEXT NOT NULL,
    request_id TEXT NOT NULL
);
