package com.ivpds.admin;

import com.ivpds.call.CallLanguages;
import com.ivpds.call.CallService;
import com.ivpds.analysis.Analysis;
import com.ivpds.analysis.RiskResult;
import com.ivpds.blacklist.BlacklistReportRepository;
import com.ivpds.common.PageResponse;
import com.ivpds.common.PhoneNumbers;
import com.ivpds.common.error.ApiException;
import com.ivpds.history.CallHistoryQueries;
import com.ivpds.history.CallHistoryQueries.Filter;
import com.ivpds.history.HistoryResponse;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.time.Instant;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.io.InputStreamResource;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * API theo dõi các cuộc gọi đã phân tích của mọi người dùng, chỉ dành cho ADMIN. Dùng để xem các cuộc gọi rủi ro
 * cao ({@code riskLevel=HIGH}) và chi tiết kết quả phân tích. Quản trị viên xem được transcript của mọi cuộc gọi,
 * nhưng chỉ nghe được ghi âm của cuộc gọi mà người dùng đã gắn vào một báo cáo số lừa đảo (ở bất kỳ trạng thái
 * nào): gắn cuộc gọi vào báo cáo là đồng ý cho quản trị viên nghe để xác minh. Người dùng xóa cuộc gọi thì ghi âm
 * cũng bị xóa.
 */
@RestController
@RequestMapping("/api/v1/admin/calls")
@Tag(name = "Admin: calls")
public class AdminCallController {

    private static final Logger log = LoggerFactory.getLogger(AdminCallController.class);
    private static final int MAX_PAGE_SIZE = 100;

    private final CallHistoryQueries queries;
    private final CallService calls;
    private final BlacklistReportRepository reports;

    public AdminCallController(CallHistoryQueries queries, CallService calls, BlacklistReportRepository reports) {
        this.queries = queries;
        this.calls = calls;
        this.reports = reports;
    }

    /** Danh sách cuộc gọi của mọi người dùng kèm kết quả phân tích mới nhất, mới nhất trước. */
    @GetMapping
    @Operation(summary = "Admin: list analysed calls of all users; filter by riskLevel=HIGH to watch high-risk calls")
    public PageResponse<HistoryResponse> list(
            @RequestParam(required = false) RiskResult.Level riskLevel,
            @RequestParam(required = false) Analysis.Status status,
            @RequestParam(required = false) UUID userId,
            @RequestParam(required = false) Instant from,
            @RequestParam(required = false) Instant to,
            @RequestParam(required = false) String callerNumber,
            @Parameter(description = "vi or en: language the latest analysis used (or the chosen language before "
                    + "there is a transcript); auto: calls set to auto that have no transcript yet")
            @RequestParam(required = false) String language,
            @RequestParam(defaultValue = "0") int page,
            @RequestParam(defaultValue = "20") int size) {
        Filter filter = new Filter(userId, riskLevel, status, from, to, PhoneNumbers.searchDigits(callerNumber),
                language == null ? null : CallLanguages.requireValid(language));
        PageResponse<CallHistoryQueries.Row> rows = queries.search(filter, Math.max(page, 0),
                Math.min(Math.max(size, 1), MAX_PAGE_SIZE));
        return new PageResponse<>(rows.items().stream().map(row -> HistoryResponse.from(row, false, true)).toList(),
                rows.page(), rows.size(), rows.totalItems(), rows.totalPages());
    }

    /**
     * Chi tiết một cuộc gọi bất kỳ: chủ cuộc gọi, kết quả phân tích mới nhất, transcript và
     * {@code audioReviewable} cho biết quản trị viên có nghe được ghi âm không.
     */
    @GetMapping("/{callId}")
    @Operation(summary = "Admin: one call with its owner, latest analysis, transcript and whether its audio can be "
            + "played (audioReviewable: the call is attached to a scam report)")
    public HistoryResponse get(@PathVariable UUID callId) {
        return queries.find(callId, null)
                .map(row -> HistoryResponse.from(row, true, true).withAudioReviewable(reports.existsByCallId(callId)))
                .orElseThrow(() -> new ApiException(HttpStatus.NOT_FOUND, "CALL_NOT_FOUND", "Call not found."));
    }

    /**
     * Nghe ghi âm của một cuộc gọi mà người dùng đã gắn vào một báo cáo số lừa đảo. Cuộc gọi chưa được báo cáo trả
     * {@code 403 AUDIO_NOT_REPORTED}. Mỗi lần mở được ghi log để truy vết.
     */
    @GetMapping("/{callId}/audio")
    @Operation(summary = "Admin: play the audio of a call that a user attached to a scam report")
    public ResponseEntity<InputStreamResource> audio(@AuthenticationPrincipal Jwt jwt, @PathVariable UUID callId) {
        if (queries.find(callId, null).isEmpty()) {
            throw new ApiException(HttpStatus.NOT_FOUND, "CALL_NOT_FOUND", "Call not found.");
        }
        if (!reports.existsByCallId(callId)) {
            throw new ApiException(HttpStatus.FORBIDDEN, "AUDIO_NOT_REPORTED",
                    "Administrators can only play the audio of calls that a user attached to a report.");
        }
        log.info("Administrator {} opened the audio of reported call {}", jwt.getSubject(), callId);
        return calls.openAudioForReview(callId).toResponse();
    }
}
