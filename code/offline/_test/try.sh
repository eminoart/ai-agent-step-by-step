#!/bin/bash
# 끊긴 환경에서 처음부터 설치하고 시험한 출력을 _output에 남긴다.
#   try.sh 새-작업-폴더     (Linux x86_64, uv와 Python 3.12가 있는 PC)
set -u
CODE=$(cd "$(dirname "$0")/../.." && pwd)
TEST=$CODE/offline/_test
OUT=$CODE/offline/_output
WORK=$(realpath -m "$1")
mkdir "$WORK" || exit 1
mkdir "$WORK"/home{1,2,3}

. "$TEST/say.sh"

# 1. 모으기. 여기만 인터넷을 쓴다
cd "$CODE"
{
  say "uv run --no-project offline/collect.py linux --to $WORK/offline-kit"
  say "uv run --no-project offline/collect.py windows --to $WORK/kit-windows"
  say "uv run --no-project offline/collect.py mac --to $WORK/kit-mac"
} 2>&1 | sed "s#$WORK#..#" > "$OUT/01-collect.txt"
cp -r ch00 "$WORK/plain"; rm -rf "$WORK/plain/.venv"
cd "$WORK"

# 2. 준비 없이
"$TEST/no_network.sh" "$WORK/home1" TEST="$TEST" bash -c '
. "$TEST/say.sh"
PATH=$PWD/offline-kit:$PATH
say cat /proc/net/dev
cd plain
echo "# Python도 패키지도 없음"
say uv sync
uv python install -q 3.12 --no-bin --offline \
  --mirror "file://$PWD/../offline-kit/python"
echo "# Python만 옮겨 설치한 뒤"
say uv sync
' > "$OUT/02-without-kit.txt" 2>&1

# 3. 모아 온 폴더로 설치
"$TEST/no_network.sh" "$WORK/home2" TEST="$TEST" bash -c '
. "$TEST/say.sh"
cd offline-kit
say "export PATH=\"\$PWD:\$PATH\""
say "uv python install 3.12 --offline --no-bin --mirror \"file://\$PWD/python\""
say uv run --offline --no-project --python 3.12 \
  install.py --to ../agent-book
say cd ../agent-book/code/ch00
say uv run python -m agentkit.check
say uv run python evals/ch00_replay.py
say uv run pytest -q
' > "$OUT/03-install.txt" 2>&1

# 4. 사내 모델 주소로 바꿔 부르기. 모델은 가짜 서버
"$TEST/no_network.sh" "$WORK/home2" TEST="$TEST" bash -c '
. "$TEST/say.sh"
PATH=$PWD/offline-kit:$PATH
uv run --offline --no-project --python 3.12 \
  python "$TEST/fake_model.py" 10.20.0.5 2> server.log &
sleep 2
cd agent-book/code/appendix2
say "sed -i s/127.0.0.1:11434/10.20.0.5:11434/ src/agentkit/llm.py"
say "grep -n ^LOCAL_URL src/agentkit/llm.py"
say "AGENT_MODEL=qwen3.5:4b uv run python -m mulpure.tasks.rules E105 \
\"아내가 출산했어요. 휴가 며칠 써요?\" --live"
kill %1
echo "# 가짜 서버가 받은 요청"
cat ../../../server.log
' > "$OUT/04-inside-model.txt" 2>&1

# 5. uv 없이 pip으로. 회사가 설치해 둔 Python 3.12만 쓴다
KEEP=$(readlink -f /usr/bin/python3.12) \
"$TEST/no_network.sh" "$WORK/home3" TEST="$TEST" bash -c '
. "$TEST/say.sh"
cd offline-kit
say python3.12 install.py --pip --to ../agent-book-pip
say cd ../agent-book-pip/code/ch00
say source .venv/bin/activate
say python -m agentkit.check
say pytest -q
' > "$OUT/05-pip.txt" 2>&1

# 6. 모든 장의 시험
"$TEST/no_network.sh" "$WORK/home2" TEST="$TEST" bash -c '
. "$TEST/say.sh"
PATH=$PWD/offline-kit:$PATH
cd agent-book/code
sed -i s/10.20.0.5:11434/127.0.0.1:11434/ appendix2/src/agentkit/llm.py
for lock in */uv.lock; do
  cd "${lock%/uv.lock}"
  echo "${lock%/uv.lock}: $(uv run pytest -q 2>&1 | tail -1)"
  cd ..
done
' > "$OUT/06-all-tests.txt" 2>&1

# 7. 다른 OS의 묶음. 설치는 못 하고 빠진 것이 없는지만 본다
{
  echo '$ ls kit-windows/wheels | grep win_amd64'
  ls kit-windows/wheels | grep win_amd64
  echo
  for pair in windows:x86_64-pc-windows-msvc mac:aarch64-apple-darwin
  do
    name=${pair%%:*}
    echo "# $name: 파일만 풀어 보기(실행해 본 것은 아님)"
    uv pip install --no-index --find-links "kit-$name/wheels" \
      --require-hashes -r "kit-$name/requirements.txt" \
      --python-version 3.12 --python-platform "${pair#*:}" \
      --target "unpacked-$name" 2>&1 | grep Installed
  done
  echo
  echo '# 파일 하나를 바꿔 놓고 대조하기'
  echo x >> offline-kit/requirements.txt
  /usr/bin/python3.12 offline-kit/install.py --check --to nowhere 2>&1
} > "$OUT/07-other-os.txt"
