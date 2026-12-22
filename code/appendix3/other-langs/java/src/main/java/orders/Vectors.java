package orders;

import java.io.FileDescriptor;
import java.io.FileOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;

/** vectors.json의 입력으로 계산한 값을 한 줄에 하나씩 찍는다. */
public final class Vectors {
    private static final ObjectMapper JSON = new ObjectMapper();

    // System.out은 컴퓨터의 언어 설정을 따라 한글이 ?로 바뀔 수 있다
    private static final PrintStream OUT = new PrintStream(
            new FileOutputStream(FileDescriptor.out), true,
            StandardCharsets.UTF_8);

    public static void main(String[] args) {
        JsonNode cases = JSON.readTree(Path.of(args[0]));
        for (JsonNode c : cases.get("fingerprint")) {
            var body = JSON.createArrayNode();
            body.add(c.get("tool"));
            body.add(JSON.readTree(c.get("args_json").asString()));
            body.add(c.get("policy_version"));
            body.add(c.get("reason"));
            print(c.get("name").asString(),
                    Fingerprint.sha256(Fingerprint.canonical(body)),
                    // 견줄 값: 라이브러리의 함수를 그대로 썼을 때
                    Fingerprint.sha256(JSON.writeValueAsString(body)));
        }
        for (JsonNode c : cases.get("order_key")) {
            String request = c.get("request_id").asString();
            String sku = c.get("sku").isNull()
                    ? null : c.get("sku").asString();
            String value = null;
            try {
                value = Fingerprint.orderKey(request, sku);
            } catch (IllegalArgumentException error) {
                // 재료가 비면 만들지 않는다
            }
            print("키: " + c.get("name").asString(),
                    value, request + "/" + sku);
        }
    }

    private static void print(String name, String value, String plain) {
        var row = JSON.createObjectNode();
        row.put("name", name).put("value", value).put("plain", plain);
        OUT.println(row);
    }
}
