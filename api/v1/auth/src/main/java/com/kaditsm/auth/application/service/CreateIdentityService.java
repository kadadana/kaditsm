package com.kaditsm.auth.application.service;

import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import com.kaditsm.auth.application.port.in.CreateIdentityUseCase;
import com.kaditsm.auth.application.port.out.IdentityRepositoryPort;
import com.kaditsm.auth.application.port.out.IdentityOutboxPort;
import com.kaditsm.auth.domain.event.IdentityCreated;
import com.kaditsm.auth.domain.exception.EmailAlreadyExistsException;
import com.kaditsm.auth.domain.model.Identity;

import jakarta.transaction.Transactional;

@Service
@Transactional
public class CreateIdentityService implements CreateIdentityUseCase {
    private final IdentityRepositoryPort identityRepository;
    private final PasswordEncoder passwordEncoder;
    private final IdentityOutboxPort outbox;

    public CreateIdentityService(IdentityRepositoryPort identityRepository, PasswordEncoder passwordEncoder,
            IdentityOutboxPort outbox) {
        this.identityRepository = identityRepository;
        this.passwordEncoder = passwordEncoder;
        this.outbox = outbox;
    }

    @Override
    public Identity create(CreateIdentityCommand command) {
        if (identityRepository.findByEmail(command.email()).isPresent()) {
            throw new EmailAlreadyExistsException("An identity with the provided email already exists.");
        }

        String passwordHash = passwordEncoder.encode(command.rawPassword());
        Identity identity = Identity.create(command.tenantId(), command.email(), passwordHash);

        Identity saved = identityRepository.save(identity);
        outbox.enqueue(IdentityCreated.from(saved));
        return saved;
    }
}
