package com.kaditsm.auth.application.port.out;

import java.util.Optional;

import com.kaditsm.auth.domain.model.AccessToken;
import com.kaditsm.auth.domain.model.RefreshToken;

public interface TokenParserPort {
    Optional<AccessToken> parseAccessToken(String token);

    RefreshToken parseRefreshToken(String token);
}
