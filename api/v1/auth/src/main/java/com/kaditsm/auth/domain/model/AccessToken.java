package com.kaditsm.auth.domain.model;

import java.time.Instant;
import java.util.UUID;

public record AccessToken(UUID id, UUID identityId, UUID tenantId, Instant expiresAt) {
}
