#!/bin/bash
# 네트워크가 없는 상태에서 명령을 실행한다(Linux에서만).
#   no_network.sh 빈-HOME 명령...
# 새 네트워크 공간이라 자기 자신(lo)과만 통신한다. uv의 캐시도 비어 있다.
# 이미 설치된 Python은 가린다. KEEP에 적은 파일 하나만 남긴다.
export NEW_HOME=$1; shift
exec unshare -rnm bash -c '
python3 -c "
import fcntl, socket, struct
def set(code, *parts):
    request = struct.pack(*parts)
    fcntl.ioctl(socket.socket(), code, request)
# lo를 켜고, 시험용 사내 주소 10.20.0.5를 붙인다
set(0x8914, \"16sh14x\", b\"lo\", 0x41)
set(0x8916, \"16sHH4s8x\", b\"lo:1\", 2, 0, bytes([10, 20, 0, 5]))
"
for file in $(readlink -f /usr/bin/python3* /usr/local/bin/python3* \
    | sort -u); do
  [ "$file" = "$KEEP" ] || mount --bind /dev/null "$file"
done
exec env -i HOME="$NEW_HOME" PATH=/usr/bin:/bin LANG=C.UTF-8 "$@"
' no_network "$@"
