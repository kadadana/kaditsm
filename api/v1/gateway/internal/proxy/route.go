package proxy

import (
	"fmt"
	"net/http"
	"net/http/httputil"
	"net/url"
	"sort"
	"strings"
	"sync"

	"gateway/internal/middleware"
)

type Route struct {
	Prefix    string
	TargetURL *url.URL
	StripPath bool
	Proxy     *httputil.ReverseProxy
}

func NewRoute(prefix string, target string, stripPath bool) (*Route, error) {
	parsedURL, err := url.Parse(target)
	if err != nil {
		return nil, fmt.Errorf("invalid target url: %w", err)
	}

	proxy := &httputil.ReverseProxy{Rewrite: func(req *httputil.ProxyRequest) {
		// Rewrite runs after hop-by-hop headers have been removed.
		req.SetURL(parsedURL)
		req.SetXForwarded()
		if stripPath {
			suffix := strings.TrimPrefix(req.In.URL.Path, prefix)
			req.Out.URL.Path = strings.TrimSuffix(parsedURL.Path, "/") + suffix
			if req.Out.URL.Path == "" {
				req.Out.URL.Path = "/"
			}
			req.Out.URL.RawPath = ""
		}
		for _, key := range []string{"X-User-Id", "X-Tenant-Id", "X-Role", "X-User-Role"} {
			req.Out.Header.Del(key)
		}
		if id, ok := middleware.GetIdentityID(req.In.Context()); ok {
			req.Out.Header.Set("X-User-Id", id)
			req.Out.Header.Set("Authorization", req.In.Header.Get("Authorization"))
		}
	}}

	proxy.ErrorHandler = func(w http.ResponseWriter, r *http.Request, err error) {
		http.Error(w, `{"error":"bad gateway: downstream service unavailable"}`, http.StatusBadGateway)
	}

	return &Route{
		Prefix:    prefix,
		TargetURL: parsedURL,
		StripPath: stripPath,
		Proxy:     proxy,
	}, nil
}

func (r *Route) Forward(w http.ResponseWriter, req *http.Request) {
	r.Proxy.ServeHTTP(w, req)
}

type Router struct {
	routes []*Route
	mu     sync.RWMutex
}

func NewRouter() *Router {
	return &Router{
		routes: make([]*Route, 0),
	}
}

func (rt *Router) AddRoute(prefix string, target string, stripPath bool) error {
	rt.mu.Lock()
	defer rt.mu.Unlock()

	route, err := NewRoute(prefix, target, stripPath)
	if err != nil {
		return fmt.Errorf("failed to add route for %s: %w", prefix, err)
	}

	rt.routes = append(rt.routes, route)

	sort.Slice(rt.routes, func(i, j int) bool {
		return len(rt.routes[i].Prefix) > len(rt.routes[j].Prefix)
	})

	return nil
}

func (rt *Router) Match(path string) (*Route, bool) {
	rt.mu.RLock()
	defer rt.mu.RUnlock()

	for _, route := range rt.routes {
		if path == route.Prefix || strings.HasPrefix(path, route.Prefix+"/") {
			return route, true
		}
	}
	return nil, false
}
