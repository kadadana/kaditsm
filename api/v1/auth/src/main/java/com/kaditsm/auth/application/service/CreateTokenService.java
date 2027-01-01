package com.kaditsm.auth.application.service;

import java.time.Instant;
import java.util.UUID;

import org.springframework.stereotype.Service;

import com.kaditsm.auth.application.port.in.RefreshTokenUseCase;
import com.kaditsm.auth.application.port.out.RefreshTokenRepositoryPort;
import com.kaditsm.auth.application.port.out.TokenBlacklistPort;
import com.kaditsm.auth.application.port.out.IdentityRepositoryPort;
import com.kaditsm.auth.application.port.out.TokenParserPort;
import com.kaditsm.auth.application.port.out.TokenProviderPort;
import com.kaditsm.auth.domain.model.Identity;
import com.kaditsm.auth.domain.exception.InvalidRefreshTokenException;
import com.kaditsm.auth.domain.model.LoginResult;
import com.kaditsm.auth.domain.model.RefreshToken;

import jakarta.transaction.Transactional;

@Service
@Transactional
public class CreateTokenService implements RefreshTokenUseCase {
    private final TokenProviderPort tokenProviderPort;
    private final TokenParserPort tokenParserPort;
    private final TokenBlacklistPort tokenBlacklistPort;
    private final RefreshTokenRepositoryPort refreshTokenRepositoryPort;
    private final IdentityRepositoryPort identities;
    private final AccessClaims accessClaims;

    public CreateTokenService(
            TokenProviderPort tokenProviderPort,
            TokenParserPort tokenParserPort,
            TokenBlacklistPort tokenBlacklistPort,
            RefreshTokenRepositoryPort refreshTokenRepositoryPort,
            IdentityRepositoryPort identities, AccessClaims accessClaims) {
        this.tokenProviderPort = tokenProviderPort;
        this.tokenParserPort = tokenParserPort;
        this.tokenBlacklistPort = tokenBlacklistPort;
        this.refreshTokenRepositoryPort = refreshTokenRepositoryPort;
        this.identities = identities;
        this.accessClaims = accessClaims;
    }

    @Override
    public LoginResult refreshToken(RefreshTokenCommand command) {

        RefreshToken old = tokenParserPort.parseRefreshToken(command.refreshToken());
        Instant now = Instant.now();
        // Check Redis for refresh tokens rotated before database-backed revocation.
        if (!old.isValid(now) || tokenBlacklistPort.isBlacklisted(old.getId())
                || !refreshTokenRepositoryPort.revokeActive(old.getId(), old.getIdentityId(), now)) {
            throw new InvalidRefreshTokenException("Refresh token is no longer valid");
        }
        Identity identity = identities.findById(old.getIdentityId()).filter(Identity::isActive)
                .orElseThrow(() -> new InvalidRefreshTokenException("Identity is unavailable"));
        RefreshToken replacement = refreshTokenRepositoryPort.save(
                RefreshToken.issue(UUID.randomUUID(), identity.getId(), old.getExpiresAt()));
        return tokenProviderPort.generateLoginResultWithRefreshToken(replacement, accessClaims.forIdentity(identity));
    }
}
