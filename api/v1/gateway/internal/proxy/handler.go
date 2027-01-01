package proxy

import "net/http"

type GatewayHandler struct {
	router *Router
}

func NewGatewayHandler(router *Router) *GatewayHandler {
	return &GatewayHandler{
		router: router,
	}
}

func (h *GatewayHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	route, found := h.router.Match(r.URL.Path)
	if !found {
		http.Error(w, `{"error":"route not found"}`, http.StatusNotFound)
		return
	}

	route.Forward(w, r)
}
