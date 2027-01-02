using Microsoft.AspNetCore.Authentication.JwtBearer;
using Microsoft.IdentityModel.JsonWebTokens;
using System.Text.Json;

internal static class AuthSession
{
    private sealed record Identity(Guid Id, Guid TenantId, bool Active);

    // Direct REST calls do not pass through Gateway's revocation check.
    public static async Task ValidateAsync(TokenValidatedContext context)
    {
        if (context.SecurityToken is not JsonWebToken token
            || !Guid.TryParse(context.Principal?.FindFirst("sub")?.Value, out var subject)
            || !Guid.TryParse(context.Principal?.FindFirst("tenant_id")?.Value, out var tenant))
        {
            context.Fail("Missing identity claims.");
            return;
        }

        using var client = context.HttpContext.RequestServices
            .GetRequiredService<IHttpClientFactory>().CreateClient("Auth");
        using var request = new HttpRequestMessage(HttpMethod.Get, $"/identities/{subject}");
        request.Headers.Authorization = new("Bearer", token.EncodedToken);
        var ct = context.HttpContext.RequestAborted;
        try
        {
            using var response = await client.SendAsync(request, ct);
            if (response.IsSuccessStatusCode)
            {
                var identity = await response.Content.ReadFromJsonAsync<Identity>(ct);
                if (identity is { Active: true } && identity.Id == subject && identity.TenantId == tenant)
                    return;
            }
        }
        catch (Exception ex) when (ex is HttpRequestException or TaskCanceledException or JsonException)
        {
            context.HttpContext.RequestServices.GetRequiredService<ILoggerFactory>()
                .CreateLogger("AuthSession").LogWarning("Auth check failed ({ErrorType})", ex.GetType().Name);
        }

        context.Fail("The access token could not be confirmed.");
    }
}
