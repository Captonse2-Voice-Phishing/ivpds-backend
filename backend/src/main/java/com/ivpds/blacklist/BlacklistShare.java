package com.ivpds.blacklist;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.GeneratedValue;
import jakarta.persistence.GenerationType;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.Set;
import java.util.UUID;
import org.hibernate.annotations.JdbcTypeCode;
import org.hibernate.type.SqlTypes;

/**
 * Một số mà người dùng tự nguyện chia sẻ từ danh sách đen riêng trên máy (bảng {@code blacklist_shares}).
 *
 * <p>Chỉ để tham khảo khi người khác tra cứu: chưa ai kiểm chứng, nên không chặn và không gây cảnh báo cuộc gọi.
 */
@Entity
@Table(name = "blacklist_shares")
public class BlacklistShare {

    /** Người dùng cho rằng số này là gì. Thứ tự ở đây là thứ tự hiện khi bằng lượt. */
    public enum Category {
        SCAM, SPAM, TELEMARKETING, DEBT_COLLECTION, ROBOCALL, SURVEY
    }

    @Id
    @GeneratedValue(strategy = GenerationType.UUID)
    private UUID id;

    @Column(name = "user_id", nullable = false, updatable = false)
    private UUID userId;

    /** Số đã chuẩn hóa. */
    @Column(name = "phone_number", nullable = false, updatable = false, length = 20)
    private String phoneNumber;

    @JdbcTypeCode(SqlTypes.ARRAY)
    @Enumerated(EnumType.STRING)
    @Column(nullable = false, columnDefinition = "varchar(30)[]")
    private Set<Category> categories;

    @Column(name = "created_at", nullable = false, updatable = false)
    private Instant createdAt;

    /** Constructor rỗng dành cho JPA. */
    protected BlacklistShare() {
    }

    public BlacklistShare(UUID userId, String phoneNumber, Set<Category> categories) {
        this.userId = userId;
        this.phoneNumber = phoneNumber;
        this.categories = categories;
        this.createdAt = Instant.now();
    }

    public Set<Category> getCategories() {
        return categories;
    }
}
