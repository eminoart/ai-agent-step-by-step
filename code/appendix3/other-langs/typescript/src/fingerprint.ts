// 6장의 승인 지문과 8장의 멱등성 키. 파이썬과 같은 값이 나와야 한다.
import { createHash } from "node:crypto";

/** 파이썬 json.dumps(ensure_ascii=False, sort_keys=True)와 같은 글. */
export function canonical(value: unknown): string {
  if (Array.isArray(value)) {
    return `[${value.map(canonical).join(", ")}]`;
  }
  if (value !== null && typeof value === "object") {
    const items = Object.entries(value)
      .sort(([a], [b]) => byCodePoint(a, b))
      .map(([key, item]) => `${JSON.stringify(key)}: ${canonical(item)}`);
    return `{${items.join(", ")}}`;
  }
  return JSON.stringify(value);
}

/** 그냥 sort()는 UTF-16 순서라 확장 한자와 이모지에서 파이썬과 다르다. */
function byCodePoint(a: string, b: string): number {
  return Buffer.compare(Buffer.from(a), Buffer.from(b));
}

/** RFC 8785. 파이썬 지문과 띄어쓰기, 숫자, 키 순서가 다르다(견줄 때만 쓴다). */
export function rfc8785(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(rfc8785).join(",")}]`;
  if (value !== null && typeof value === "object") {
    const items = Object.entries(value)
      .sort(([a], [b]) => (a < b ? -1 : 1)) // UTF-16 순서
      .map(([key, item]) => `${JSON.stringify(key)}:${rfc8785(item)}`);
    return `{${items.join(",")}}`;
  }
  // 읽는 순간 다른 수로 바뀌었을 수 있다. 긴 번호는 글자로 받는다
  if (Number.isInteger(value) && !Number.isSafeInteger(value)) {
    throw new Error("2의 53제곱보다 큰 정수는 정확하지 않음");
  }
  return JSON.stringify(value);
}

export const sha256 = (text: string): string =>
  createHash("sha256").update(text, "utf8").digest("hex");

export function fingerprint(
  tool: string, args: unknown, version: string, reason: string,
): string {
  return sha256(canonical([tool, args, version, reason]));
}

export function orderKey(requestId: string, sku: string | null): string {
  if (!requestId || !sku) throw new Error("키의 재료가 비어 있음");
  return `${requestId}/${sku}`;
}
