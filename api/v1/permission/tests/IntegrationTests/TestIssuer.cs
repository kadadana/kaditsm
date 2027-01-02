using System.Net;
using System.Net.Http.Headers;
using System.Security.Cryptography;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Hosting;
using Microsoft.IdentityModel.JsonWebTokens;
using Microsoft.IdentityModel.Tokens;

namespace PermissionService.IntegrationTests;

// Start a fresh Development host per test run because it caches the JWKS.
public sealed class TestIssuer : IAsyncLifetime
{
    private readonly RSA _rsa = RSA.Create(2048);
    private readonly string _kid = Guid.NewGuid().ToString();
    private readonly WebApplication _app;

    public TestIssuer()
    {
        var builder = WebApplication.CreateSlimBuilder();
        builder.WebHost.ConfigureKestrel(options => options.Listen(IPAddress.Loopback, 18080));
        _app = builder.Build();

        var key = _rsa.ExportParameters(false);
        var jwk = new
        {
            kty = "RSA", use = "sig", alg = "RS256", kid = _kid,
            n = Base64UrlEncoder.Encode(key.Modulus!),
            e = Base64UrlEncoder.Encode(key.Exponent!)
        };
        _app.MapGet("/.well-known/jwks.json", () => new { keys = new[] { jwk } });
    }

    public Task InitializeAsync() => _app.StartAsync();

    public AuthenticationHeaderValue Bearer(Guid user, Guid tenant, string audience = "kaditsm-api")
    {
        var key = new RsaSecurityKey(_rsa) { KeyId = _kid };
        var token = new JsonWebTokenHandler().CreateToken(new SecurityTokenDescriptor
        {
            Issuer = "kaditsm-ci",
            Audience = audience,
            Expires = DateTime.UtcNow.AddMinutes(5),
            SigningCredentials = new SigningCredentials(key, SecurityAlgorithms.RsaSha256),
            Claims = new Dictionary<string, object>
            {
                ["sub"] = user.ToString(),
                ["jti"] = Guid.NewGuid().ToString(),
                ["tenant_id"] = tenant.ToString(),
                ["role"] = "member"
            }
        });
        return new AuthenticationHeaderValue("Bearer", token);
    }

    public async Task DisposeAsync()
    {
        _rsa.Dispose();
        await _app.StopAsync();
        await _app.DisposeAsync();
    }
}
