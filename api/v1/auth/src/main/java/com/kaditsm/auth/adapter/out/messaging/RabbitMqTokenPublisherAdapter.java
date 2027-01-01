package com.kaditsm.auth.adapter.out.messaging;

import com.kaditsm.auth.application.port.out.TokenEventPublisherPort;
import com.kaditsm.auth.domain.event.TokenBlacklistedEvent;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

import org.springframework.amqp.rabbit.connection.CorrelationData;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

@Component
public class RabbitMqTokenPublisherAdapter implements TokenEventPublisherPort {

    private final RabbitTemplate rabbitTemplate;
    private final String exchangeName;
    private final String routingKey;

    public RabbitMqTokenPublisherAdapter(
            RabbitTemplate rabbitTemplate,
            @Value("${rabbitmq.exchange.token-revocation:auth.token.exchange}") String exchangeName,
            @Value("${rabbitmq.routingkey.blacklisted-token:auth.token.blacklisted}") String routingKey) {
        this.rabbitTemplate = rabbitTemplate;
        this.exchangeName = exchangeName;
        this.routingKey = routingKey;
    }

    @Override
    public void publishTokenBlacklisted(TokenBlacklistedEvent event) {
        CorrelationData delivery = new CorrelationData();
        rabbitTemplate.convertAndSend(exchangeName, routingKey, event, delivery);
        try {
            var confirmation = delivery.getFuture().get(5, TimeUnit.SECONDS);
            if (!confirmation.ack() || delivery.getReturned() != null) {
                throw new IllegalStateException("Token revocation was not routed.");
            }
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            throw new IllegalStateException("Token revocation interrupted.", e);
        } catch (ExecutionException | TimeoutException e) {
            throw new IllegalStateException("Token revocation was not confirmed.", e);
        }
    }
}
