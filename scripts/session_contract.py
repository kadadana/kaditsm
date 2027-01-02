"""Exercise Auth through a disposable Gateway with synthetic development identities."""

import base64
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
import secrets
import time
from urllib.error import HTTPError
from urllib.request import build_opener, ProxyHandler, Request
import uuid


def claims(token):
    # Inspect the response shape. Protected HTTP requests exercise signature verification.
    return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))


def gateway_request(gateway, method, path, expected, data=None, token=None, headers=None):
    return api_request(gateway + "/api/v1", method, path, expected, data, token, headers)


def api_request(base, method, path, expected, data=None, token=None, headers=None):
    headers = {"Content-Type": "application/json", **(headers or {})}
    if token:
        headers["Authorization"] = "Bearer " + token
    payload = json.dumps(data).encode() if data is not None else None
    req = Request(base + "/" + path, payload, headers, method=method)
    try:
        response = build_opener(ProxyHandler({})).open(req, timeout=20)
    except HTTPError as error:
        response = error
    with response:
        if response.status not in expected:
            raise RuntimeError(f"{method} {path.split('/')[0]} returned {response.status}, expected {expected}")
        return response.status, json.loads(response.read() or b"{}")


def register(request, tenant_id=None):
    account = {"email": f"{uuid.uuid4()}@example.invalid", "password": secrets.token_urlsafe(24)}
    _, identity = request("POST", "auth/identities", [201], {**account, "tenantId": tenant_id or str(uuid.uuid4())})
    return account, identity


def check_sessions(gateway, issuer, check_delivery, tenant=False, permission=None):
    request = partial(gateway_request, gateway)
    request("GET", "auth/.well-known/jwks.json", [200])
    account, identity = register(request)
    _, other = register(request)
    _, pair = request("POST", "auth/sessions", [201], account)
    access = pair["accessToken"]
    refresh = pair["refreshToken"]
    own = "auth/identities/" + identity["id"]
    request("GET", own, [401])
    request("GET", own, [401], token=refresh)
    request("GET", own, [200], token=access)
    if permission:
        api_request(permission, "GET", "v1/actions", [200], token=access)
        api_request(permission, "GET", "v1/actions", [401], token=refresh)
    request("GET", "auth/identities/" + other["id"], [403], token=access)
    request("DELETE", "auth/identities/" + other["id"], [403], token=access)
    if tenant:
        request("GET", "tenants/" + other["tenantId"], [403], token=access)
    print("PASS login, protected requests and tenant boundaries", flush=True)

    def rotate(token):
        return request("POST", "auth/sessions/tokens", [201, 401], {"refreshToken": token})

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(rotate, [refresh, refresh]))
    if sorted(code for code, _ in results) != [201, 401]:
        raise RuntimeError("Refresh must have exactly one winner")
    renewed = next(body for code, body in results if code == 201)
    current = claims(renewed["accessToken"])
    previous = claims(access)
    replacement = claims(renewed["refreshToken"])
    for payload in [previous, current]:
        if payload.get("aud") not in ("kaditsm-api", ["kaditsm-api"]):
            raise RuntimeError("Unexpected access token audience")
        if (payload["iss"] != issuer or payload["sub"] != identity["id"]
                or payload["tenant_id"] != identity["tenantId"] or payload["role"] != "member"
                or payload["exp"] <= time.time() or not payload["jti"]):
            raise RuntimeError("Invalid access token claims")
    if "aud" in replacement or "aud" in claims(refresh):
        raise RuntimeError("Refresh tokens must not target the resource API")
    if (current["jti"] == previous["jti"] or replacement["jti"] == claims(refresh)["jti"]
            or replacement["exp"] != claims(refresh)["exp"]):
        raise RuntimeError("Unexpected token rotation or session lifetime")
    request("POST", "auth/sessions/tokens", [401], {"refreshToken": access})
    request("GET", own, [200], token=renewed["accessToken"])
    if permission:
        api_request(permission, "GET", "v1/actions", [200], token=renewed["accessToken"])
    print("PASS single-use refresh, claims and original session expiry", flush=True)

    logout = "auth/sessions/" + replacement["jti"]
    request("DELETE", logout, [401])
    request("DELETE", logout, [204], token=renewed["accessToken"])
    check_delivery(current, replacement)
    if permission:
        api_request(permission, "GET", "v1/actions", [401], token=renewed["accessToken"])
    request("POST", "auth/sessions/tokens", [401], {"refreshToken": renewed["refreshToken"]})
    _, error = request("GET", own, [401], token=renewed["accessToken"])
    if error.get("error") != "unauthorized: token revoked":
        raise RuntimeError("Gateway did not enforce the access token revocation")
    print("PASS logout, access revocation and refresh rejection", flush=True)
