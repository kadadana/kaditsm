package middleware

import (
	"net/http"
	"strings"

	"gateway/internal/jwks"
)

func isPublic(path, method string) bool {
	switch method {
	case http.MethodPost:
		switch path {
		case "/api/v1/auth/sessions", "/api/v1/auth/sessions/tokens", "/api/v1/auth/identities", "/api/v1/auth/password-reset-tokens":
			return true
		}
	case http.MethodGet, http.MethodHead:
		return path == "/api/v1/auth/.well-known/jwks.json"
	case http.MethodPut:
		id, ok := strings.CutPrefix(path, "/api/v1/auth/password-reset-tokens/")
		return ok && id != "" && !strings.Contains(id, "/")
	}
	return false
}

func Auth(km *jwks.KeyManager) func(http.Handler) http.Handler {
	return func(next http.Handler) http.Handler {
		return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			if isPublic(r.URL.Path, r.Method) {
				next.ServeHTTP(w, r)
				return
			}

			authHeader := r.Header.Get("Authorization")
			if len(r.Header.Values("Authorization")) != 1 || !strings.HasPrefix(authHeader, "Bearer ") {
				http.Error(w, `{"error":"missing or invalid authorization header"}`, http.StatusUnauthorized)
				return
			}

			tokenStr := strings.TrimPrefix(authHeader, "Bearer ")

			claims, err := km.ValidateToken(tokenStr)
			if err != nil {
				http.Error(w, `{"error":"unauthorized: invalid token"}`, http.StatusUnauthorized)
				return
			}

			ctx := SetIdentityID(r.Context(), claims.Subject)
			ctx = SetTokenJTI(ctx, claims.ID)

			next.ServeHTTP(w, r.WithContext(ctx))
		})
	}
}
