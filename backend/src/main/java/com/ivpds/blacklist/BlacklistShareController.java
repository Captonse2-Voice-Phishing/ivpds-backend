package com.ivpds.blacklist;

import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.media.Schema;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.List;
import java.util.UUID;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/** API để người dùng chia sẻ danh sách đen riêng của mình. */
@RestController
@RequestMapping("/api/v1/blacklist/shared")
@Tag(name = "Blacklist")
public class BlacklistShareController {

    private final BlacklistShareService shareService;

    public BlacklistShareController(BlacklistShareService shareService) {
        this.shareService = shareService;
    }

    /** Toàn bộ danh sách muốn chia sẻ. */
    @Schema(name = "BlacklistShareRequest")
    public record ShareRequest(List<BlacklistShareService.SharedNumber> numbers) {
    }

    @GetMapping
    @Operation(summary = "How many numbers the signed-in user is sharing")
    public BlacklistShareService.ShareSummary summary(@AuthenticationPrincipal Jwt jwt) {
        return shareService.summary(UUID.fromString(jwt.getSubject()));
    }

    @PutMapping
    @Operation(summary = "Replace the numbers the signed-in user shares; an empty list stops sharing")
    public BlacklistShareService.ShareSummary replace(@AuthenticationPrincipal Jwt jwt,
            @RequestBody ShareRequest request) {
        return shareService.replace(UUID.fromString(jwt.getSubject()), request.numbers());
    }
}
