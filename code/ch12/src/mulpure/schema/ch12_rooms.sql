CREATE TABLE rooms (
    room_id TEXT PRIMARY KEY,
    floor TEXT NOT NULL,
    seats INTEGER NOT NULL,
    equipment TEXT
);

CREATE TABLE meetings (
    meeting_id TEXT PRIMARY KEY,
    -- 제목은 모델에 보내지 않는다
    title TEXT NOT NULL,
    team TEXT NOT NULL,
    room_id TEXT NOT NULL REFERENCES rooms (room_id),
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    people INTEGER NOT NULL,
    needs TEXT,
    booked_on TEXT NOT NULL,
    memo TEXT
);

CREATE TABLE attendees (
    meeting_id TEXT NOT NULL REFERENCES meetings (meeting_id),
    address TEXT NOT NULL,
    -- 예약한 사람이 적은 구분: 사내, 외부
    side TEXT NOT NULL
);

CREATE TABLE room_requests (
    request_id TEXT PRIMARY KEY,
    team TEXT NOT NULL,
    room_id TEXT NOT NULL REFERENCES rooms (room_id),
    day TEXT NOT NULL,
    message TEXT NOT NULL
);

-- 총무 담당이 같은 신청을 직접 처리한 결정. 그림자 실행과 견준다
CREATE TABLE office_moves (
    request_id TEXT PRIMARY KEY REFERENCES room_requests (request_id),
    meeting_id TEXT,
    room_id TEXT,
    asked_first TEXT NOT NULL
);

-- 옮긴 이력. 되돌려도 줄은 남는다
CREATE TABLE room_changes (
    change_id INTEGER PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    meeting_id TEXT NOT NULL REFERENCES meetings (meeting_id),
    old_room TEXT NOT NULL,
    new_room TEXT NOT NULL,
    changed_at TEXT NOT NULL,
    undone_at TEXT,
    undone_by TEXT,
    -- 옮기기 전부터 원래 방에서 겹쳐 있던 회의. 띄어 적는다
    clashed_with TEXT
);

-- 이미 보낸 알림. 고치거나 지울 수 없다
CREATE TABLE room_notices (
    notice_id INTEGER PRIMARY KEY,
    change_id INTEGER NOT NULL REFERENCES room_changes (change_id),
    address TEXT NOT NULL,
    side TEXT NOT NULL,
    body TEXT NOT NULL,
    sent_at TEXT NOT NULL
);
CREATE TRIGGER room_notices_no_update BEFORE UPDATE ON room_notices
BEGIN SELECT RAISE(ABORT, '보낸 알림은 고칠 수 없음'); END;
CREATE TRIGGER room_notices_no_delete BEFORE DELETE ON room_notices
BEGIN SELECT RAISE(ABORT, '보낸 알림은 거둘 수 없음'); END;
