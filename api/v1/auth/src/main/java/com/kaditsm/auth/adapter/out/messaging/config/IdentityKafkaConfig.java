package com.kaditsm.auth.adapter.out.messaging.config;

import java.util.Map;
import org.apache.kafka.clients.producer.KafkaProducer;
import org.apache.kafka.clients.producer.Producer;
import org.apache.kafka.common.serialization.StringSerializer;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Lazy;
import org.springframework.scheduling.annotation.EnableScheduling;

@Configuration
@EnableScheduling
public class IdentityKafkaConfig {
    @Bean
    @Lazy
    public Producer<String, String> identityProducer(
            @Value("${identity.kafka.bootstrap-servers}") String brokers) {
        return new KafkaProducer<>(Map.of(
                "bootstrap.servers", brokers,
                "acks", "all",
                "enable.idempotence", true,
                "max.block.ms", 5000,
                "request.timeout.ms", 5000,
                "delivery.timeout.ms", 15000),
                new StringSerializer(), new StringSerializer());
    }
}
