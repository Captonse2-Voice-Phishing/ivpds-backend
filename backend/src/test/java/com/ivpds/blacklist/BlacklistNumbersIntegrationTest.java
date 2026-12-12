package com.ivpds.blacklist;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.ivpds.MinioConfig;
import com.ivpds.TestcontainersConfig;
import com.ivpds.analysis.AnalysisTestSupport;
import java.util.Map;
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
import org.springframework.http.ResponseEntity;

/** Downloading the blacklist for on-device caller alerts, over real HTTP and a real PostgreSQL. */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = {
        "ivpds.bootstrap.admin.email=admin@numbers.test",
        "ivpds.bootstrap.admin.password=admin-password-1",
})
@Import({TestcontainersConfig.class, MinioConfig.class})
class BlacklistNumbersIntegrationTest extends AnalysisTestSupport {

    private static final String NUMBERS = "/api/v1/blacklist/numbers";
    private static final String ADMIN_BLACKLIST = "/api/v1/admin/blacklist";

    @Autowired
    private TestRestTemplate http;

    @Test
    void anySignedInUserDownloadsActiveNumbersOnly() {
        Session user = register("numbers-user");
        Session admin = login("admin@numbers.test", "admin-password-1");
        send(admin, HttpMethod.POST, ADMIN_BLACKLIST, Map.of("phoneNumber", "0951000001", "reason", "Giả danh công an"));
        String switchedOff = send(admin, HttpMethod.POST, ADMIN_BLACKLIST, Map.of("phoneNumber", "0951000002"))
                .getBody().get("id").asText();
        send(admin, HttpMethod.PATCH, ADMIN_BLACKLIST + "/" + switchedOff, Map.of("active", false));

        JsonNode body = get(user, NUMBERS).getBody();

        assertThat(body.get("version").asText()).isNotBlank();
        assertThat(body.get("numbers")).extracting(n -> n.get("phoneNumber").asText())
                .contains("+84951000001").doesNotContain("+84951000002");
        // Only what the phone needs: nothing about who added the number.
        assertThat(body.get("numbers").get(0).size()).isEqualTo(2);
        assertThat(get(Session.ANONYMOUS, NUMBERS).getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
    }

    @Test
    void unchangedListAnswers304AndAnyChangeGivesANewVersion() {
        Session user = register("numbers-etag");
        Session admin = login("admin@numbers.test", "admin-password-1");
        String id = send(admin, HttpMethod.POST, ADMIN_BLACKLIST, Map.of("phoneNumber", "0952000001"))
                .getBody().get("id").asText();
        String first = download(user, null).getHeaders().getETag();

        ResponseEntity<String> unchanged = download(user, first);
        assertThat(unchanged.getStatusCode()).isEqualTo(HttpStatus.NOT_MODIFIED);
        assertThat(unchanged.getBody()).isNull();

        send(admin, HttpMethod.PATCH, ADMIN_BLACKLIST + "/" + id, Map.of("reason", "Lừa chuyển tiền"));
        ResponseEntity<String> reasonChanged = download(user, first);
        assertThat(reasonChanged.getStatusCode()).isEqualTo(HttpStatus.OK);

        send(admin, HttpMethod.DELETE, ADMIN_BLACKLIST + "/" + id, null);
        ResponseEntity<String> removed = download(user, reasonChanged.getHeaders().getETag());
        assertThat(removed.getStatusCode()).isEqualTo(HttpStatus.OK);
        assertThat(removed.getBody()).doesNotContain("+84952000001");
    }

    private ResponseEntity<String> download(Session session, String etag) {
        HttpHeaders headers = new HttpHeaders();
        headers.setBearerAuth(session.accessToken());
        if (etag != null) {
            headers.setIfNoneMatch(etag);
        }
        return http.exchange(NUMBERS, HttpMethod.GET, new HttpEntity<>(headers), String.class);
    }
}
