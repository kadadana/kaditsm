package com.kaditsm.auth.application.service;

import java.time.Instant;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import com.kaditsm.auth.domain.model.LoginResult;
import com.kaditsm.auth.domain.model.RefreshToken;
import com.kaditsm.auth.application.port.in.CreateSessionUseCase;
import com.kaditsm.auth.application.port.out.IdentityRepositoryPort;
import com.kaditsm.auth.application.port.out.PasswordEncoderPort;
import com.kaditsm.auth.application.port.out.RefreshTokenRepositoryPort;
import com.kaditsm.auth.application.port.out.TokenProviderPort;
import com.kaditsm.auth.domain.exception.InactiveAccountException;
import com.kaditsm.auth.domain.exception.InvalidCredentialsException;
import com.kaditsm.auth.domain.model.Identity;

import jakarta.transaction.Transactional;

@Service
@Transactional
public class CreateSessionService implements CreateSessionUseCase {

    @Value("${jwt.refresh-token-expiration-ms}")
    private long refreshTokenExpirationInMs;

    private final IdentityRepositoryPort identityRepositoryPort;
    private final PasswordEncoderPort passwordEncoderPort;
    private final TokenProviderPort tokenProviderPort;
    private final RefreshTokenRepositoryPort refreshTokenRepositoryPort;
    private final AccessClaims accessClaims;

    public CreateSessionService(IdentityRepositoryPort identityRepositoryPort,
            PasswordEncoderPort passwordEncoderPort,
            TokenProviderPort tokenProviderPort,
            RefreshTokenRepositoryPort refreshTokenRepositoryPort,
            AccessClaims accessClaims) {

        this.identityRepositoryPort = identityRepositoryPort;
        this.passwordEncoderPort = passwordEncoderPort;
        this.tokenProviderPort = tokenProviderPort;
        this.refreshTokenRepositoryPort = refreshTokenRepositoryPort;
        this.accessClaims = accessClaims;
    }

    @Override
    public LoginResult createSession(CreateSessionCommand command) {
        Identity identity = identityRepositoryPort.findByEmail(command.email())
                .orElseThrow(() -> new InvalidCredentialsException("Invalid email or password."));

        if (!identity.isActive()) {
            throw new InactiveAccountException("This account is inactive.");
        }

        if (!passwordEncoderPort.matches(command.rawPassword(), identity.getPasswordHash())) {
            throw new InvalidCredentialsException("Invalid email or password.");
        }

        Instant now = Instant.now();
        RefreshToken refresh = refreshTokenRepositoryPort.save(
                RefreshToken.issue(UUID.randomUUID(), identity.getId(), now.plusMillis(refreshTokenExpirationInMs)));
        return tokenProviderPort.generateLoginResultWithRefreshToken(refresh, accessClaims.forIdentity(identity));
    }
}
