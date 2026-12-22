package orders;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.HexFormat;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;
import tools.jackson.databind.JsonNode;

/** 6장의 승인 지문과 8장의 멱등성 키. 파이썬과 같은 값이 나와야 한다. */
final class Fingerprint {
    /** 파이썬 json.dumps(ensure_ascii=False, sort_keys=True)와 같은 글. */
    static String canonical(JsonNode value) {
        if (value.isArray()) {
            return StreamSupport.stream(value.spliterator(), false)
                    .map(Fingerprint::canonical)
                    .collect(Collectors.joining(", ", "[", "]"));
        }
        if (value.isObject()) {
            return value.propertyNames().stream()
                    .sorted(Fingerprint::byCodePoint)
                    .map(key -> quote(key) + ": "
                            + canonical(value.get(key)))
                    .collect(Collectors.joining(", ", "{", "}"));
        }
        return value.isString() ? quote(value.asString())
                : value.toString(); // 숫자, true, false, null
    }

    /** String.compareTo는 UTF-16 순서라 확장 한자와 이모지에서 다르다. */
    static int byCodePoint(String a, String b) {
        return Arrays.compareUnsigned(
                a.getBytes(StandardCharsets.UTF_8),
                b.getBytes(StandardCharsets.UTF_8));
    }

    static String quote(String text) {
        var out = new StringBuilder("\"");
        for (char c : text.toCharArray()) {
            switch (c) {
                case '"' -> out.append("\\\"");
                case '\\' -> out.append("\\\\");
                case '\n' -> out.append("\\n");
                case '\r' -> out.append("\\r");
                case '\t' -> out.append("\\t");
                case '\b' -> out.append("\\b");
                case '\f' -> out.append("\\f");
                default -> out.append(c < 0x20
                        ? "\\u%04x".formatted((int) c) : c);
            }
        }
        return out.append('"').toString();
    }

    static String sha256(String text) {
        try {
            var digest = MessageDigest.getInstance("SHA-256");
            return HexFormat.of().formatHex(
                    digest.digest(text.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException error) {
            throw new IllegalStateException(error);
        }
    }

    static String orderKey(String requestId, String sku) {
        if (requestId == null || requestId.isEmpty()
                || sku == null || sku.isEmpty()) {
            throw new IllegalArgumentException("키의 재료가 비어 있음");
        }
        return requestId + "/" + sku;
    }

    private Fingerprint() {}
}
