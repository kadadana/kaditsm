package com.kaditsm.auth.application.service;

import com.kaditsm.auth.application.port.in.TerminateSessionUseCase;
import com.kaditsm.auth.application.port.out.RefreshTokenRepositoryPort;
import com.kaditsm.auth.application.port.out.TokenBlacklistPort;
import com.kaditsm.auth.application.port.out.TokenEventPublisherPort;
import com.kaditsm.auth.domain.model.AccessToken;
import jakarta.transaction.Transactional;
import com.kaditsm.auth.domain.event.TokenBlacklistedEvent;
import com.kaditsm.auth.domain.exception.ForbiddenException;
import com.kaditsm.auth.domain.exception.ResourceNotFoundException;
import com.kaditsm.auth.domain.exception.UnauthorizedException;
import com.kaditsm.auth.domain.model.RefreshToken;

import java.time.Duration;
import java.time.Instant;
import java.util.UUID;

import org.springframework.stereotype.Service;

@Service
public class TerminateSessionService implements TerminateSessionUseCase {

    private final TokenBlacklistPort tokenBlacklistPort;
    private final RefreshTokenRepositoryPort refreshTokenRepositoryPort;
    private final TokenEventPublisherPort tokenEventPublisherPort;

    public TerminateSessionService(TokenBlacklistPort tokenBlacklistPort,
            RefreshTokenRepositoryPort refreshTokenRepositoryPort,
            TokenEventPublisherPort tokenEventPublisherPort) {
        this.tokenBlacklistPort = tokenBlacklistPort;
        this.refreshTokenRepositoryPort = refreshTokenRepositoryPort;
        this.tokenEventPublisherPort = tokenEventPublisherPort;
    }

    @Override
    @Transactional
    public void terminateSession(UUID jti, AccessToken accessToken) {
        Instant now = Instant.now();
        if (accessToken == null || !accessToken.expiresAt().isAfter(now)) {
            throw new UnauthorizedException("A valid access token is required to terminate a session.");
        }
        RefreshToken token = refreshTokenRepositoryPort.findById(jti)
                .orElseThrow(() -> new ResourceNotFoundException("Refresh token not found"));
        if (!token.getIdentityId().equals(accessToken.identityId())) {
            throw new ForbiddenException("You are not authorized to terminate this session");
        }
        if (!refreshTokenRepositoryPort.revokeActive(jti, accessToken.identityId(), now)) {
            throw new UnauthorizedException("Session is no longer active.");
        }
        tokenEventPublisherPort.publishTokenBlacklisted(new TokenBlacklistedEvent(
                accessToken.id(), accessToken.identityId(), now, accessToken.expiresAt()));
        Duration remaining = Duration.between(Instant.now(), accessToken.expiresAt());
        if (remaining.isPositive()) {
            tokenBlacklistPort.blacklistToken(accessToken.id(), remaining);
        }
    }
}
