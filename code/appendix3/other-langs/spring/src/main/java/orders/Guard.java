package orders;

import io.modelcontextprotocol.spec.McpSchema.CallToolResult;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

/** 도구가 모델에 보낼 글을 한곳에서 정한다. */
final class Guard {
    private static final Logger log = LoggerFactory.getLogger(Guard.class);

    /** 모델이 읽고 고칠 수 있는 실패. 글이 모델에 그대로 간다. */
    static class Rejected extends RuntimeException {
        Rejected(String message) {
            super(message);
        }
    }

    /** 거절은 문장으로, 나머지 예외는 정한 한 줄로만 보낸다. */
    static CallToolResult run(String tool, Supplier<String> work) {
        // 스프링 AI가 하는 대로 두고 견줄 때
        if (System.getenv("SDK_ERRORS") != null) {
            return result(work.get(), false);
        }
        try {
            return result(work.get(), false);
        } catch (Rejected error) {
            return result(error.getMessage(), true);
        } catch (RuntimeException error) {
            log.error("{} 실패", tool, error); // 까닭은 서버 로그에만
            return result("Error executing tool " + tool, true);
        }
    }

    // 예외로 던지면 스프링 AI가 같은 글을 두 번 붙이므로 결과를 직접 만든다
    private static CallToolResult result(String text, boolean isError) {
        return CallToolResult.builder()
                .addTextContent(text).isError(isError).build();
    }

    private Guard() {}
}
