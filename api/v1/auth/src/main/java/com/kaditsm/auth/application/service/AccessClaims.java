package com.kaditsm.auth.application.service;

import java.util.Map;
import org.springframework.stereotype.Component;
import com.kaditsm.auth.application.port.out.IdentityRoleRepositoryPort;
import com.kaditsm.auth.domain.model.Identity;
import com.kaditsm.auth.domain.model.IdentityRole;

@Component
public class AccessClaims {
    private final IdentityRoleRepositoryPort roles;

    public AccessClaims(IdentityRoleRepositoryPort roles) {
        this.roles = roles;
    }

    public Map<String, Object> forIdentity(Identity identity) {
        String role = roles.findById(identity.getId()).map(IdentityRole::getRole).orElse("member");
        return Map.of("tenant_id", identity.getTenantId().toString(), "role", role);
    }
}
