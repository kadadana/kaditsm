package com.kaditsm.auth;

import static org.junit.jupiter.api.Assertions.*;

import java.security.KeyPair;
import java.time.Instant;
import java.util.Base64;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

import com.kaditsm.auth.adapter.out.jwt.JwksKeyProviderAdapter;
import com.kaditsm.auth.adapter.out.jwt.JwtTokenParserAdapter;
import com.kaditsm.auth.adapter.out.jwt.JwtTokenProviderAdapter;
import com.kaditsm.auth.domain.exception.InvalidRefreshTokenException;
import com.kaditsm.auth.domain.model.RefreshToken;

import io.jsonwebtoken.Jwts;

class SessionTokenTests {
    @Test
    void distinguishesAccessAndRefreshAndChecksIssuer() {
        KeyPair key = Jwts.SIG.RS256.keyPair().build();
        var provider = new JwksKeyProviderAdapter(
                Base64.getEncoder().encodeToString(key.getPrivate().getEncoded()), "test");
        var parser = new JwtTokenParserAdapter(provider, "test");
        var issuer = new JwtTokenProviderAdapter(60000, 120000, "test", provider);
        var session = RefreshToken.issue(UUID.randomUUID(), UUID.randomUUID(), Instant.now().plusSeconds(120));
        UUID tenant = UUID.randomUUID();
        var pair = issuer.generateLoginResultWithRefreshToken(session,
                Map.of("tenant_id", tenant.toString(), "role", "member"));

        var access = parser.parseAccessToken(pair.getAccessToken()).orElseThrow();
        assertEquals(tenant, access.tenantId());
        assertEquals(session.getIdentityId(), access.identityId());
        assertNotEquals(session.getId(), access.id());
        assertEquals(session.getId(), parser.parseRefreshToken(pair.getRefreshToken()).getId());
        assertTrue(parser.parseAccessToken(pair.getRefreshToken()).isEmpty());
        assertThrows(InvalidRefreshTokenException.class, () -> parser.parseRefreshToken(pair.getAccessToken()));
        assertThrows(InvalidRefreshTokenException.class, () -> parser.parseRefreshToken(null));
        var other = new JwtTokenParserAdapter(provider, "other");
        assertTrue(other.parseAccessToken(pair.getAccessToken()).isEmpty());
        assertThrows(InvalidRefreshTokenException.class, () -> other.parseRefreshToken(pair.getRefreshToken()));
    }
}
