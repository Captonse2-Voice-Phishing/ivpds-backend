package com.ivpds.auth;

import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Cấu hình đăng ký tài khoản (khóa {@code ivpds.registration}).
 *
 * @param requireApproval {@code true}: tài khoản mới tạo ở trạng thái LOCKED, chưa được cấp token, và chỉ đăng nhập
 *                        được sau khi quản trị viên mở khóa (bản closed beta trên AWS). {@code false} (mặc định):
 *                        đăng ký xong đăng nhập luôn, như khi phát triển.
 */
@ConfigurationProperties("ivpds.registration")
public record RegistrationProperties(boolean requireApproval) {
}
