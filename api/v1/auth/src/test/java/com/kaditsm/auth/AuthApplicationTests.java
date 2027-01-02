package com.kaditsm.auth;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.kaditsm.auth.application.port.in.CreateIdentityUseCase;
import com.kaditsm.auth.application.port.in.CreateIdentityUseCase.CreateIdentityCommand;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.support.TransactionTemplate;

@SpringBootTest(properties = "identity.kafka.publish=false")
class AuthApplicationTests {

    @Test
    void rollbackDiscardsBothIdentityAndEvent(@Autowired CreateIdentityUseCase identities,
            @Autowired TransactionTemplate transaction, @Autowired JdbcTemplate jdbc) {
        String email = UUID.randomUUID() + "@example.invalid";
        String count = "SELECT count(*) FROM identity_created_outbox WHERE email = ?";
        transaction.executeWithoutResult(status -> {
            identities.create(new CreateIdentityCommand(UUID.randomUUID(), email, UUID.randomUUID().toString()));
            assertEquals(1, jdbc.queryForObject(count, Integer.class, email));
            status.setRollbackOnly();
        });
        assertEquals(0, jdbc.queryForObject(count, Integer.class, email));
        assertEquals(0, jdbc.queryForObject("SELECT count(*) FROM identities WHERE email = ?", Integer.class, email));
    }

}
