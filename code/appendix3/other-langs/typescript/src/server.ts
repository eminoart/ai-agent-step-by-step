// 주문 조회 도구 하나를 가진 MCP 서버. 3장 servers/orders.py와 같은 일을 한다.
import { readFile } from "node:fs/promises";
import { McpServer } from "@modelcontextprotocol/server";
import { serveStdio } from "@modelcontextprotocol/server/stdio";
import * as z from "zod/v4";

type Order = { order_no: string; customer_id: string };
type Result = {
  content: { type: "text"; text: string }[];
  isError?: boolean;
};

const text = (value: string, isError = false): Result => ({
  content: [{ type: "text", text: value }],
  isError,
});

class NotFound extends Error {}

async function getOrder(
  customerId: string, orderNo: string,
): Promise<Result> {
  const file = process.env.ORDERS_FILE ?? "../orders.json";
  const orders: Order[] = JSON.parse(await readFile(file, "utf-8"));
  const order = orders.find(
    (o) => o.order_no === orderNo && o.customer_id === customerId,
  );
  if (!order) {
    throw new NotFound(`${customerId}의 주문 가운데 ${orderNo}이(가) 없음`);
  }
  return text(JSON.stringify(order));
}

/** 모델이 고칠 수 있는 실패는 문장으로, 나머지는 정한 한 줄로만 보낸다. */
async function guard(
  tool: string, work: () => Promise<Result>,
): Promise<Result> {
  if (process.env.SDK_ERRORS) return work(); // SDK가 하는 대로 두고 견줄 때
  try {
    return await work(); // await가 없으면 비동기 예외가 새어 나간다
  } catch (error) {
    if (error instanceof NotFound) return text(error.message, true);
    console.error(error); // 까닭은 서버 로그(표준 오류)에만 남긴다
    return text(`Error executing tool ${tool}`, true);
  }
}

serveStdio(() => {
  const server = new McpServer({ name: "mulpure-orders", version: "1.0.0" });
  server.registerTool(
    "get_order",
    {
      description: "주문 하나의 상태, 운송장 번호, 결제 금액을 본다.",
      inputSchema: z.object({
        customer_id: z.string().describe("고객 번호. 예: C101"),
        order_no: z.string().describe("주문 번호. 예: MO-26001"),
      }),
      annotations: { readOnlyHint: true },
    },
    ({ customer_id, order_no }) =>
      guard("get_order", () => getOrder(customer_id, order_no)),
  );
  return server;
});
