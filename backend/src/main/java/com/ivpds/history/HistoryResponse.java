package com.ivpds.history;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.ivpds.analysis.Analysis;
import com.ivpds.analysis.RiskResult;
import com.ivpds.call.CallSource;
import com.ivpds.history.CallHistoryQueries.Row;
import java.math.BigDecimal;
import java.time.Instant;
import java.util.List;
import java.util.UUID;

/**
 * Một cuộc gọi trong lịch sử, kèm kết quả của lần phân tích mới nhất.
 *
 * @param callerBlacklisted số người gọi hiện có nằm trong danh sách đen không
 * @param callerBlacklistReason lý do số người gọi bị chặn; null nếu số không bị chặn hoặc không ghi lý do
 * @param callerReportStatus trạng thái báo cáo của chủ cuộc gọi về số người gọi (PENDING, APPROVED, REJECTED);
 *                          null nếu chủ cuộc gọi chưa báo cáo số này
 * @param inPendingReport   cuộc gọi này đang được gắn vào một báo cáo còn chờ duyệt
 * @param language          ngôn ngữ người dùng chọn cho cuộc gọi (vi, en, auto)
 * @param analysis          lần phân tích mới nhất; null nếu cuộc gọi chưa được phân tích
 * @param owner             chủ cuộc gọi; chỉ có trong API quản trị
 * @param audioReviewable   quản trị viên có nghe được ghi âm không (cuộc gọi đã được gắn vào một báo cáo); chỉ có
 *                          khi quản trị viên xem chi tiết một cuộc gọi, các API khác bỏ trường này
 */
public record HistoryResponse(
        UUID callId,
        String callerNumber,
        boolean callerBlacklisted,
        String callerBlacklistReason,
        String callerReportStatus,
        boolean inPendingReport,
        Instant calledAt,
        CallSource source,
        String language,
        Instant createdAt,
        BigDecimal durationSeconds,
        AnalysisSummary analysis,
        Owner owner,
        @JsonInclude(JsonInclude.Include.NON_NULL) Boolean audioReviewable) {

    /**
     * Kết quả phân tích. Các trường rủi ro là null khi trạng thái chưa phải COMPLETED; {@code transcript} và
     * {@code details} chỉ có khi xem chi tiết một cuộc gọi. {@code language} là ngôn ngữ đã dùng để phân tích
     * (vi/en), null khi chưa có transcript; {@code languageConfirmationRequired} là true khi ngôn ngữ tự phát hiện
     * không chắc chắn.
     */
    public record AnalysisSummary(
            UUID id,
            Analysis.Status status,
            String language,
            boolean languageConfirmationRequired,
            String errorCode,
            String errorMessage,
            Instant completedAt,
            Integer riskScore,
            RiskResult.Level riskLevel,
            BigDecimal confidence,
            List<String> indicators,
            String transcript,
            Details details) {
    }

    /** Thông tin truy vết: model và bộ luật đã tạo ra kết quả. */
    public record Details(String sttModel, BigDecimal modelProbability, String nlpModelVersion,
            String rulesetVersion, String riskEngineVersion) {
    }

    /** Người dùng sở hữu cuộc gọi. */
    public record Owner(UUID id, String email, String fullName) {
    }

    /**
     * @param detailed  kèm transcript và thông tin truy vết
     * @param withOwner kèm chủ cuộc gọi (API quản trị)
     */
    public static HistoryResponse from(Row row, boolean detailed, boolean withOwner) {
        AnalysisSummary analysis = row.analysisId() == null ? null : new AnalysisSummary(row.analysisId(),
                row.status(), row.analysedLanguage(), row.languageConfirmationRequired(), row.errorCode(), row.errorMessage(), row.completedAt(), row.riskScore(),
                row.riskLevel(), row.confidence(), row.indicators(), detailed ? row.transcript() : null,
                detailed ? new Details(row.sttModel(), row.modelProbability(), row.nlpModelVersion(),
                        row.rulesetVersion(), row.riskEngineVersion()) : null);
        return new HistoryResponse(row.callId(), row.callerNumber(), row.callerBlacklisted(),
                row.callerBlacklistReason(), row.callerReportStatus(), row.inPendingReport(), row.calledAt(),
                row.source(), row.language(), row.createdAt(), row.durationSeconds(), analysis,
                withOwner ? new Owner(row.userId(), row.userEmail(), row.userFullName()) : null, null);
    }

    /** Bản sao có thêm cho biết quản trị viên có nghe được ghi âm không. */
    public HistoryResponse withAudioReviewable(boolean reviewable) {
        return new HistoryResponse(callId, callerNumber, callerBlacklisted, callerBlacklistReason, callerReportStatus,
                inPendingReport, calledAt, source, language, createdAt, durationSeconds, analysis, owner, reviewable);
    }
}
