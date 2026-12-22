// vectors.json의 입력으로 계산한 값을 한 줄에 하나씩 찍는다.
import { readFileSync } from "node:fs";
import { fingerprint, orderKey, rfc8785, sha256 } from "./fingerprint.ts";

const cases = JSON.parse(readFileSync(process.argv[2], "utf-8"));
for (const c of cases.fingerprint) {
  const args = JSON.parse(c.args_json);
  const value = fingerprint(c.tool, args, c.policy_version, c.reason);
  // 견줄 값: 언어가 주는 함수를 그대로 썼을 때
  const body = [c.tool, args, c.policy_version, c.reason];
  const plain = sha256(JSON.stringify(body));
  let rfc: string | null = null;
  try {
    rfc = sha256(rfc8785(body));
  } catch {} // 정확하지 않은 숫자는 받지 않는다
  console.log(JSON.stringify({ name: c.name, value, plain, rfc }));
}
for (const c of cases.order_key) {
  let value: string | null = null;
  try {
    value = orderKey(c.request_id, c.sku);
  } catch {} // 재료가 비면 만들지 않는다
  const plain = `${c.request_id}/${c.sku}`;
  console.log(JSON.stringify({ name: `키: ${c.name}`, value, plain }));
}
