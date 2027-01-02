package com.kaditsm.auth.domain.event;

import com.kaditsm.auth.domain.model.Identity;
import java.time.Instant;
import java.util.UUID;

public record IdentityCreated(UUID eventId, UUID identityId, UUID tenantId, String email,
        String displayName, Instant occurredAt) {

    public static IdentityCreated from(Identity identity) {
        return new IdentityCreated(UUID.randomUUID(), identity.getId(), identity.getTenantId(),
                identity.getEmail(), null, identity.getCreatedAt());
    }
}
