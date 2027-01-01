package com.kaditsm.auth.adapter.out.jwt;

import java.util.Optional;
import java.util.UUID;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import com.kaditsm.auth.application.port.out.JwksKeyProviderPort;
import com.kaditsm.auth.application.port.out.TokenParserPort;
import com.kaditsm.auth.domain.exception.InvalidRefreshTokenException;
import com.kaditsm.auth.domain.model.AccessToken;
import com.kaditsm.auth.domain.model.RefreshToken;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.JwtParser;
import io.jsonwebtoken.Jwts;

@Component
public class JwtTokenParserAdapter implements TokenParserPort {

    private final JwtParser parser;

    public JwtTokenParserAdapter(JwksKeyProviderPort keys, @Value("${jwt.issuer}") String issuer) {
        parser = Jwts.parser().verifyWith(keys.getPublicKey()).requireIssuer(issuer).build();
    }

    @Override
    public Optional<AccessToken> parseAccessToken(String token) {
        try {
            Claims claims = parseClaims(token);
            if (claims.containsKey("is_revoked") || !(claims.get("role") instanceof String role)
                    || role.isBlank() || !(claims.get("tenant_id") instanceof String tenantId)) {
                return Optional.empty();
            }
            return Optional.of(new AccessToken(UUID.fromString(claims.getId()), UUID.fromString(claims.getSubject()),
                    UUID.fromString(tenantId), claims.getExpiration().toInstant()));
        } catch (JwtException | IllegalArgumentException e) {
            return Optional.empty();
        }
    }

    @Override
    public RefreshToken parseRefreshToken(String token) {
        try {
            Claims claims = parseClaims(token);
            if (!Boolean.FALSE.equals(claims.get("is_revoked")) || claims.getIssuedAt() == null) {
                throw new InvalidRefreshTokenException("Invalid refresh token");
            }
            return new RefreshToken(UUID.fromString(claims.getId()), UUID.fromString(claims.getSubject()),
                    claims.getExpiration().toInstant(), false, claims.getIssuedAt().toInstant());
        } catch (JwtException | IllegalArgumentException e) {
            throw new InvalidRefreshTokenException("Invalid refresh token");
        }
    }

    private Claims parseClaims(String token) {
        var signed = parser.parseSignedClaims(token);
        if (!Jwts.SIG.RS256.getId().equals(signed.getHeader().getAlgorithm())) {
            throw new IllegalArgumentException("Unexpected signature algorithm");
        }
        Claims claims = signed.getPayload();
        if (claims.getId() == null || claims.getSubject() == null || claims.getExpiration() == null) {
            throw new IllegalArgumentException("Missing token claims");
        }
        return claims;
    }
}
