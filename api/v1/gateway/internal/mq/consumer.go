package mq

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

type TokenBlacklistedPayload struct {
	TokenJti      string    `json:"tokenJti"`
	IdentityId    string    `json:"identityId"`
	BlacklistedAt time.Time `json:"blacklistedAt"`
	ExpiresAt     time.Time `json:"expiresAt"`
}

type blacklistWriter interface {
	AddToBlacklist(context.Context, string, time.Duration) error
}

type BlacklistConsumer struct {
	conn             *amqp.Connection
	channel          *amqp.Channel
	queueName        string
	blacklistService blacklistWriter
}

func NewBlacklistConsumer(
	amqpURL, exchange, routingKey, queue string,
	bs blacklistWriter,
) (*BlacklistConsumer, error) {
	conn, err := amqp.Dial(amqpURL)
	if err != nil {
		return nil, fmt.Errorf("failed to connect to rabbitmq: %w", err)
	}

	ch, err := conn.Channel()
	if err != nil {
		conn.Close()
		return nil, fmt.Errorf("failed to open rabbitmq channel: %w", err)
	}

	err = ch.ExchangeDeclare(
		exchange,
		"topic",
		true,
		false,
		false,
		false,
		nil,
	)
	if err != nil {
		ch.Close()
		conn.Close()
		return nil, fmt.Errorf("failed to declare exchange: %w", err)
	}

	q, err := ch.QueueDeclare(
		queue,
		true,
		false,
		false,
		false,
		nil,
	)
	if err != nil {
		ch.Close()
		conn.Close()
		return nil, fmt.Errorf("failed to declare queue: %w", err)
	}

	err = ch.QueueBind(
		q.Name,
		routingKey,
		exchange,
		false,
		nil,
	)
	if err != nil {
		ch.Close()
		conn.Close()
		return nil, fmt.Errorf("failed to bind queue to exchange: %w", err)
	}

	return &BlacklistConsumer{
		conn:             conn,
		channel:          ch,
		queueName:        q.Name,
		blacklistService: bs,
	}, nil
}

// Consume blocks until the broker disconnects or the gateway shuts down.
func (c *BlacklistConsumer) Consume(ctx context.Context) error {
	if err := c.channel.Qos(1, 0, false); err != nil {
		return err
	}
	msgs, err := c.channel.Consume(c.queueName, "gateway-blacklist-consumer", false, false, false, false, nil)
	if err != nil {
		return err
	}
	log.Print("[RabbitMQ] Listening for token revocations")
	for {
		select {
		case <-ctx.Done():
			return nil
		case d, ok := <-msgs:
			if !ok {
				return errors.New("revocation channel closed")
			}
			if err := c.handle(ctx, d, time.Now()); err != nil {
				return err
			}
		}
	}
}

func (c *BlacklistConsumer) handle(ctx context.Context, d amqp.Delivery, now time.Time) error {
	var payload TokenBlacklistedPayload
	if err := json.Unmarshal(d.Body, &payload); err != nil || payload.TokenJti == "" || payload.ExpiresAt.IsZero() {
		log.Print("[RabbitMQ] Rejecting invalid revocation message")
		return d.Nack(false, false)
	}
	ttl := payload.ExpiresAt.Sub(now)
	if ttl > 0 {
		if err := c.blacklistService.AddToBlacklist(ctx, payload.TokenJti, ttl); err != nil {
			if nackErr := d.Nack(false, true); nackErr != nil {
				return nackErr
			}
			return err
		}
	}
	return d.Ack(false)
}

func (c *BlacklistConsumer) Close() {
	if c.channel != nil {
		_ = c.channel.Close()
	}
	if c.conn != nil {
		_ = c.conn.Close()
	}
}
