using System.Net;
using System.Net.Http.Json;
using System.Text.Json;
using Grpc.Net.Client;
using PermissionService.Api.Grpc.V1;
using PermissionService.Domain;

namespace PermissionService.IntegrationTests;

public class RestToGrpcTests(TestIssuer issuer) : IClassFixture<TestIssuer>
{
    private static readonly Uri Rest = new("http://127.0.0.1:8085/v1/");

    [Fact]
    public async Task Management_requires_an_access_token_for_the_expected_audience()
    {
        using var client = new HttpClient { BaseAddress = Rest };
        var user = Guid.NewGuid();
        var tenant = Guid.NewGuid();

        using var anonymous = await client.GetAsync("actions");
        Assert.Equal(HttpStatusCode.Unauthorized, anonymous.StatusCode);
        client.DefaultRequestHeaders.Authorization = issuer.Bearer(user, tenant, "wrong-audience");
        using var rejected = await client.GetAsync("actions");
        Assert.Equal(HttpStatusCode.Unauthorized, rejected.StatusCode);
        client.DefaultRequestHeaders.Authorization = issuer.Bearer(user, tenant);
        using var authenticated = await client.GetAsync("actions");
        Assert.Equal(HttpStatusCode.OK, authenticated.StatusCode);
    }

    [Fact]
    public async Task Authenticated_role_assignment_and_revocation_are_visible_to_grpc()
    {
        var tenant = Guid.NewGuid();
        var adminId = Guid.NewGuid();
        var memberId = Guid.NewGuid();
        var outsiderId = Guid.NewGuid();
        var projectId = Guid.NewGuid();
        using var admin = new HttpClient { BaseAddress = Rest };
        using var outsider = new HttpClient { BaseAddress = Rest };
        using var channel = GrpcChannel.ForAddress("http://127.0.0.1:9085");
        var grpc = new PermissionCheck.PermissionCheckClient(channel);

        admin.DefaultRequestHeaders.Authorization = issuer.Bearer(adminId, tenant);
        outsider.DefaultRequestHeaders.Authorization = issuer.Bearer(outsiderId, Guid.NewGuid());

        using var store = SpiceDbStoreTests.CreateStore();
        var grant = new Relationship(new ObjectRef("platform", "main"), "admin",
            new SubjectRef(new ObjectRef("user", adminId.ToString())));
        Guid? roleId = null;
        Guid? bindingId = null;
        try
        {
            await store.WriteAsync([new(UpdateOp.Touch, grant)], default);
            var role = await ReadAsync(await admin.PostAsJsonAsync("roles",
                new { name = $"viewer-{projectId}", actions = new[] { "view" } }), HttpStatusCode.Created);
            roleId = role.GetProperty("id").GetGuid();
            var binding = await ReadAsync(await admin.PostAsJsonAsync("bindings",
                new { roleId, scope = new { type = "project", id = projectId } }), HttpStatusCode.Created);
            bindingId = binding.GetProperty("bindingId").GetGuid();
            Assert.False(await CanView(memberId, binding));

            var assignments = $"bindings/{bindingId}/assignments";
            var assigned = await ReadAsync(await admin.PostAsJsonAsync(assignments,
                new { subject = new { type = "user", id = memberId } }));
            Assert.True(await CanView(memberId, assigned));

            // The gRPC contract identifies subjects by user ID, independently of the REST tenant claim.
            using var forbidden = await outsider.PostAsJsonAsync(assignments,
                new { subject = new { type = "user", id = outsiderId } });
            Assert.Equal(HttpStatusCode.Forbidden, forbidden.StatusCode);
            Assert.False(await CanView(outsiderId, assigned));

            var revoked = await ReadAsync(await admin.DeleteAsync($"{assignments}/user/{memberId}"));
            Assert.False(await CanView(memberId, revoked));
        }
        finally
        {
            try
            {
                if (bindingId.HasValue)
                    await ReadAsync(await admin.DeleteAsync($"bindings/{bindingId}"));
                if (roleId.HasValue)
                {
                    using var deleted = await admin.DeleteAsync($"roles/{roleId}");
                    Assert.Equal(HttpStatusCode.NoContent, deleted.StatusCode);
                }
            }
            finally
            {
                await store.WriteAsync([new(UpdateOp.Delete, grant)], default);
            }
        }

        async Task<bool> CanView(Guid user, JsonElement write)
        {
            var token = write.GetProperty("consistencyToken").GetString();
            Assert.False(string.IsNullOrWhiteSpace(token));
            var result = await grpc.CheckAsync(new CheckRequest
            {
                Subject = new SubjectReference { Object = new ObjectReference { Type = "user", Id = user.ToString() } },
                Permission = "view",
                Resource = new ObjectReference { Type = "project", Id = projectId.ToString() },
                ConsistencyToken = token
            });
            return result.Allowed;
        }
    }

    private static async Task<JsonElement> ReadAsync(HttpResponseMessage response, HttpStatusCode expected = HttpStatusCode.OK)
    {
        using (response)
        {
            Assert.Equal(expected, response.StatusCode);
            return await response.Content.ReadFromJsonAsync<JsonElement>();
        }
    }
}
