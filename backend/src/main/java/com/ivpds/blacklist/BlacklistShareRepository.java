package com.ivpds.blacklist;

import java.util.List;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

/** Truy cập dữ liệu bảng {@code blacklist_shares}. */
public interface BlacklistShareRepository extends JpaRepository<BlacklistShare, UUID> {

    long countByUserId(UUID userId);

    @Modifying
    @Query("delete from BlacklistShare s where s.userId = :userId")
    void deleteByUserId(@Param("userId") UUID userId);

    /**
     * Chia sẻ của những người khác về một số. Tài khoản bị khóa không được tính, để khóa một kẻ phá hoại là gỡ luôn
     * mọi nhãn họ đã gắn.
     */
    @Query("""
            select s from BlacklistShare s
             where s.phoneNumber = :phoneNumber and s.userId <> :viewerId
               and exists (select 1 from User u where u.id = s.userId
                              and u.status = com.ivpds.user.UserStatus.ACTIVE)
            """)
    List<BlacklistShare> findByOthers(@Param("phoneNumber") String phoneNumber, @Param("viewerId") UUID viewerId);
}
