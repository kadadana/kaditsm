package com.kaditsm.auth.application.port.out;

import com.kaditsm.auth.domain.model.RefreshToken;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;

public interface RefreshTokenRepositoryPort {

    Optional<RefreshToken> findById(UUID jti);

    boolean revokeActive(UUID jti, UUID identityId, Instant now);

    RefreshToken save(RefreshToken refreshToken);
}