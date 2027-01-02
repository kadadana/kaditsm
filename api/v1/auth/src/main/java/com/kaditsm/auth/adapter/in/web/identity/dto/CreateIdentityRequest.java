package com.kaditsm.auth.adapter.in.web.identity.dto;

import java.util.UUID;

import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.AssertTrue;

public record CreateIdentityRequest(
        @NotNull(message = "Tenant ID necessary") 
        UUID tenantId,

        @NotBlank(message = "Email can not be null")
        @Size(max = 150)
        @Email(message = "Invalid Email") 
        String email,

        @NotBlank
        @Size(min = 8, message = "The password must be at least 8 characters") 
        String password) {
    @AssertTrue(message = "Tenant ID must not be empty")
    public boolean isTenantIdValid() {
        return tenantId == null || !tenantId.equals(new UUID(0, 0));
    }
}
