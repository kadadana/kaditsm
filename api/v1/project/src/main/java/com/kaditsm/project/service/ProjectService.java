package com.kaditsm.project.service;

import org.springframework.security.access.AccessDeniedException;

import java.util.List;
import java.util.UUID;

import org.springframework.stereotype.Service;

import com.kaditsm.project.dto.AddMemberRequest;
import com.kaditsm.project.dto.CreateProjectRequest;
import com.kaditsm.project.dto.ProjectResponse;
import com.kaditsm.project.entity.Project;
import com.kaditsm.project.entity.ProjectMember;
import com.kaditsm.project.entity.ProjectRole;
import com.kaditsm.project.entity.ProjectStatus;
import com.kaditsm.project.exception.BusinessRuleException;
import com.kaditsm.project.exception.DuplicateProjectKeyException;
import com.kaditsm.project.exception.ProjectNotFoundException;
import com.kaditsm.project.repository.ProjectMemberRepository;
import com.kaditsm.project.repository.ProjectRepository;

import jakarta.transaction.Transactional;
import lombok.RequiredArgsConstructor;

@Service
@RequiredArgsConstructor
public class ProjectService {
    private final ProjectRepository projects;
    private final ProjectMemberRepository members;

    @Transactional
    public ProjectResponse create(CreateProjectRequest req, UUID currentUserId) {
        if (projects.existsByKey(req.key()))
            throw new DuplicateProjectKeyException(req.key());

        var p = new Project();
        p.setKey(req.key());
        p.setName(req.name());
        p.setDescription(req.description());
        p.setOwnerId(currentUserId);
        projects.save(p);

        var m = new ProjectMember();
        m.setProjectId(p.getId());
        m.setUserId(currentUserId);
        m.setRole(ProjectRole.ADMIN);
        members.save(m);

        return ProjectResponse.from(p);
    }

    @Transactional
    public List<ProjectResponse> listForUser(UUID userId) {
        return projects.findAllByMember(userId).stream().map(ProjectResponse::from).toList();
    }

    @Transactional
    public ProjectResponse get(String key, UUID actorId) {
        return ProjectResponse.from(findForMember(key, actorId, false));
    }

    @Transactional
    public void addMember(String key, AddMemberRequest req, UUID actorId) {
        var p = findForMember(key, actorId, true);
        if (p.getStatus() == ProjectStatus.ARCHIVED)
            throw new BusinessRuleException("Archived project");
        if (members.existsByProjectIdAndUserId(p.getId(), req.userId()))
            throw new BusinessRuleException("Already a member");

        var m = new ProjectMember();
        m.setProjectId(p.getId());
        m.setUserId(req.userId());
        m.setRole(req.role());
        members.save(m);
    }

    @Transactional
    public void removeMember(String key, UUID userId, UUID actorId) {
        var p = findForMember(key, actorId, true);
        var m = members.findByProjectIdAndUserId(p.getId(), userId)
                .orElseThrow(() -> new BusinessRuleException("Not a member"));
        if (m.getRole() == ProjectRole.ADMIN
                && members.countByProjectIdAndRole(p.getId(), ProjectRole.ADMIN) == 1)
            throw new BusinessRuleException("Cannot remove the last admin");
        members.delete(m);
    }

    @Transactional
    public void archive(String key, UUID actorId) {
        findForMember(key, actorId, true).setStatus(ProjectStatus.ARCHIVED);
    }

    private Project findForMember(String key, UUID actorId, boolean adminRequired) {
        Project project = projects.findByKey(key).orElseThrow(() -> new ProjectNotFoundException(key));
        ProjectMember member = members.findByProjectIdAndUserId(project.getId(), actorId)
                .orElseThrow(() -> new ProjectNotFoundException(key));
        if (adminRequired && member.getRole() != ProjectRole.ADMIN) {
            throw new AccessDeniedException("Project administrator required");
        }
        return project;
    }
}
