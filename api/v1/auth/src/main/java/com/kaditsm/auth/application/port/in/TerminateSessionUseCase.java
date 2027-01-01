package com.kaditsm.auth.application.port.in;

import java.util.UUID;
import com.kaditsm.auth.domain.model.AccessToken;

public interface TerminateSessionUseCase {
    void terminateSession(UUID jti, AccessToken accessToken);
}