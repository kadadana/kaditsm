package com.kaditsm.auth.adapter.out.messaging;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.kaditsm.auth.application.port.out.IdentityOutboxPort;
import com.kaditsm.auth.domain.event.IdentityCreated;
import java.util.concurrent.TimeUnit;
import org.apache.kafka.clients.producer.Producer;
import org.apache.kafka.clients.producer.ProducerRecord;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Lazy;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Component;

@Component
@Lazy(false)
@ConditionalOnProperty(name = "identity.kafka.publish", havingValue = "true", matchIfMissing = true)
public class IdentityCreatedPublisher {
    private static final Logger log = LoggerFactory.getLogger(IdentityCreatedPublisher.class);
    private final IdentityOutboxPort outbox;
    private final ObjectProvider<Producer<String, String>> producer;
    private final ObjectMapper json;
    private final String topic;

    public IdentityCreatedPublisher(IdentityOutboxPort outbox,
            ObjectProvider<Producer<String, String>> producer, ObjectMapper json,
            @Value("${identity.kafka.topic}") String topic) {
        this.outbox = outbox;
        this.producer = producer;
        this.json = json;
        this.topic = topic;
    }

    @Scheduled(fixedDelay = 2000)
    public void publishPending() {
        // Release the database connection before waiting for Kafka. A crash after
        // acknowledgement can replay the same event, including its original ID.
        for (IdentityCreated event : outbox.pending()) {
            try {
                var record = new ProducerRecord<>(topic, event.identityId().toString(),
                        json.writeValueAsString(event));
                producer.getObject().send(record).get(20, TimeUnit.SECONDS);
                outbox.acknowledge(event.eventId());
            } catch (InterruptedException ex) {
                Thread.currentThread().interrupt();
                return;
            } catch (Exception ex) {
                log.warn("Identity event {} remains pending ({}). Retrying later.",
                        event.eventId(), ex.getClass().getSimpleName());
                return;
            }
        }
    }
}
