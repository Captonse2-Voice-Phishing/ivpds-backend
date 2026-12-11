package com.ivpds.call;

import com.ivpds.common.error.ApiException;
import java.util.Set;
import org.springframework.http.HttpStatus;

/**
 * Ngôn ngữ cuộc gọi (docs/PLAN_ENGLISH_SUPPORT.md, quyết định D1): người dùng chọn {@code vi} hoặc {@code en};
 * {@code auto} (AI service tự phát hiện) là tùy chọn phụ. Không gửi thì là {@code vi}, như trước khi có tiếng Anh.
 */
public final class CallLanguages {

    public static final String DEFAULT = "vi";
    /** Giá trị người dùng được chọn khi gửi cuộc gọi. */
    public static final Set<String> REQUESTABLE = Set.of("vi", "en", "auto");
    /** Ngôn ngữ một transcript được phân tích (sau khi đã phát hiện, không bao giờ là auto). */
    public static final Set<String> ANALYSABLE = Set.of("vi", "en");

    private CallLanguages() {
    }

    /**
     * Kiểm tra ngôn ngữ do client gửi; null hoặc rỗng là {@link #DEFAULT}.
     *
     * @throws ApiException 400 INVALID_LANGUAGE nếu không phải vi, en hoặc auto
     */
    public static String requireValid(String value) {
        if (value == null || value.isBlank()) {
            return DEFAULT;
        }
        if (!REQUESTABLE.contains(value)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_LANGUAGE", "language must be vi, en or auto.");
        }
        return value;
    }
}
