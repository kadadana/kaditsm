package main

import (
	"context"
	"crypto/rand"
	"crypto/rsa"
	"encoding/base64"
	"encoding/json"
	"math/big"
	"net/http"
	"net/http/httptest"
	"net/url"
	"sync/atomic"
	"testing"
	"time"

	"gateway/internal/config"
	"gateway/internal/jwks"
	"gateway/internal/middleware"
	"gateway/internal/proxy"

	"github.com/golang-jwt/jwt/v5"
)

type revokedTokens map[string]bool

func (revoked revokedTokens) IsBlacklisted(_ context.Context, id string) (bool, error) {
	return revoked[id], nil
}

func TestGateway(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	var available atomic.Bool
	keys := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if !available.Load() {
			w.WriteHeader(503)
			return
		}
		encode := base64.RawURLEncoding.EncodeToString
		json.NewEncoder(w).Encode(jwks.JSONWebKeySet{Keys: []jwks.JSONWebKey{{
			Kid: "current", Kty: "RSA", N: encode(key.N.Bytes()), E: encode(big.NewInt(int64(key.E)).Bytes()),
		}}})
	}))
	defer keys.Close()
	manager, err := jwks.NewKeyManager(keys.URL, "test")
	if manager == nil || err == nil {
		t.Fatal("expected retryable initial JWKS failure")
	}
	available.Store(true)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Header.Get("X-Tenant-Id") != "" || r.Header.Get("X-Role") != "" {
			t.Error("forwarded untrusted claims")
		}
		w.Header().Set("Path", r.URL.RequestURI())
		w.Header().Set("Subject", r.Header.Get("X-User-Id"))
		w.Header().Set("Bearer", r.Header.Get("Authorization"))
	}))
	defer upstream.Close()
	router := proxy.NewRouter()
	routes, err := config.LoadRoutes("../../routes.json")
	if err != nil {
		t.Fatal(err)
	}
	for _, route := range routes {
		target, err := url.Parse(route.TargetURL)
		if err != nil {
			t.Fatal(err)
		}
		if err := router.AddRoute(route.PathPrefix, upstream.URL+target.Path, route.StripPath); err != nil {
			t.Fatal(err)
		}
	}
	handler := middleware.Auth(manager)(middleware.Blacklist(revokedTokens{"blocked": true})(proxy.NewGatewayHandler(router)))
	request := func(method, path, token string, status int) *httptest.ResponseRecorder {
		t.Helper()
		req := httptest.NewRequest(method, path, nil)
		req.Header.Set("X-User-Id", "untrusted")
		req.Header.Set("X-Tenant-Id", "untrusted")
		req.Header.Set("X-Role", "untrusted")
		if token != "" {
			req.Header.Set("Authorization", "Bearer "+token)
		}
		result := httptest.NewRecorder()
		handler.ServeHTTP(result, req)
		if result.Code != status {
			t.Fatalf("%s %s returned %d, want %d", method, path, result.Code, status)
		}
		return result
	}
	sign := func(method jwt.SigningMethod, field string, value any) string {
		t.Helper()
		claims := jwt.MapClaims{"iss": "test", "exp": time.Now().Add(time.Minute).Unix(), "sub": "subject", "jti": "access", "tenant_id": "tenant", "role": "member"}
		claims[field] = value
		token := jwt.NewWithClaims(method, claims)
		token.Header["kid"] = "current"
		signed, err := token.SignedString(key)
		if err != nil {
			t.Fatal(err)
		}
		return signed
	}
	for _, tc := range [][2]string{{"POST", "sessions"}, {"POST", "sessions/tokens"}, {"POST", "identities"}, {"GET", ".well-known/jwks.json"}, {"POST", "password-reset-tokens"}, {"PUT", "password-reset-tokens/id"}} {
		w := request(tc[0], "/api/v1/auth/"+tc[1], "", 200)
		if w.Header().Get("Subject") != "" || w.Header().Get("Path") != "/"+tc[1] {
			t.Error("unexpected public request forwarding")
		}
	}
	for _, tc := range [][2]string{{"GET", "identities"}, {"GET", "identities/id"}, {"PATCH", "identities/id"}, {"DELETE", "sessions/id"}, {"GET", "sessions"}, {"POST", "sessions/tokens/extra"}, {"GET", ".well-known/other"}, {"PUT", "password-reset-tokens/id/extra"}} {
		request(tc[0], "/api/v1/auth/"+tc[1], "", 401)
	}
	valid := sign(jwt.SigningMethodRS256, "jti", "access")
	for path, want := range map[string]string{
		"/api/v1/auth/identities/id": "/identities/id", "/api/v1/tenants/id": "/id",
		"/api/v1/users/me": "/users/me", "/api/v1/projects": "/projects",
		"/api/v1/projects/ABC?page=2": "/projects/ABC?page=2",
	} {
		w := request("GET", path, valid, 200)
		if w.Header().Get("Subject") != "subject" || w.Header().Get("Bearer") != "Bearer "+valid || w.Header().Get("Path") != want {
			t.Errorf("incorrect forwarding for %s", path)
		}
	}
	request("GET", "/api/v1/users-extra", valid, 404)
	for _, field := range []string{"iss", "exp", "jti", "sub", "tenant_id", "role"} {
		request("GET", "/api/v1/users/me", sign(jwt.SigningMethodRS256, field, nil), 401)
	}
	for _, token := range []string{valid + "broken", sign(jwt.SigningMethodRS512, "jti", "access"),
		sign(jwt.SigningMethodRS256, "iss", "other"), sign(jwt.SigningMethodRS256, "exp", 1),
		sign(jwt.SigningMethodRS256, "is_revoked", false), sign(jwt.SigningMethodRS256, "jti", "blocked")} {
		request("GET", "/api/v1/users/me", token, 401)
	}
}
