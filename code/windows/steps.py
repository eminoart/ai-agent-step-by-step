"""돌려 볼 명령. 책에 실린 것 가운데 키 없이 되는 것만 옮겼다.

묶음 하나는 새로 복사한 장 폴더에서 차례대로 실행한다.
- ps: PowerShell에 그대로 넣을 명령. rc는 마지막 명령의 종료 코드
- serve: 켜 둔 채 주소를 열어 보고 끈다
- cut: 편집기로 지우는 줄을 대신 지운다
- same: 파일이 처음과 같은지
- info: 견주지 않고 적기만 한다
"""

LONG = 1500  # 시험과 설치에 주는 시간(초). 나머지는 300초


def ps(text, rc=0, limit=300, **more):
    return {"kind": "ps", "text": text, "rc": rc, "limit": limit, **more}


def tests(text="uv run pytest -q", rc=0):
    return ps(text, rc, LONG, tests=True)


def info(text, limit=300):
    return ps(text, None, limit, info=True)


def answer(source, target, run):
    """직접 쓰는 파일에 완성본을 넣고 확인 명령을 돌린다."""
    return ps(f"cp {source} {target}\n{run}")


def serve(text, url, find):
    return {"kind": "serve", "text": text, "url": url, "find": find,
            "limit": 90}


def same(path):
    return {"kind": "same", "text": f"{path}이 처음과 같은가",
            "path": path}


def cut(path, first, last, has):
    """책에서 손으로 지우는 줄을 지운다."""
    return {"kind": "cut", "text": f"{path}의 {first}~{last}행 지우기",
            "path": path, "first": first, "last": last, "has": has}


def each(text):
    """줄마다 따로 적는다. 어느 명령이 막혔는지 바로 보인다."""
    return [ps(line) for line in text.strip().splitlines()]


INSPECT = ("npx -y @modelcontextprotocol/inspector@2.20.0 --cli "
           "http://127.0.0.1:8802/mcp --transport http --method ")
RUN = "uv run python -m "

