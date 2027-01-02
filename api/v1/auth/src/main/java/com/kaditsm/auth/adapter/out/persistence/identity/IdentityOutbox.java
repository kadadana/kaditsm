package com.kaditsm.auth.adapter.out.persistence.identity;

import com.kaditsm.auth.application.port.out.IdentityOutboxPort;
import com.kaditsm.auth.domain.event.IdentityCreated;
import java.sql.Timestamp;
import java.util.List;
import java.util.UUID;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Repository;
import org.springframework.transaction.annotation.Propagation;
import org.springframework.transaction.annotation.Transactional;

@Repository
public class IdentityOutbox implements IdentityOutboxPort {
    private final JdbcTemplate jdbc;

    public IdentityOutbox(JdbcTemplate jdbc) {
        this.jdbc = jdbc;
    }

    @Override
    @Transactional(propagation = Propagation.MANDATORY)
    public void enqueue(IdentityCreated event) {
        jdbc.update("""
                INSERT INTO identity_created_outbox (event_id, identity_id, tenant_id, email, occurred_at)
                VALUES (?, ?, ?, ?, ?)
                """, event.eventId(), event.identityId(), event.tenantId(), event.email(),
                Timestamp.from(event.occurredAt()));
    }

    @Override
    public List<IdentityCreated> pending() {
        return jdbc.query("""
                SELECT event_id, identity_id, tenant_id, email, occurred_at FROM identity_created_outbox
                ORDER BY occurred_at, event_id LIMIT 25
                """, (row, index) -> new IdentityCreated(row.getObject("event_id", UUID.class),
                row.getObject("identity_id", UUID.class), row.getObject("tenant_id", UUID.class),
                row.getString("email"), null, row.getTimestamp("occurred_at").toInstant()));
    }

    @Override
    public void acknowledge(UUID eventId) {
        jdbc.update("DELETE FROM identity_created_outbox WHERE event_id = ?", eventId);
    }
}
