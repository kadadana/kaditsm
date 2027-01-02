// UserService.Infrastructure/Repositories/UserProfileRepository.cs
using Microsoft.EntityFrameworkCore;
using UserService.Application.Abstractions;
using UserService.Domain.Entities;
using UserService.Infrastructure.Persistence;

namespace UserService.Infrastructure.Repositories;

internal sealed class UserProfileRepository(UserDbContext db, ITenantContext tenant) : IUserProfileRepository
{
    public Task<UserProfile?> GetByIdAsync(Guid id, CancellationToken ct) =>
        db.UserProfiles.FirstOrDefaultAsync(p => p.Id == id, ct);

    public async Task<(IReadOnlyList<UserProfile> Items, int TotalCount)> SearchAsync(
        string? term, int page, int pageSize, CancellationToken ct)
    {
        var query = db.UserProfiles.AsNoTracking();

        if (!string.IsNullOrWhiteSpace(term))
        {
            var escaped = term.Replace("\\", "\\\\").Replace("%", "\\%").Replace("_", "\\_");
            query = query.Where(p => EF.Functions.ILike(p.DisplayName, $"%{escaped}%"));
        }

        var total = await query.CountAsync(ct);

        var items = await query
            .OrderBy(p => p.DisplayName).ThenBy(p => p.Id)
            .Skip((page - 1) * pageSize)
            .Take(pageSize)
            .ToListAsync(ct);

        return (items, total);
    }

    public Task AddIfMissingAsync(UserProfile profile, CancellationToken ct)
    {
        // Query filters only apply to reads. Never reassign an existing identity on replay.
        if (profile.TenantId == Guid.Empty || profile.TenantId != tenant.TenantId)
            throw new InvalidOperationException("The profile must belong to the current tenant.");

        return db.Database.ExecuteSqlInterpolatedAsync($"""
            INSERT INTO user_profiles (id, tenant_id, display_name, locale, timezone, created_at, updated_at)
            VALUES ({profile.Id}, {profile.TenantId}, {profile.DisplayName}, {profile.Locale},
                    {profile.Timezone}, {profile.CreatedAt}, {profile.UpdatedAt})
            ON CONFLICT (id) DO NOTHING
            """, ct);
    }

    public Task SaveChangesAsync(CancellationToken ct) => db.SaveChangesAsync(ct);
}
