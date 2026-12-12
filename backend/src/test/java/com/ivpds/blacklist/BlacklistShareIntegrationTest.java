package com.ivpds.blacklist;

import static org.assertj.core.api.Assertions.assertThat;

import com.fasterxml.jackson.databind.JsonNode;
import com.ivpds.MinioConfig;
import com.ivpds.TestcontainersConfig;
import com.ivpds.analysis.AnalysisTestSupport;
import java.util.List;
import java.util.Map;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.context.SpringBootTest.WebEnvironment;
import org.springframework.context.annotation.Import;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;

/** Sharing a private blacklist and seeing it, anonymously, in other users' lookups. */
@SpringBootTest(webEnvironment = WebEnvironment.RANDOM_PORT, properties = {
        "ivpds.bootstrap.admin.email=admin@shares.test",
        "ivpds.bootstrap.admin.password=admin-password-1",
})
@Import({TestcontainersConfig.class, MinioConfig.class})
class BlacklistShareIntegrationTest extends AnalysisTestSupport {

    private static final String SHARED = "/api/v1/blacklist/shared";
    private static final String LOOKUP = "/api/v1/blacklist/lookup?phoneNumber=";

    @Test
    void othersSeeHowManyUsersListedANumberAndWhyButNotWho() {
        Session first = register("share-first");
        Session second = register("share-second");
        Session viewer = register("share-viewer");
        share(first, number("0961000001", "SCAM", "SPAM"));
        share(second, number("+84961000001", "SCAM"));

        JsonNode seen = get(viewer, LOOKUP + "0961000001").getBody();

        assertThat(seen.get("blacklisted").asBoolean()).isFalse();
        assertThat(seen.get("community").toString()).isEqualTo("{\"userCount\":2,\"categories\":["
                + "{\"category\":\"SCAM\",\"userCount\":2},{\"category\":\"SPAM\",\"userCount\":1}]}");
        // A user is not told about their own entry as if it came from somebody else.
        assertThat(get(first, LOOKUP + "0961000001").getBody().at("/community/userCount").asInt()).isEqualTo(1);
        assertThat(get(viewer, LOOKUP + "0961000009").getBody().get("community").isNull()).isTrue();
    }

    @Test
    void aNumberSharedWithoutACategoryStillCounts() {
        share(register("share-plain"), number("0962000001"));

        JsonNode community = get(register("share-plain-viewer"), LOOKUP + "0962000001").getBody().get("community");

        assertThat(community.get("userCount").asInt()).isEqualTo(1);
        assertThat(community.get("categories")).isEmpty();
    }

    @Test
    void sendingANewListReplacesTheOldOneAndAnEmptyListStopsSharing() {
        Session owner = register("share-owner");
        Session viewer = register("share-owner-viewer");
        share(owner, number("0963000001", "SPAM"), number("0963000002", "SPAM"));
        share(owner, number("0963000002", "SURVEY"));

        assertThat(get(viewer, LOOKUP + "0963000001").getBody().get("community").isNull()).isTrue();
        assertThat(get(viewer, LOOKUP + "0963000002").getBody().at("/community/categories/0/category").asText())
                .isEqualTo("SURVEY");
        assertThat(get(owner, SHARED).getBody().get("count").asInt()).isEqualTo(1);

        share(owner);
        assertThat(get(viewer, LOOKUP + "0963000002").getBody().get("community").isNull()).isTrue();
        assertThat(get(owner, SHARED).getBody().get("count").asInt()).isZero();
    }

    @Test
    void sharingNeverBlocksANumberAndAnApprovedNumberShowsOnlyTheVerifiedResult() {
        Session viewer = register("share-approved-viewer");
        share(register("share-approved"), number("0964000001", "SCAM"));
        assertThat(get(viewer, "/api/v1/blacklist/numbers").getBody().toString()).doesNotContain("+84964000001");

        Session admin = login("admin@shares.test", "admin-password-1");
        send(admin, HttpMethod.POST, "/api/v1/admin/blacklist", Map.of("phoneNumber", "0964000001"));

        JsonNode seen = get(viewer, LOOKUP + "0964000001").getBody();
        assertThat(seen.get("blacklisted").asBoolean()).isTrue();
        assertThat(seen.get("community").isNull()).isTrue();
    }

    @Test
    void lockingAnAccountRemovesItsLabelsFromLookups() {
        Session vandal = register("share-vandal");
        Session viewer = register("share-vandal-viewer");
        share(vandal, number("0965000001", "SCAM"));
        jdbc.update("update users set status = 'LOCKED' where id = (select user_id from blacklist_shares "
                + "where phone_number = '+84965000001')");

        assertThat(get(viewer, LOOKUP + "0965000001").getBody().get("community").isNull()).isTrue();
    }

    @Test
    void refusesBadListsAndKeepsTheOldOne() {
        Session owner = register("share-invalid");
        share(owner, number("0966000001", "SPAM"));

        assertError(put(owner, Map.of("numbers", List.of(number("abc")))), HttpStatus.BAD_REQUEST,
                "INVALID_PHONE_NUMBER");
        assertError(put(owner, Map.of()), HttpStatus.BAD_REQUEST, "VALIDATION_FAILED");
        assertThat(put(owner, Map.of("numbers", List.of(number("0966000002", "MURDERER")))).getStatusCode())
                .isEqualTo(HttpStatus.BAD_REQUEST);
        List<Map<String, Object>> tooMany = IntStream.rangeClosed(0, BlacklistShareService.MAX_NUMBERS)
                .mapToObj(i -> number("09670%05d".formatted(i))).toList();
        assertError(put(owner, Map.of("numbers", tooMany)), HttpStatus.BAD_REQUEST, "TOO_MANY_SHARED_NUMBERS");
        assertThat(get(owner, SHARED).getBody().get("count").asInt()).isEqualTo(1);
        assertThat(get(Session.ANONYMOUS, SHARED).getStatusCode()).isEqualTo(HttpStatus.UNAUTHORIZED);
    }

    private static Map<String, Object> number(String phoneNumber, String... categories) {
        return Map.of("phoneNumber", phoneNumber, "categories", List.of(categories));
    }

    @SafeVarargs
    private void share(Session session, Map<String, Object>... numbers) {
        assertThat(put(session, Map.of("numbers", List.of(numbers))).getStatusCode()).isEqualTo(HttpStatus.OK);
    }

    private ResponseEntity<JsonNode> put(Session session, Object body) {
        return send(session, HttpMethod.PUT, SHARED, body);
    }
}
