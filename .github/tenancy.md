# Tenant boundaries

The hosted Auth job uses disposable data and verifies the following decisions both through Gateway and at the individual HTTP services.

| Service | Authority | Expected behavior |
| --- | --- | --- |
| Gateway | Verified access token | Remove caller identity and role headers, forward the bearer token and set the subject header. |
| Auth | Token subject and tenant | List and read identities in the same tenant. Reject another tenant's identity read and any edit by another subject with 403. |
| User | Token subject, scoped tenant context and EF query filter | Return 404 for a profile outside the tenant. Keep searches tenant-scoped. Update only the caller's profile even with conflicting headers. |
| Project | Membership for the token subject | Hide the project from nonmembers with 404. Reject member administration by ordinary members with 403. Removing a member ends access. |

## Admission and project ownership

Registration currently accepts a caller-selected nonempty tenant ID. Auth signs that assignment without consulting the tenant registry or checking an invitation. A signed claim alone cannot establish who was entitled to join. The test uses this behavior to create disposable fixtures. Do not rely on tenant IDs as secrets.

Project stores a globally unique key, an owner identity and memberships keyed by project and identity. It checks the presence of a tenant claim but does not store a project tenant or validate the tenant of a member being added. An administrator can therefore grant access across tenants. Permission's project relations describe allowed actions and do not establish tenant ownership.

## Approved policies pending implementation

Joining an existing tenant requires approval by an administrator of that tenant ([#129](https://github.com/kadadana/kaditsm/issues/129)). A user from another tenant can join a project by accepting an explicit invitation ([#130](https://github.com/kadadana/kaditsm/issues/130)). An accepted invitation grants only the assigned project role and leaves the home tenant unchanged. Neither policy is enforced by the current membership checks.

Derive the tenant of new projects from the verified creator. For existing projects, resolve the owner's tenant through an authorized identity service contract. Check each member against that tenant. Flag missing owners, unresolved identities and external memberships without invitation evidence for owner review. Never infer a tenant from the first reader, a client header or a project key.

Preserve existing IDs and globally unique keys. Inventory each environment again before rollout. Use an additive Flyway migration, reconcile existing rows and verify membership counts before enforcing a required tenant. Check the tenant on every project read and write and validate membership additions against an authoritative service. Keep ambiguous rows inaccessible pending review. A downgrade to membership-only checks could restore cross-tenant access, so prefer a forward fix.

The verification changes affect hosted tests and documentation only. They require no deployment, migration or data rollback. Revert the test changes to restore the previous coverage.
