"""Check tenant filtering with disposable identities, profiles and projects."""

from functools import partial
import time
import uuid

from session_contract import api_request, claims, gateway_request, register


def check_tenants(gateway, auth, user, project):
    request = partial(gateway_request, gateway)

    def signup(tenant):
        account, identity = register(request, tenant)
        _, pair = request("POST", "auth/sessions", [201], account)
        token = pair["accessToken"]
        if (identity["tenantId"] != tenant or claims(token)["tenant_id"] != tenant
                or claims(token)["sub"] != identity["id"]):
            raise RuntimeError("Registration, login and identity claims disagree")
        for _ in range(60):
            status, profile = request("GET", "users/me", [200, 404], token=token)
            if status == 200 and profile["id"] == identity["id"]:
                return identity["id"], token
            time.sleep(0.5)
        raise RuntimeError("Tenant fixture did not receive a profile")

    tenant = str(uuid.uuid4())
    owner, owner_token = signup(tenant)
    peer, peer_token = signup(tenant)
    foreign, foreign_token = signup(str(uuid.uuid4()))
    owner_headers = {"X-User-Id": owner, "X-Tenant-Id": tenant, "X-Role": "admin", "X-User-Role": "admin"}
    for route, identity_url, profile_url, project_url in [
        ("gateway", gateway + "/api/v1/auth", gateway + "/api/v1", gateway + "/api/v1"),
        ("direct", auth, user, project),
    ]:
        identities = partial(api_request, identity_url)
        profiles = partial(api_request, profile_url)
        projects = partial(api_request, project_url)
        outsider = dict(token=foreign_token, headers=owner_headers)
        _, page = identities("GET", "identities", [200], token=peer_token)
        if page["totalElements"] != 2 or {i["id"] for i in page["content"]} != {owner, peer}:
            raise RuntimeError("Unexpected tenant identity list")
        identity_path = "identities/" + owner
        _, saved = identities("GET", identity_path, [200], token=peer_token)
        _, forbidden = identities("GET", identity_path, [403], **outsider)
        if forbidden.get("status") != 403:
            raise RuntimeError("Expected Auth problem details")
        change = {"email": f"{uuid.uuid4()}@example.invalid"}
        identities("PATCH", identity_path, [403], change, **outsider)
        identities("PATCH", identity_path, [403], change, peer_token, owner_headers)
        _, current = identities("GET", identity_path, [200], token=owner_token)
        if current != saved:
            raise RuntimeError("Rejected identity edit changed the stored account")
        identities("PATCH", identity_path, [200], change, owner_token)
        _, updated = identities("GET", identity_path, [200], token=owner_token)
        if updated != {**saved, **change}:
            raise RuntimeError("Owner email edit was not persisted correctly")

        _, page = profiles("GET", "users", [200], **outsider)
        if page["totalCount"] != 1 or [item["id"] for item in page["items"]] != [foreign]:
            raise RuntimeError("Unexpected profiles under conflicting identity headers")
        _, before = profiles("GET", "users/" + owner, [200], token=peer_token)
        _, problem = profiles("GET", "users/" + owner, [404], **outsider)
        if problem.get("status") != 404:
            raise RuntimeError("Expected User problem details")
        edit = dict(displayName="Other " + route, title="Test", locale="en", timezone="UTC")
        profiles("PUT", "users/me", [200], edit, **outsider)
        _, after = profiles("GET", "users/me", [200], token=owner_token)
        _, changed = profiles("GET", "users/me", [200], token=foreign_token)
        if after != before or changed["id"] != foreign or changed["displayName"] != edit["displayName"]:
            raise RuntimeError("Profile write did not follow the authenticated subject")

        key = "T" + uuid.uuid4().hex[:8].upper()
        path = "projects/" + key
        _, created = projects("POST", "projects", [201], {"key": key, "name": "Test"}, owner_token)
        if created["ownerId"] != owner:
            raise RuntimeError("Unexpected project owner")
        projects("POST", path + "/members", [201], {"userId": peer, "role": "MEMBER"}, owner_token)
        projects("GET", path, [200], token=peer_token)
        projects("PATCH", path + "/archive", [403], token=peer_token, headers=owner_headers)
        projects("DELETE", path + "/members/" + peer, [403], token=peer_token, headers=owner_headers)
        projects("GET", path, [200], token=peer_token)
        _, error = projects("GET", path, [404], **outsider)
        if not error.get("error"):
            raise RuntimeError("Expected Project error response")
        projects("PATCH", path + "/archive", [404], **outsider)
        projects("POST", path + "/members", [404], {"userId": foreign, "role": "ADMIN"}, **outsider)
        _, listing = projects("GET", "projects", [200], **outsider)
        _, active = projects("GET", path, [200], token=owner_token)
        if listing or active["status"] != "ACTIVE":
            raise RuntimeError("Rejected operations changed project membership or status")
        projects("DELETE", path + "/members/" + peer, [204], token=owner_token)
        projects("GET", path, [404], token=peer_token)
        projects("PATCH", path + "/archive", [204], token=owner_token)
        _, archived = projects("GET", path, [200], token=owner_token)
        if archived["status"] != "ARCHIVED":
            raise RuntimeError("Owner archive was not persisted")
        print(f"PASS {route} identity and profile filtering, project roles and membership removal", flush=True)
