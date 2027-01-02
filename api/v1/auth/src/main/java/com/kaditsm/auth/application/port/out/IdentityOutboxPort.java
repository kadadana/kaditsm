package com.kaditsm.auth.application.port.out;

import com.kaditsm.auth.domain.event.IdentityCreated;
import java.util.List;
import java.util.UUID;

public interface IdentityOutboxPort {
    void enqueue(IdentityCreated event);
    List<IdentityCreated> pending();
    void acknowledge(UUID eventId);
}
