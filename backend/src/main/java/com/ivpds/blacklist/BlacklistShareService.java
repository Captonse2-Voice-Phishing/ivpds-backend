package com.ivpds.blacklist;

import com.ivpds.blacklist.BlacklistShare.Category;
import com.ivpds.common.PhoneNumbers;
import com.ivpds.common.error.ApiException;
import java.util.Comparator;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Set;
import java.util.UUID;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Người dùng chia sẻ danh sách đen riêng của mình, và thống kê ẩn danh hiện ra khi người khác tra cứu. */
@Service
public class BlacklistShareService {

    /** Giới hạn mỗi tài khoản, để một người không gắn nhãn hàng loạt số được. */
    static final int MAX_NUMBERS = 200;

    private final BlacklistShareRepository shares;

    public BlacklistShareService(BlacklistShareRepository shares) {
        this.shares = shares;
    }

    /** Một số người dùng chia sẻ; {@code categories} có thể rỗng. */
    public record SharedNumber(String phoneNumber, Set<Category> categories) {
    }

    /** Số lượng số mà tài khoản đang chia sẻ. */
    public record ShareSummary(long count) {
    }

    /** Bao nhiêu người dùng xếp số này vào một danh mục. */
    public record CategoryCount(Category category, int userCount) {
    }

    /**
     * Những người dùng khác nói gì về một số. Chỉ có số lượng, không có gì cho biết họ là ai.
     *
     * @param userCount  số người đã đưa số này vào danh sách đen riêng và chia sẻ
     * @param categories danh mục họ chọn, nhiều người chọn nhất trước; rỗng nếu không ai chọn
     */
    public record Community(int userCount, List<CategoryCount> categories) {
    }

    /** Thay toàn bộ phần chia sẻ của tài khoản bằng danh sách mới; danh sách rỗng là thôi chia sẻ. */
    @Transactional
    public ShareSummary replace(UUID userId, List<SharedNumber> numbers) {
        if (numbers == null || numbers.stream().anyMatch(Objects::isNull)) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "VALIDATION_FAILED", "numbers is required.");
        }
        if (numbers.size() > MAX_NUMBERS) {
            throw new ApiException(HttpStatus.BAD_REQUEST, "TOO_MANY_SHARED_NUMBERS",
                    "At most " + MAX_NUMBERS + " numbers can be shared.");
        }
        Map<String, Set<Category>> byNumber = new LinkedHashMap<>();
        for (SharedNumber shared : numbers) {
            byNumber.put(normalize(shared.phoneNumber()), clean(shared.categories()));
        }
        shares.deleteByUserId(userId);
        try {
            shares.saveAllAndFlush(byNumber.entrySet().stream()
                    .map(entry -> new BlacklistShare(userId, entry.getKey(), entry.getValue())).toList());
        } catch (DataIntegrityViolationException e) {
            // Hai máy của cùng một tài khoản gửi cùng lúc.
            throw new ApiException(HttpStatus.CONFLICT, "SHARE_CONFLICT", "The shared list was just changed. Try again.");
        }
        return new ShareSummary(byNumber.size());
    }

    @Transactional(readOnly = true)
    public ShareSummary summary(UUID userId) {
        return new ShareSummary(shares.countByUserId(userId));
    }

    /** Thống kê về một số đã chuẩn hóa, không tính chia sẻ của chính người tra; null nếu không ai khác chia sẻ. */
    @Transactional(readOnly = true)
    public Community community(String phoneNumber, UUID viewerId) {
        List<BlacklistShare> found = shares.findByOthers(phoneNumber, viewerId);
        if (found.isEmpty()) {
            return null;
        }
        Map<Category, Integer> counts = new EnumMap<>(Category.class);
        found.forEach(share -> share.getCategories().forEach(category -> counts.merge(category, 1, Integer::sum)));
        return new Community(found.size(), counts.entrySet().stream()
                .map(entry -> new CategoryCount(entry.getKey(), entry.getValue()))
                .sorted(Comparator.comparingInt(CategoryCount::userCount).reversed())
                .toList());
    }

    private static Set<Category> clean(Set<Category> categories) {
        Set<Category> result = EnumSet.noneOf(Category.class);
        if (categories != null) {
            categories.stream().filter(Objects::nonNull).forEach(result::add);
        }
        return result;
    }

    private static String normalize(String raw) {
        try {
            String number = PhoneNumbers.normalize(raw);
            if (number != null) {
                return number;
            }
        } catch (IllegalArgumentException e) {
            // Báo lỗi chung bên dưới.
        }
        throw new ApiException(HttpStatus.BAD_REQUEST, "INVALID_PHONE_NUMBER",
                "Each phoneNumber must contain 6 to 15 digits, optionally starting with +.");
    }
}
