package com.ivpds;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.util.UUID;
import org.flywaydb.core.Flyway;
import org.junit.jupiter.api.Test;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.datasource.DriverManagerDataSource;
import org.testcontainers.containers.PostgreSQLContainer;

/**
 * V10 (call language, step E10) on a database that already holds calls made before it: a real PostgreSQL migrated
 * to V9, filled with old rows, then migrated to the latest version.
 */
class CallLanguageMigrationTest {

    @Test
    void callsAndTranscriptsFromBeforeV10BecomeVietnameseAndOnlyKnownLanguagesAreAccepted() {
        try (PostgreSQLContainer<?> postgres = new PostgreSQLContainer<>("postgres:17-alpine")) {
            postgres.start();
            DriverManagerDataSource dataSource = new DriverManagerDataSource(postgres.getJdbcUrl(),
                    postgres.getUsername(), postgres.getPassword());
            JdbcTemplate jdbc = new JdbcTemplate(dataSource);

            flyway(dataSource, "9").migrate();
            UUID userId = UUID.randomUUID();
            UUID callId = UUID.randomUUID();
            UUID analysisId = UUID.randomUUID();
            jdbc.update("insert into users (id, email, password_hash, full_name) values (?, ?, ?, ?)", userId,
                    "old@example.com", "x", "Old User");
            jdbc.update("insert into call_records (id, user_id, source) values (?, ?, 'UPLOADED')", callId, userId);
            jdbc.update("insert into analyses (id, call_record_id, status) values (?, ?, 'COMPLETED')", analysisId,
                    callId);
            jdbc.update("insert into transcripts (analysis_id, content, language) values (?, 'xin chào', 'vi')",
                    analysisId);

            flyway(dataSource, "latest").migrate();

            assertThat(jdbc.queryForObject("select language from call_records where id = ?", String.class, callId))
                    .isEqualTo("vi");
            assertThat(jdbc.queryForMap("""
                    select language, language_source, language_confirmation_required from transcripts
                     where analysis_id = ?""", analysisId))
                    .containsEntry("language", "vi")
                    .containsEntry("language_source", null)
                    .containsEntry("language_confirmation_required", false);

            // New rows: vi, en and auto for a call; only vi and en for what a transcript was analysed in.
            for (String language : new String[] {"en", "auto"}) {
                jdbc.update("insert into call_records (user_id, source, language) values (?, 'LIVE', ?)", userId,
                        language);
            }
            assertThatThrownBy(() -> jdbc.update(
                    "insert into call_records (user_id, source, language) values (?, 'LIVE', 'fr')", userId))
                    .isInstanceOf(DataIntegrityViolationException.class);
            UUID second = UUID.randomUUID();
            jdbc.update("insert into analyses (id, call_record_id, status) values (?, ?, 'COMPLETED')", second,
                    callId);
            assertThatThrownBy(() -> jdbc.update(
                    "insert into transcripts (analysis_id, content, language) values (?, 'x', 'auto')", second))
                    .isInstanceOf(DataIntegrityViolationException.class);
            assertThatThrownBy(() -> jdbc.update("""
                    insert into transcripts (analysis_id, content, language, language_source)
                    values (?, 'x', 'en', 'GUESS')""", second))
                    .isInstanceOf(DataIntegrityViolationException.class);
        }
    }

    private static Flyway flyway(DriverManagerDataSource dataSource, String target) {
        return Flyway.configure().dataSource(dataSource).locations("classpath:db/migration").target(target).load();
    }
}
