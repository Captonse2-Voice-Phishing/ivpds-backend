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
 * Administrator accounts requested through {@code POST /api/v1/auth/register-admin}, in the default mode where ordinary
 * accounts need no approval: an administrator account must wait for an active administrator even then.
 */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = {
        "ivpds.registration.require-approval=false",
        "ivpds.bootstrap.admin.email=first-admin@ivpds.test",
        "ivpds.bootstrap.admin.password=" + AdminRegistrationIntegrationTest.ADMIN_PASSWORD,
})
@Import({TestcontainersConfig.class, MailpitConfig.class, MinioConfig.class})
class AdminRegistrationIntegrationTest {

    static final String ADMIN_PASSWORD = "admin-password-1";
    private static final String PASSWORD = "correct-horse-1";

    @Autowired
    private TestRestTemplate rest;
    @Autowired
    private JdbcTemplate jdbc;

    @Test
    void adminAccountIsLockedAndHasNoTokens() {
        String email = uniqueEmail();

        ResponseEntity<JsonNode> response = registerAdmin(email);

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.ACCEPTED);
        assertThat(response.getBody().get("code").asText()).isEqualTo("ACCOUNT_PENDING_APPROVAL");
        assertThat(response.getBody().get("user").get("roles").toString()).isEqualTo("[\"ADMIN\"]");
        assertThat(response.getBody().has("accessToken")).isFalse();
        assertThat(jdbc.queryForObject("select status from users where email = ?", String.class, email))
                .isEqualTo("LOCKED");
        assertThat(login(email, PASSWORD).getBody().get("code").asText()).isEqualTo("ACCOUNT_LOCKED");
    }

    @Test
    void approvedAdminCanUseTheAdminApi() {
        String email = uniqueEmail();
        String id = registerAdmin(email).getBody().get("user").get("id").asText();

        assertThat(approve(id, token("first-admin@ivpds.test", ADMIN_PASSWORD)).getStatusCode())
                .isEqualTo(HttpStatus.OK);

        assertThat(users(token(email, PASSWORD)).getStatusCode()).isEqualTo(HttpStatus.OK);
    }

    @Test
    void ordinaryUserSignsInAtOnceButCannotApproveAnAdmin() {
        String userEmail = uniqueEmail();
        ResponseEntity<JsonNode> user = post("/api/v1/auth/register", account(userEmail));
        assertThat(user.getStatusCode()).isEqualTo(HttpStatus.CREATED);
        String adminId = registerAdmin(uniqueEmail()).getBody().get("user").get("id").asText();

        String userToken = user.getBody().get("accessToken").asText();

        assertThat(users(userToken).getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);
        assertThat(approve(adminId, userToken).getStatusCode()).isEqualTo(HttpStatus.FORBIDDEN);
    }

    @Test
    void existingAccountCannotBeTurnedIntoAnAdmin() {
        String email = uniqueEmail();
        post("/api/v1/auth/register", account(email));

        ResponseEntity<JsonNode> response = registerAdmin(email.toUpperCase());

        assertThat(response.getStatusCode()).isEqualTo(HttpStatus.CONFLICT);
        assertThat(response.getBody().get("code").asText()).isEqualTo("EMAIL_ALREADY_REGISTERED");
        assertThat(login(email, PASSWORD).getBody().get("user").get("roles").toString()).isEqualTo("[\"USER\"]");
    }

    private static String uniqueEmail() {
        return "admin-reg-" + UUID.randomUUID() + "@example.com";
    }

    private static Map<String, String> account(String email) {
        return Map.of("email", email, "password", PASSWORD, "fullName", "New Person");
    }

    private ResponseEntity<JsonNode> registerAdmin(String email) {
        return post("/api/v1/auth/register-admin", account(email));
    }

    private ResponseEntity<JsonNode> approve(String userId, String token) {
        return rest.exchange("/api/v1/admin/users/" + userId + "/status", HttpMethod.PATCH,
                new HttpEntity<>(Map.of("status", "ACTIVE"), headers(token)), JsonNode.class);
    }

    private ResponseEntity<JsonNode> users(String token) {
        return rest.exchange("/api/v1/admin/users", HttpMethod.GET, new HttpEntity<>(headers(token)), JsonNode.class);
    }

    private String token(String email, String password) {
        return login(email, password).getBody().get("accessToken").asText();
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
