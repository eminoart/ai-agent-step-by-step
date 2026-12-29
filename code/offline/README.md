# 인터넷이 없는 회사 PC에 예제 옮기기

인터넷이 되는 PC에서 한 폴더에 모으고, 그 폴더만 옮겨 설치합니다. 0~12장과 부록의 예제를 한 번에 옮깁니다. 장마다 `uv.lock`은 다르지만 함께 쓰는 패키지의 판이 모두 같아 한 폴더로 합칠 수 있습니다. 판이 갈리면 모으기가 오류로 멈춥니다.

## 시험한 것과 하지 못한 것

| 받는 PC | 모으기 | 설치와 실행 |
|---|---|---|
| Linux x86_64(glibc 2.28 이상용) | 됨 | 됨(glibc 2.39에서만) |
| Windows x86_64 | 됨. 소스 묶음 없이 모두 wheel | **못 함.** wheel을 풀어 빠진 것이 없는지만 봄 |
| macOS arm64 | 됨. 위와 같음 | **못 함.** 위와 같음 |

- 회사의 실제 분리망이 아니라, Linux에서 네트워크를 끊고(`unshare`) 빈 홈 폴더와 빈 uv 캐시로 시험했습니다(2026-12-29, uv 0.11.32).
- 사내 모델은 정해 둔 답만 주는 가짜 서버입니다. Ollama와 모델 파일을 옮기는 일은 해 보지 않았습니다.
- 모으기는 Linux에서만 돌려 봤습니다.

## 1. 모으기(인터넷이 되는 PC)

`code/`에서 받는 PC에 맞춰 `windows`, `linux`, `mac` 가운데 하나를 고릅니다. 모으는 PC와 달라도 됩니다.
```console
uv run --no-project offline/collect.py windows --to ../offline-kit
```

| 들어 있는 것 | 하는 일 | 크기(Windows용) |
|---|---|---|
| `uv.exe`(Linux와 macOS는 `uv`) | 설치 도구 | 77MB |
| `python/` | Python 3.12.13 | 22MB |
| `wheels/` | 패키지 56개(uv 포함) | 52MB |
| `examples.zip` | 예제 전체. `.env`와 `.env.bak` 같은 사본, 부록 1을 실습하며 생긴 `work/`는 넣지 않음 | 29MB |
| `requirements.txt` | 패키지의 이름, 판, 해시 | 0.1MB |
| `install.py`, `manifest.csv` | 설치하기, 반입 목록 | 0.1MB보다 작음 |

모두 합쳐 Windows용 179MB, Linux용 175MB, macOS용 147MB였습니다(2026-12-29, 공개 저장소의 예제로 잼).

## 2. 반입 목록

모으기가 `manifest.csv`를 함께 만듭니다. 파일마다 종류, 이름, 버전, 바이트, SHA-256, 출처가 있어 그대로 낼 수 있습니다. 목록 파일의 SHA-256은 화면에 나옵니다. 신청서에 적어 두면 목록이 바뀌었는지도 알 수 있습니다. 라이선스와 취약점은 넣지 않았으므로 회사가 요구하면 따로 확인합니다.

옮긴 뒤 목록과 대조만 하려면:
```console
python3.12 install.py --check --to 아무이름
```
대조는 옮기는 사이의 변화를 찾습니다. 처음 받은 파일이 안전하다는 뜻은 아닙니다.

## 3. 설치하기(인터넷이 없는 PC)

옮긴 폴더에서 실행합니다. Python이 없어도 됩니다.
```console
export PATH="$PWD:$PATH"
uv python install 3.12 --offline --no-bin --mirror "file://$PWD/python"
uv run --offline --no-project --python 3.12 install.py --to ../agent-book
```
Linux에서 `Permission denied`가 나오면 옮기다가 실행 권한이 빠진 것입니다. `chmod +x uv`를 먼저 합니다(재현해 확인함).

Windows PowerShell에서는 이렇게 적습니다(**시험하지 않음**).
```console
$env:Path = "$PWD;$env:Path"
$here = $PWD.Path -replace '\\', '/'
uv python install 3.12 --offline --no-bin --mirror "file:///$here/python"
uv run --offline --no-project --python 3.12 install.py --to ../agent-book
```

