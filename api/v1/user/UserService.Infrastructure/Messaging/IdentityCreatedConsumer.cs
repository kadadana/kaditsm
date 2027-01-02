using System.Text.Json;
using Confluent.Kafka;
using Microsoft.Extensions.DependencyInjection;
using Microsoft.Extensions.Hosting;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Options;
using UserService.Application.Abstractions;
using UserService.Infrastructure.Tenancy;

namespace UserService.Infrastructure.Messaging;

internal sealed class IdentityCreatedConsumer(
    IServiceScopeFactory scopes,
    IOptions<KafkaOptions> options,
    ILogger<IdentityCreatedConsumer> logger) : BackgroundService
{
    private static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web);
    protected override async Task ExecuteAsync(CancellationToken ct)
    {
        while (!ct.IsCancellationRequested)
        {
            try
            {
                await RunAsync(ct);
            }
            catch (KafkaException ex) when (!ct.IsCancellationRequested)
            {
                logger.LogWarning("Kafka error {Code}. Rejoining the group in 5s.", ex.Error.Code);
                await Task.Delay(TimeSpan.FromSeconds(5), ct);
            }
        }
    }

    private async Task RunAsync(CancellationToken ct)
    {
        var o = options.Value;

        var config = new ConsumerConfig
        {
            BootstrapServers = o.BootstrapServers,
            GroupId = o.GroupId,
            AllowAutoCreateTopics = true,
            AutoOffsetReset = AutoOffsetReset.Earliest,
            EnableAutoCommit = false
        };

        using var consumer = new ConsumerBuilder<string, string>(config).Build();
        consumer.Subscribe(o.IdentityTopic);

        try
        {
            while (!ct.IsCancellationRequested)
            {
                var result = consumer.Consume(ct);
                var evt = Deserialize(result.Message.Value);

                if (evt is not null)
                    await HandleWithRetryAsync(evt, ct);
                else
                    logger.LogWarning("Skipping invalid identity event at {Offset}", result.TopicPartitionOffset);

                consumer.Commit(result);
            }
        }
        catch (OperationCanceledException) { }
        finally
        {
            consumer.Close();
        }
    }

    private static IdentityCreatedEvent? Deserialize(string? json)
    {
        if (string.IsNullOrWhiteSpace(json))
            return null;

        try
        {
            var evt = JsonSerializer.Deserialize<IdentityCreatedEvent>(json, Json);
            if (evt is null || evt.EventId == Guid.Empty || evt.OccurredAt == default
                || evt.IdentityId == Guid.Empty || evt.TenantId == Guid.Empty
                || string.IsNullOrWhiteSpace(evt.Email) || evt.Email.IndexOf('@') < 1)
                return null;

            var name = string.IsNullOrWhiteSpace(evt.DisplayName)
                ? evt.Email.Split('@')[0].Trim()
                : evt.DisplayName.Trim();
            return name.Length is > 0 and <= 100 && !name.Contains('\0')
                ? evt with { DisplayName = name }
                : null;
        }
        catch (JsonException)
        {
            return null;
        }
    }

    private async Task HandleWithRetryAsync(IdentityCreatedEvent evt, CancellationToken ct)
    {
        while (true)
        {
            try
            {
                using var scope = scopes.CreateScope();
                scope.ServiceProvider.GetRequiredService<TenantContext>().Set(evt.TenantId);

                await scope.ServiceProvider
                    .GetRequiredService<IUserProfileService>()
                    .EnsureCreatedAsync(evt.IdentityId, evt.TenantId, evt.DisplayName!, ct);

                return;
            }
            catch (Exception ex) when (!ct.IsCancellationRequested)
            {
                logger.LogWarning(ex, "Failed to process {IdentityId}, retrying in 5s", evt.IdentityId);
                await Task.Delay(TimeSpan.FromSeconds(5), ct);
            }
        }
    }
}
