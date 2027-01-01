package com.kaditsm.auth.adapter.out.persistence.refreshtoken;

import java.time.Instant;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;

public interface RefreshTokenJpaRepository extends JpaRepository<RefreshTokenJpaEntity, UUID> {
    @Modifying
    @Query("""
            update RefreshTokenJpaEntity t set t.revoked = true
            where t.id = :id and t.identityId = :identityId and t.revoked = false and t.expiresAt > :now
            """)
    int revokeActive(UUID id, UUID identityId, Instant now);
}
