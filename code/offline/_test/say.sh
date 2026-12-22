# 명령을 적고 실행한 뒤, 실패했으면 종료 코드도 적는다
say() {
  echo "\$ $*"; eval "$*" 2>&1; local code=$?
  [ $code = 0 ] || printf '\n(종료 코드 %s)\n' "$code"
  echo
}
