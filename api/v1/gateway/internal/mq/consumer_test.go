package mq

import (
	"context"
	"encoding/json"
	"errors"
	"testing"
	"time"

	amqp "github.com/rabbitmq/amqp091-go"
)

type deliverySpy struct {
	amqp.Acknowledger
	result string
	key    string
	ttl    time.Duration
	fail   bool
}

func (s *deliverySpy) Ack(tag uint64, multiple bool) error {
	if tag != 7 || multiple {
		return errors.New("unexpected acknowledgment")
	}
	s.result = "ack"
	return nil
}

func (s *deliverySpy) Nack(tag uint64, multiple, requeue bool) error {
	if tag != 7 || multiple {
		return errors.New("unexpected rejection")
	}
	s.result = "reject"
	if requeue {
		s.result = "retry"
	}
	return nil
}

func (s *deliverySpy) AddToBlacklist(_ context.Context, key string, ttl time.Duration) error {
	if s.result != "" {
		return errors.New("acknowledged before storage")
	}
	s.key, s.ttl = key, ttl
	if s.fail {
		return errors.New("redis unavailable")
	}
	return nil
}

func TestDelivery(t *testing.T) {
	now := time.Now().UTC()
	body, _ := json.Marshal(TokenBlacklistedPayload{TokenJti: "access", ExpiresAt: now.Add(time.Minute)})
	for _, tc := range []struct {
		name        string
		body        []byte
		delay       time.Duration
		fail        bool
		result, key string
		ttl         time.Duration
	}{
		{"new", body, 0, false, "ack", "access", time.Minute},
		{"duplicate", body, 10 * time.Second, false, "ack", "access", 50 * time.Second},
		{"expired", body, time.Minute, false, "ack", "", 0},
		{"malformed", []byte("invalid"), 0, false, "reject", "", 0},
		{"missing fields", []byte("{}"), 0, false, "reject", "", 0},
		{"retry", body, 0, true, "retry", "access", time.Minute},
	} {
		t.Run(tc.name, func(t *testing.T) {
			spy := &deliverySpy{fail: tc.fail}
			consumer := BlacklistConsumer{blacklistService: spy}
			err := consumer.handle(t.Context(), amqp.Delivery{Acknowledger: spy, DeliveryTag: 7, Body: tc.body}, now.Add(tc.delay))
			if (err != nil) != tc.fail || spy.result != tc.result || spy.key != tc.key || spy.ttl != tc.ttl {
				t.Fatalf("delivery result %+v, error %v", spy, err)
			}
		})
	}
}
