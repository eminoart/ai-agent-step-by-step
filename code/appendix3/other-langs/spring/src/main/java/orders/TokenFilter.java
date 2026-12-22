package orders;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Profile;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/** 에이전트 전용 토큰을 확인한다. 누구를 대신하는지는 모른다(7장). */
@Component
@Profile("refund")
class TokenFilter extends OncePerRequestFilter {
    private final byte[] expected;

    TokenFilter(@Value("${refund.token}") String token) {
        if (token.length() < 32) { // 비었거나 짧으면 켜지지 않는다
            throw new IllegalArgumentException("REFUND_TOKEN은 32자 이상");
        }
        expected = ("Bearer " + token).getBytes(StandardCharsets.UTF_8);
    }

    @Override
    protected void doFilterInternal(
            HttpServletRequest request, HttpServletResponse response,
            FilterChain chain) throws ServletException, IOException {
        String given = request.getHeader("Authorization");
        // equals와 달리 맞은 글자 수에 따라 걸리는 시간이 달라지지 않는다
        if (given == null || !MessageDigest.isEqual(
                expected, given.getBytes(StandardCharsets.UTF_8))) {
            response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
            return;
        }
        chain.doFilter(request, response);
    }
}