# (폴더, 묶음 이름, 할 일)
GROUPS = [
    ("ch00", "윈도우 확인", [
        info("$PSVersionTable.PSVersion.ToString()\n"
             "Get-ExecutionPolicy\nuv --version"),
        info('uv run python -c "import locale, sys; '
             'print(sys.version, locale.getencoding(), '
             'sys.stdout.encoding, sys.getfilesystemencoding())"', LONG),
        info("foreach ($n in 'cp', 'mv', 'grep', 'tail', 'sed', 'export', "
             "'chmod', 'source', 'curl', 'python3.12', 'npx', 'java', "
             "'mvn', 'node', 'dotnet', 'ollama', 'git') "
             "{ $c = Get-Command $n -ErrorAction SilentlyContinue "
             "| Select-Object -First 1; "
             "if ($c) { \"$n 있음 $($c.CommandType)\" } "
             "else { \"$n 없음\" } }"),
        ps("uv run python -c \"import sys; print(sys.argv[1:])\" "
           "\"할머니가 돌아가셨어요. 휴가 며칠?\" '점검 끝' E103"),
        ps('$env:CHECK_NOTE = "한글 값"\n'
           'uv run python -c "import os; print(os.environ[\'CHECK_NOTE\'])"'),
        ps('echo "하나" > one.txt\ncp one.txt two.txt\nmv two.txt three.txt\n'
           "Get-Content three.txt"),
        info("cp one.txt two.txt\nmv one.txt two.txt"),
        ps("cp three.txt four.txt\nmv -Force three.txt four.txt\n"
           "Get-Content four.txt"),
        info('uv run python -c "print(\'한글\')" > note.txt\n'
             "Get-Content note.txt\n"
             'uv run python -c "print(open(\'note.txt\', \'rb\').read())"'),
        info(".venv\\Scripts\\Activate.ps1\n"
             'python -c "import sys; print(sys.prefix != sys.base_prefix)"'),
    ]),
    ("ch00", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each(f"{RUN}agentkit.check\nuv run python evals/ch00_replay.py"),
    ]),
    ("ch01", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each(RUN + 'mulpure.tasks.stock "대나무 도마 큰 거 몇 개 남았어요?"\n'
              "uv run python evals/ch01_loops.py"),
        ps("cp src/agentkit/loop.py loop.done\n"
           "cp src/mulpure/tasks/stock.py stock.done"),
        info("mv loop.done src/agentkit/loop.py"),
        ps("cp src/agentkit/loop.py loop.done\n"
           "cp loop.done src/agentkit/loop.py\n"
           "cp stock.done src/mulpure/tasks/stock.py"),
        same("src/agentkit/loop.py"), same("src/mulpure/tasks/stock.py"),
    ]),
    ("ch02", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each(RUN + 'mulpure.tasks.rules E103 '
              '"할머니가 돌아가셨어요. 휴가 며칠 쓸 수 있어요?"\n'
              "uv run python _steps/2-answer-only/evals/ch02_answer_only.py\n"
              "uv run python evals/ch02_rules.py\n"
              "uv run python evals/ch02_coverage.py"),
        ps("cp _steps/3-my-task/evals/mine.jsonl evals/mine.jsonl\n"
           "uv run python evals/ch02_my_task.py"),
    ]),
    ("ch03", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each("uv run python _steps/1-two-teams/two_teams.py\n"
              "uv run python _steps/2-stdout-log/try_noisy.py\n"
              + RUN + "agentkit.check\n"
              + RUN + 'mulpure.tasks.orders C102 '
              '"MO-26005 언제 와요? 연락은 000-0000-2002로 주세요."\n'
              "uv run python evals/ch03_connect.py\n"
              "uv run python evals/ch03_private.py"),
        {**serve(RUN + "mulpure.servers.orders --http 8802",
                 "http://127.0.0.1:8802/mcp", ""),
         "then": [INSPECT + "tools/list",
                  INSPECT + "tools/call --tool-name get_order "
                  "--tool-arg customer_id=C102 "
                  "--tool-arg order_no=MO-26004"],
         "needs": "npx"},
    ]),
    ("ch03", "직접 써 보기", [
        answer(f"_steps/3-my-tool/src/mulpure/{path}", f"src/mulpure/{path}",
               "uv run python _steps/3-my-tool/call_tool.py count_pieces "
               "customer_id=C102 order_no=MO-26005")
        for path in ("servers/orders.py", "tasks/orders.py")
    ]),
    ("ch04", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each("uv run python _steps/1-tool-lists/compare_lists.py\n"
              + RUN + "mulpure.tasks.inquiries Q-102\n"
              "uv run python evals/ch04_tools.py"),
        info("Select-String 'Q-105.*\"passed\": false' "
             "_output/ch04-tools-drafts.jsonl -Encoding utf8 "
             "| Select-Object -Last 1"),
        *each("uv run python evals/ch04_judged.py\n"
              "uv run python _steps/5-lost-request/lost_request.py Q-208\n"
              "uv run python evals/ch04_context.py"),
    ]),
    ("ch04", "직접 써 보기", [
        ps("cp src/mulpure/tasks/inquiries.py inquiries.done\n"
           "cp _steps/6-own-tool/inquiries.py "
           "src/mulpure/tasks/inquiries.py"),
        tests("uv run pytest -q tests/test_inquiries.py", rc=1),
        ps("cp inquiries.done src/mulpure/tasks/inquiries.py"),
        same("src/mulpure/tasks/inquiries.py"),
        tests("uv run pytest -q tests/test_inquiries.py"),
        ps("uv run python _steps/3-call-tools/call_tools.py"),
    ]),
    ("ch05", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        ps("uv run python _steps/2-fooled-model/fooled.py"),
        ps("uv run python evals/ch05_attacks.py", limit=LONG),
    ]),
    ("ch05", "직접 써 보기", [
        ps("cp src/agentkit/trust.py trust.done\n"
           "cp _steps/3-own-limit/trust.py src/agentkit/trust.py"),
        tests("uv run pytest -q tests/test_trust.py tests/test_mails.py",
              rc=1),
        ps("cp trust.done src/agentkit/trust.py"),
        same("src/agentkit/trust.py"),
    ]),
    ("ch06", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        answer("_steps/2-coupon/src/mulpure/tasks/coupon_policy.py",
               "src/mulpure/tasks/coupon_policy.py",
               "uv run python _steps/2-coupon/try_coupon.py"),
        *each("uv run python _steps/1-loose-approval/compare.py\n"
              "uv run python evals/ch06_refunds.py"),
    ]),
    ("ch06", "승인하고 이어 하기", each(
        RUN + "mulpure.tasks.refunds reset\n"
        + RUN + "mulpure.tasks.refunds start R-01\n"
        + RUN + "agentkit.approve\n"
        + RUN + "agentkit.approve 1 --yes --by E103\n"
        + RUN + "mulpure.tasks.refunds resume R-01\n"
        + RUN + "mulpure.tasks.refunds start R-08\n"
        + RUN + "agentkit.approve\n"
        + RUN + 'agentkit.approve 2 --no '
        '"고객은 두 묶음만 돌려보낸다고 함" --by E103\n'
        + RUN + "mulpure.tasks.refunds resume R-08\n"
        # 있던 데이터베이스를 지우고 다시 만드는지
        + RUN + "mulpure.tasks.refunds reset")),
    ("ch07", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each("uv run python evals/ch07_access.py --direct\n"
              "uv run python _steps/1-server-auth/try_tokens.py"),
        answer("_steps/3-my-check/src/mulpure/servers/my_check.py",
               "src/mulpure/servers/my_check.py",
               "uv run python _steps/3-my-check/try_my_check.py"),
        *each("uv run python _steps/2-pass-token/pass_token.py\n"
              "uv run python evals/ch07_access.py"),
        ps("uv run python evals/ch07_short_prompt.py", limit=LONG),
    ]),
    ("ch07", "서버의 비교 지워 보기", [
        ps("uv run python _steps/4-refuse/ask_server.py"),
        ps("cp src/mulpure/servers/accounts.py accounts.done"),
        cut("src/mulpure/servers/accounts.py", 36, 37, "token.subject"),
        ps("uv run python _steps/4-refuse/ask_server.py"),
        ps("cp accounts.done src/mulpure/servers/accounts.py"),
        same("src/mulpure/servers/accounts.py"),
        ps("uv run python _steps/4-refuse/ask_server.py"),
    ]),
    ("ch07", "승인하고 이어 하기", each(
        RUN + "mulpure.tasks.access reset\n"
        + RUN + "mulpure.tasks.access start A-10\n"
        + RUN + "agentkit.approve\n"
        + RUN + "agentkit.approve 1 --yes --by E104\n"
        + RUN + "mulpure.tasks.access resume A-10\n"
        + RUN + "agentkit.approve 2 --yes --by E103\n"
        + RUN + "mulpure.tasks.access resume A-10\n"
        + RUN + "mulpure.tasks.access audit\n"
        + RUN + "mulpure.tasks.access start A-15")),
    ("ch08", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each("uv run python _steps/1-wrong-key/wrong_key.py"),
        answer("_steps/3-my-once/src/mulpure/tasks/notice_once.py",
               "src/mulpure/tasks/notice_once.py",
               "uv run python _steps/3-my-once/try_once.py"),
        *each("uv run python evals/ch08_faults.py\n"
              "uv run python evals/ch08_model.py\n"
              "uv run python _steps/5-together/show.py"),
    ]),
    ("ch08", "꺼진 뒤 이어 하기", [
        *each(RUN + "mulpure.tasks.purchase reset\n"
              + RUN + "mulpure.tasks.purchase start P-01\n"
              + RUN + "agentkit.approve 1 --yes --by E101"),
        ps("uv run python _steps/2-die/die.py", rc=1),
        *each(RUN + "mulpure.tasks.purchase orders\n"
              + RUN + "mulpure.tasks.purchase resume P-01\n"
              + RUN + "mulpure.tasks.purchase orders"),
    ]),
    ("ch08", "세트 발주 취소", each(
        RUN + "mulpure.tasks.purchase reset\n"
        + RUN + "mulpure.tasks.purchase start P-06 --fake\n"
        + RUN + "agentkit.approve 1 --yes --by E101\n"
        + RUN + "mulpure.tasks.purchase resume P-06 --fake\n"
        + RUN + 'agentkit.approve 2 --no '
        '"칫솔꽂이를 다른 상품으로 바꾸기로 함" --by E101\n'
        + RUN + "mulpure.tasks.purchase resume P-06 --fake\n"
        + RUN + "mulpure.tasks.purchase cancel P-06\n"
        + RUN + "mulpure.tasks.purchase cancel P-06 --yes --by E101\n"
        + RUN + "mulpure.tasks.purchase orders")),
    ("ch09", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        answer("_steps/2-weekend/src/mulpure/expense_rules.py",
               "src/mulpure/expense_rules.py",
               "uv run python _steps/2-weekend/run_rule.py B13"),
        ps("uv run python _steps/1-by-person/by_person.py"),
        ps("uv run python evals/ch09_confirm.py", limit=LONG),
    ]),
    ("ch09", "판정하고 확정하기", each(
        RUN + "mulpure.tasks.expenses reset\n"
        + RUN + "mulpure.tasks.expenses start P03\n"
        + RUN + "mulpure.tasks.expenses show P03\n"
        + RUN + "mulpure.tasks.expenses confirm P03 --by 정재무\n"
        + RUN + "mulpure.tasks.expenses show P03")),
    ("ch10", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        answer("_steps/1-odd-values/src/mulpure/tasks/vendor_policy.py",
               "src/mulpure/tasks/vendor_policy.py",
               "uv run python _steps/1-odd-values/run_check.py"),
        ps("uv run python evals/ch10_fooled.py"),
        ps("uv run python evals/ch10_split.py", limit=LONG),
    ]),
    ("ch10", "승인하고 이어 하기", each(
        RUN + "mulpure.tasks.vendors reset\n"
        + RUN + "mulpure.tasks.vendors start V-01\n"
        + RUN + "agentkit.approve 1\n"
        + RUN + "agentkit.approve 1 --yes --by E103\n"
        + RUN + "mulpure.tasks.vendors resume V-01")),
    ("ch11", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        ps("uv run python evals/ch11_flood.py", limit=LONG),
        tests("uv run pytest _steps/1-my-bundle -q", rc=1),
        # 책의 '터미널 두 개로 멈추기'를 프로그램이 대신 한다
        ps("uv run python evals/ch11_switch.py", limit=LONG),
        ps("uv run python evals/ch11_change.py", limit=LONG),
    ]),
    ("ch11", "밤새 돌리기", each(
        RUN + "mulpure.tasks.night reset\n"
        + RUN + "mulpure.tasks.night run\n"
        + RUN + "agentkit.tracing show night-N-02\n"
        + RUN + "agentkit.tracing audit\n"
        + RUN + 'agentkit.limits stop --by E104 --why "결제 점검"\n'
        + RUN + 'agentkit.limits go --by E104 --why "점검 끝"\n'
        + RUN + "mulpure.tasks.night reset")),
    ("ch12", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        answer("_steps/1-car-rule/src/mulpure/tasks/car_rule.py",
               "src/mulpure/tasks/car_rule.py",
               "uv run python _steps/1-car-rule/try_cars.py"),
        ps("uv run python evals/ch12_rooms.py --set confirm", limit=LONG),
        *each("uv run python evals/ch12_devices.py\n"
              + RUN + "mulpure.check_table"),
        ps(RUN + "agentkit.delegation my-job.toml", rc=1),
    ]),
    ("ch12", "옮기고 되돌리기", each(
        RUN + "mulpure.tasks.rooms reset\n"
        + RUN + "mulpure.tasks.rooms start RQ-10 --fake MT-089:RM-401\n"
        + RUN + "mulpure.tasks.rooms undo 1 --by E107\n"
        + RUN + "mulpure.tasks.rooms start RQ-09 --fake MT-077:RM-202\n"
        + RUN + "agentkit.approve 1 --yes --by E107\n"
        + RUN + "mulpure.tasks.rooms resume RQ-09 --fake -\n"
        + RUN + "mulpure.tasks.rooms undo 2 --by E107 --later 30\n"
        + RUN + "agentkit.tracing audit")),
    ("ch12", "지켜보기 표", each(
        RUN + "mulpure.tasks.rooms reset\n"
        + RUN + "mulpure.tasks.rooms start RQ-10 --fake MT-089:RM-401\n"
        + RUN + "mulpure.tasks.rooms start RQ-09 --fake MT-077:RM-202\n"
        + RUN + "mulpure.tasks.rooms shadow")),
    ("appendix1", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each(RUN + "safe reset\n" + RUN + "safe leak\n"
              + RUN + "safe find\n" + RUN + "safe split"),
        ps(RUN + "safe open 에이전트 people/vault.json", rc=1),
        *each(RUN + "safe open 에이전트 shared/handover.md\n"
              + RUN + "safe account\n" + RUN + "safe orders"),
        ps(RUN + "safe rotate --die-after 2", rc=9),
        *each(RUN + "safe status\n" + RUN + "safe rotate\n"
              + RUN + "safe check"),
        ps(RUN + "safe wrong-order", rc=1),
        answer("_steps/1-needs-change/practice/needs_change.py",
               "practice/needs_change.py",
               "uv run python practice/try_it.py"),
    ]),
    ("appendix2", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each(RUN + "mulpure.show_routes\n"
              "uv run python _steps/1-same-shape/same_shape.py\n"
              "uv run python evals/appendix2_models.py"),
        answer("_steps/2-my-choose/src/mulpure/my_choose.py",
               "src/mulpure/my_choose.py",
               "uv run python _steps/2-my-choose/try_my_choose.py"),
    ]),
    ("appendix3", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        ps("uv run python _steps/1-crash/crash.py"),
        answer("_steps/2-amount-limit/src/mulpure/my_rule.py",
               "src/mulpure/my_rule.py",
               "uv run python _steps/2-amount-limit/try_my_rule.py"),
        *each(RUN + "mulpure.tasks.refunds reset\n"
              + RUN + "mulpure.tasks.refunds start R-01\n"
              + RUN + "mulpure.tasks.refunds start R-08"),
        serve(RUN + "mulpure.refund_web",
              "http://127.0.0.1:8000/login", "로그인"),
        *each(RUN + "agentkit.approve 1 --yes --by E103\n"
              + RUN + "mulpure.refund_worker --once"),
    ]),
    ("appendix4", "책의 명령", [
        ps("uv sync", limit=LONG, quiet=True), tests(),
        *each('uv run python evals/appendix4_show.py "말없이 자르기" t08 1\n'
              "uv run python _steps/1-four-shapes/show_shapes.py\n"
              'uv run python evals/appendix4_show.py '
              '"집계와 안내까지" t08 1\n'
              "uv run python evals/appendix4_logs.py\n"
              "uv run python evals/appendix4_logs.py "
              "--model gemini-3.5-flash-lite\n"
              "uv run python evals/appendix4_local.py --model gemma4:e4b"),
        answer("_steps/2-my-jumps/src/mulpure/my_jumps.py",
               "src/mulpure/my_jumps.py",
               "uv run python _steps/2-my-jumps/try_my_jumps.py"),
    ]),
    (".", "인터넷 없는 PC로 옮기기", [
        ps("uv run --no-project offline/collect.py {system} "
           "--to ../offline-kit", limit=LONG, varies=True),
        ps("cd ../offline-kit\n{path}\n{here}\n"
           "uv python install 3.12 --offline --no-bin "
           "--mirror \"{file}$here/python\"\n"
           "uv run --offline --no-project --python 3.12 "
           "install.py --to ../agent-book\n"
           "cd ../agent-book/code/ch00\n"
           + RUN + "agentkit.check", limit=LONG, varies=True),
    ]),
]