그다음은 책과 같은 명령을 씁니다. 새 터미널에서는 `PATH`를 다시 넣습니다.
```console
cd ../agent-book/code/ch00
uv run python -m agentkit.check
uv run python evals/ch00_replay.py
uv run pytest -q
```

### uv를 쓸 수 없는 회사

회사가 설치해 준 Python 3.12만 있으면 됩니다. `uv`와 `python/`은 쓰지 않지만 반입 목록과 맞춰야 하므로 폴더에서 빼지 않습니다.
```console
python3.12 install.py --pip --to ../agent-book
cd ../agent-book/code/ch00
source .venv/bin/activate
python -m agentkit.check
```
- Windows에서는 `py -3.12 install.py --pip --to ../agent-book`과 `.venv\Scripts\Activate.ps1`(시험하지 않음).
- 책의 명령에서 `uv run`을 빼고 실행합니다. 장을 옮길 때마다 그 장의 `.venv`를 켭니다.
- 모든 장에 합친 목록을 설치하므로, 그 장이 쓰지 않는 패키지도 들어갑니다. 판은 `uv.lock`과 같습니다.

## 4. 사내 모델 주소로 바꾸기

`code/appendix2/src/agentkit/llm.py`의 `LOCAL_URL` 한 줄을 사내 주소로 바꿉니다. 환경 변수로는 바뀌지 않습니다. `OLLAMA_HOST`는 모델 서버를 띄우는 쪽의 설정이고 이 예제는 읽지 않습니다.
```console
AGENT_MODEL=qwen3.5:4b uv run python -m mulpure.tasks.rules E105 "아내가 출산했어요. 휴가 며칠 써요?" --live
```
Ollama에서 쓰는 이름(`모델:크기`)일 때만 이 주소로 갑니다. 다른 장에는 `LocalLLM`이 없습니다. 인증이나 회사 인증서가 있는 서버는 부록 2에 적은 대로 코드를 고쳐야 합니다. 가짜 서버는 `10.20.0.5`라는 시험용 주소에 두었습니다.

## 겪은 문제

| 증상 | 원인 | 해결 |
|---|---|---|
| `uv sync`가 Python을 받다가 `dns error` | Python도 인터넷에서 받습니다 | `--mirror "file://…"`로 옮긴 파일에서 설치 |
| Python이 있어도 패키지를 받다가 `dns error` | `uv.lock`에는 인터넷 주소가 적혀 있습니다. `--find-links`를 줘도 `uv sync`만으로는 설치되지 않습니다 | `uv pip install --no-index --find-links`로 먼저 설치하고 `uv sync --locked`로 맞춥니다. `install.py`가 합니다 |
| `editables was not found` | 예제를 설치할 때만 쓰는 도구(`hatchling`과 그것이 부르는 `editables` 등)는 `uv.lock`에 없습니다 | `collect.py`의 `BUILD_TOOLS`에 적어 함께 모읍니다 |
| Linux에서 `pip download --platform win_amd64`로 모으면 `pywin32`와 `colorama`가 빠짐 | "Windows에서만"이라는 조건을 모으는 PC의 OS로 판단합니다 | `uv pip compile --python-platform`으로 받는 PC의 목록을 먼저 만듭니다 |
| `Ignoring existing virtual environment linked to non-existent Python interpreter` | 다른 PC의 `.venv`를 복사했습니다. 그 안에는 원래 PC의 Python 위치가 적혀 있습니다 | `.venv`는 옮기지 않고 받는 PC에서 만듭니다 |

## 다시 시험하기

```console
offline/_test/try.sh /새/작업/폴더
```
`_output/`을 모두 다시 만듭니다. Linux에서만 됩니다.

실습용 비밀번호나 API 키가 묶음에 들어가지 않는지는 따로 봅니다(`code/`에서).
```console
uv run --no-project --with pytest==9.2.0 pytest -q offline/_test
```

| 출력 | 내용 |
|---|---|
| `01-collect.txt` | 세 OS용으로 모으기 |
| `02-without-kit.txt` | 준비 없이 실패 |
| `03-install.txt` | 설치, 0장의 확인 명령, 다시 보기, 시험 |
| `04-inside-model.txt` | 사내 주소로 바꿔 부르기(가짜 서버) |
| `05-pip.txt` | uv 없이 |
| `06-all-tests.txt` | 모든 장의 시험 |
| `07-other-os.txt` | Windows와 macOS용 묶음, 바뀐 파일 찾기 |
