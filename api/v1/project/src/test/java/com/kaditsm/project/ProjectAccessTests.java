package com.kaditsm.project;

import java.util.Optional;
import java.util.UUID;

import org.junit.jupiter.api.Test;
import org.springframework.security.access.AccessDeniedException;

import com.kaditsm.project.entity.Project;
import com.kaditsm.project.entity.ProjectMember;
import com.kaditsm.project.entity.ProjectRole;
import com.kaditsm.project.entity.ProjectStatus;
import com.kaditsm.project.exception.ProjectNotFoundException;
import com.kaditsm.project.repository.ProjectMemberRepository;
import com.kaditsm.project.repository.ProjectRepository;
import com.kaditsm.project.service.ProjectService;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.Mockito.*;

class ProjectAccessTests {
    @Test
    void readsRequireMembershipAndChangesRequireProjectAdmin() {
        var projects = mock(ProjectRepository.class);
        var members = mock(ProjectMemberRepository.class);
        var service = new ProjectService(projects, members);
        var actor = UUID.randomUUID();
        var project = new Project();
        project.setId(UUID.randomUUID());
        project.setKey("AB");
        when(projects.findByKey("AB")).thenReturn(Optional.of(project));
        assertThrows(ProjectNotFoundException.class, () -> service.get("AB", actor));

        var member = new ProjectMember();
        member.setRole(ProjectRole.MEMBER);
        when(members.findByProjectIdAndUserId(project.getId(), actor)).thenReturn(Optional.of(member));
        assertDoesNotThrow(() -> service.get("AB", actor));
        assertThrows(AccessDeniedException.class, () -> service.archive("AB", actor));
        assertThrows(AccessDeniedException.class, () -> service.removeMember("AB", actor, actor));
        assertThrows(AccessDeniedException.class, () -> service.addMember("AB", null, actor));
        member.setRole(ProjectRole.ADMIN);
        service.archive("AB", actor);
        assertEquals(ProjectStatus.ARCHIVED, project.getStatus());
    }
}
