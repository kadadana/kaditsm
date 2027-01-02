"""Verify provisioning with disposable databases and a fresh one-partition topic."""

from functools import partial
import json
import time
import uuid

from session_contract import gateway_request, register


def check_profiles(gateway, recover, consume, produce):
    request = partial(gateway_request, gateway)
    account, first = register(request)
    request("POST", "auth/identities", [400], {**account, "tenantId": str(uuid.UUID(int=0))})
    request("POST", "auth/identities", [409], {**account, "tenantId": first["tenantId"]})
    other, second = register(request)
    _, login = request("POST", "auth/sessions", [201], account)
    _, other_login = request("POST", "auth/sessions", [201], other)
    token, other_token = login["accessToken"], other_login["accessToken"]
    request("GET", "users/me", [404], token=token)
    pending = recover()
    print("PASS registrations and durable pending events during Kafka outage", flush=True)

    def wait_for(path, bearer):
        for _ in range(120):
            status, profile = request("GET", path, [200, 404], token=bearer)
            if status == 200:
                return profile
            time.sleep(0.5)
        raise RuntimeError("Profile did not arrive")

    for identity, bearer in [(first, token), (second, other_token)]:
        profile = wait_for("users/me", bearer)
        if profile["id"] != identity["id"] or profile["displayName"] != identity["email"].split("@")[0]:
            raise RuntimeError("Profile does not match signup")
        _, page = request("GET", "users", [200], token=bearer)
        if page["totalCount"] != 1 or page["items"] != [profile]:
            raise RuntimeError("Tenant search leaked another profile")
    request("GET", "users/" + first["id"], [404], token=other_token)
    print("PASS profile retrieval, search and tenant isolation", flush=True)

    events = [json.loads(line) for line in consume().splitlines()]
    if len(events) != 2 or {e["eventId"] for e in events} != pending:
        raise RuntimeError("Expected both original event IDs")
    for event in events:
        identity = next(i for i in (first, second) if i["id"] == event["identityId"])
        if (set(event) != {"eventId", "identityId", "tenantId", "email", "displayName", "occurredAt"}
                or event["tenantId"] != identity["tenantId"] or event["email"] != identity["email"]
                or event["displayName"] is not None):
            raise RuntimeError("Unexpected identity event contract")

    edited = {"displayName": "Edited name", "title": "Tester", "locale": "en", "timezone": "UTC"}
    request("PUT", "users/me", [200], edited, token)
    # Compare persisted timestamps at PostgreSQL precision on both reads.
    _, before = request("GET", "users/me", [200], token=token)
    original = next(e for e in events if e["identityId"] == first["id"])
    conflict = dict(original, tenantId=second["tenantId"], eventId=str(uuid.uuid4()))
    # A final record on the same partition proves the consumer passed the bad records.
    marker = dict(original, identityId=str(uuid.uuid4()), eventId=str(uuid.uuid4()), displayName="Marker")
    produce("\n".join(["{", "null", "{}", json.dumps(original), json.dumps(conflict), json.dumps(marker)]) + "\n")
    wait_for("users/" + marker["identityId"], token)
    request("GET", "users/" + first["id"], [404], token=other_token)
    _, after = request("GET", "users/me", [200], token=token)
    if before != after or after["displayName"] != edited["displayName"]:
        raise RuntimeError("Replay changed an existing profile")
    print("PASS event fields, malformed messages, duplicate and conflicting tenant replay", flush=True)
