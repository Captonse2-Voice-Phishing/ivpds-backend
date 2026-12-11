package com.ivpds.auth;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.ivpds.MailpitConfig;
import com.ivpds.MinioConfig;
import com.ivpds.TestcontainersConfig;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.boot.test.web.client.TestRestTemplate;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpEntity;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.jdbc.core.JdbcTemplate;

/**
 * Registration with {@code ivpds.registration.require-approval=true} (closed beta on AWS), over real HTTP against the
 * real application and a real PostgreSQL. The default mode (sign in right after registering) is covered by
 * {@link AuthFlowIntegrationTest}.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = {
        "ivpds.registration.require-approval=true",
        "ivpds.bootstrap.admin.email=approver@ivpds.test",
        "ivpds.bootstrap.admin.password=" + RegistrationApprovalIntegrationTest.ADMIN_PASSWORD,
})
@Import({TestcontainersConfig.class, MailpitConfig.class, MinioConfig.class})
class RegistrationApprovalIntegrationTest {

    static final String ADMIN_PASSWORD = "admin-password-1";
    private static final String PASSWORD = "correct-horse-1";

    @Autowired
    private TestRestTemplate rest;
    @Autowired
    private JdbcTemplate jdbc;

    @Test
    void registerCreatesLockedAccountWithoutTokens() {
        String email = uniqueEmail("pending");

        ResponseEntity<JsonNode> response = register(email);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
        JsonNode body = response.getBody();
        assertThat(body.get("code").asText()).isEqualTo("ACCOUNT_PENDING_APPROVAL");
        assertThat(body.get("user").get("email").asText()).isEqualTo(email);
        assertThat(body.has("accessToken")).isFalse();
        assertThat(body.has("refreshToken")).isFalse();

        String status = jdbc.queryForObject("select status from users where email = ?", String.class, email);
        assertThat(status).isEqualTo("LOCKED");
        Integer refreshTokens = jdbc.queryForObject(
                "select count(*) from refresh_tokens t join users u on u.id = t.user_id where u.email = ?",
                Integer.class, email);
        assertThat(refreshTokens).isZero();
    }

    @Test
    void pendingAccountCannotSignInUntilAnAdministratorUnlocksIt() {
        String email = uniqueEmail("approve");
        String userId = register(email).getBody().get("user").get("id").asText();

        ResponseEntity<JsonNode> beforeApproval = login(email, PASSWORD);
        assertThat(beforeApproval.getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);
        assertThat(beforeApproval.getBody().get("code").asText()).isEqualTo("ACCOUNT_LOCKED");

        String adminToken = login("approver@ivpds.test", ADMIN_PASSWORD).getBody().get("accessToken").asText();
        ResponseEntity<JsonNode> unlock = rest.exchange("/api/v1/admin/users/" + userId + "/status", HttpMethod.PATCH,
                new HttpEntity<>(Map.of("status", "ACTIVE"), headers(adminToken)), JsonNode.class);
        assertThat(unlock.getStatusCode()).isEqualTo(HttpStatus.OK);

        ResponseEntity<JsonNode> afterApproval = login(email, PASSWORD);
        assertThat(afterApproval.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(afterApproval.getBody().get("accessToken").asText()).isNotBlank();
    }

    @Test
    void pendingAccountWithWrongPasswordStillGetsInvalidCredentials() {
        String email = uniqueEmail("wrong");
        register(email);

        ResponseEntity<JsonNode> response = login(email, "not-the-password");

        // The locked state is only revealed once the password is right, as for any locked account.
        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
        assertThat(response.getBody().get("code").asText()).isEqualTo("INVALID_CREDENTIALS");
    }

    @Test
    void duplicateEmailIsStillRejected() {
        String email = uniqueEmail("dup");
        register(email);

        ResponseEntity<JsonNode> response = register(email.toUpperCase());

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.CONFLICT);
        assertThat(response.getBody().get("code").asText()).isEqualTo("EMAIL_ALREADY_REGISTERED");
    }

    @Test
    void bootstrapAdministratorIsNotAffectedByApproval() {
        ResponseEntity<JsonNode> response = login("approver@ivpds.test", ADMIN_PASSWORD);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.OK);
    }

    private static String uniqueEmail(String prefix) {
        return prefix + "-" + UUID.randomUUID() + "@example.com";
    }

    private ResponseEntity<JsonNode> register(String email) {
        return post("/api/v1/auth/register", Map.of("email", email, "password", PASSWORD, "fullName", "Beta User"));
    }

    private ResponseEntity<JsonNode> login(String email, String password) {
        return post("/api/v1/auth/login", Map.of("email", email, "password", password));
    }

    private ResponseEntity<JsonNode> post(String path, Object body) {
        return rest.exchange(path, HttpMethod.POST, new HttpEntity<>(body, headers(null)), JsonNode.class);
    }

    private static HttpHeaders headers(String bearerToken) {
        HttpHeaders headers = new HttpHeaders();
        headers.setContentType(MediaType.APPLICATION_JSON);
        if (bearerToken != null) {
            headers.setBearerAuth(bearerToken);
        }
        return headers;
    }
}
