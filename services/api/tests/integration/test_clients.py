"""Testes de clientes, score, LGPD, prontuário, anexos e auditoria."""

from datetime import datetime
from uuid import UUID, uuid4

import pytest
from app.core.crypto import decrypt_text
from app.db.rls import set_tenant_context
from app.db.session import create_engine, create_session_factory
from app.models import AuditLog, Client, MedicalRecord, UserRole
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError

pytestmark = [pytest.mark.security, pytest.mark.integration]

CLIENTS = "/api/v1/clients"
LOGIN = "/api/v1/auth/login"
TENANTS = "/api/v1/tenants"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _login(auth_client, user) -> str:
    response = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": user.tenant_slug,
            "email": user.email,
            "password": user.password,
        },
    )
    assert response.status_code == 200
    return response.json()["access_token"]


def _client_payload(suffix: str) -> dict[str, object]:
    return {
        "full_name": f"Cliente {suffix}",
        "phone": "(11) 91234-5678",
        "email": f"cliente-{suffix}@example.com",
        "birth_date": "1990-01-01",
    }


async def _create_client(
    auth_client,
    token: str,
    suffix: str,
    *,
    whatsapp_opt_in: bool | None = None,
) -> dict[str, object]:
    payload = _client_payload(suffix)
    if whatsapp_opt_in is not None:
        payload["whatsapp_opt_in"] = whatsapp_opt_in
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json=payload,
    )
    assert response.status_code == 201
    return response.json()


async def _create_record(
    auth_client,
    token: str,
    client_id: object,
    *,
    notes: str = "Pele sensível",
) -> dict[str, object]:
    response = await auth_client.post(
        f"{CLIENTS}/{client_id}/records",
        headers=_auth(token),
        json={"title": "Avaliação", "notes": notes},
    )
    assert response.status_code == 201
    return response.json()


async def _audit_actions(database_urls, tenant_id) -> list[str]:
    rows = await _audit_records(database_urls, tenant_id)
    return [row.action for row in rows]


async def _audit_records(
    database_urls,
    tenant_id,
    *,
    action: str | None = None,
):
    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    query = select(
        AuditLog.action,
        AuditLog.details,
        AuditLog.actor_user_id,
        AuditLog.actor_role,
        AuditLog.resource_id,
    ).where(AuditLog.tenant_id == tenant_id)
    if action is not None:
        query = query.where(AuditLog.action == action)
    try:
        async with factory() as session:
            rows = (await session.execute(query)).all()
    finally:
        await engine.dispose()
    return list(rows)


async def test_owner_creates_client(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    assert client["phone"] == "(11) 91234-5678"
    assert client["score"] == 100
    assert client["is_blocked"] is False


async def test_collaborator_sees_masked_phone(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    response = await auth_client.get(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(collab_token),
    )

    assert response.status_code == 200
    assert response.json()["phone"] == "(11) 9****-5678"


async def test_collaborator_cannot_create_client(
    auth_client,
    tenant_users,
) -> None:
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    response = await auth_client.post(
        CLIENTS,
        headers=_auth(collab_token),
        json=_client_payload(uuid4().hex[:8]),
    )

    assert response.status_code == 403


async def test_score_event_updates_score(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    event = await auth_client.post(
        f"{CLIENTS}/{client['id']}/score-events",
        headers=_auth(owner_token),
        json={"rating": "NEGATIVE", "notes": "Atrasou 40 minutos"},
    )

    assert event.status_code == 201
    assert event.json()["rating"] == "NEGATIVE"
    assert event.json()["score_after"] == 90

    refreshed = await auth_client.get(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
    )
    assert refreshed.json()["score"] == 90


async def test_collaborator_cannot_add_score_event(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"score": 40},
    )
    collab_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )

    response = await auth_client.post(
        f"{CLIENTS}/{client['id']}/score-events",
        headers=_auth(collab_token),
        json={"rating": "POSITIVE", "notes": "Cliente pontual"},
    )

    assert response.status_code == 403
    refreshed = await auth_client.get(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
    )
    assert refreshed.json()["score"] == 40


async def test_consent_rejects_oversized_and_invalid_purposes(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    oversized = await auth_client.post(
        f"{CLIENTS}/{client['id']}/consents",
        headers=_auth(owner_token),
        json={"terms_version": "v1", "purposes": ["a" * 65]},
    )
    too_many = await auth_client.post(
        f"{CLIENTS}/{client['id']}/consents",
        headers=_auth(owner_token),
        json={
            "terms_version": "v1",
            "purposes": [f"purpose_{index}" for index in range(11)],
        },
    )
    empty = await auth_client.post(
        f"{CLIENTS}/{client['id']}/consents",
        headers=_auth(owner_token),
        json={"terms_version": "v1", "purposes": [""]},
    )

    assert oversized.status_code == 422
    assert too_many.status_code == 422
    assert empty.status_code == 422


async def test_consent_is_recorded(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    response = await auth_client.post(
        f"{CLIENTS}/{client['id']}/consents",
        headers=_auth(owner_token),
        json={
            "terms_version": "v1",
            "purposes": ["clinical_photos", "whatsapp_notices"],
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["terms_version"] == "v1"
    assert data["purposes"] == ["clinical_photos", "whatsapp_notices"]
    assert data["accepted_at"]


async def test_medical_record_encrypts_notes(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    record = await _create_record(auth_client, owner_token, client["id"])

    assert record["notes"] == "Pele sensível"

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    async with factory() as session:
        stored = await session.get(MedicalRecord, UUID(str(record["id"])))
        assert stored is not None
        assert stored.notes_encrypted != "Pele sensível"
        assert decrypt_text(stored.notes_encrypted) == "Pele sensível"
    await engine.dispose()


async def test_medical_record_list_audits(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    await _create_record(auth_client, owner_token, client["id"])

    listing = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records",
        headers=_auth(owner_token),
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1

    actions = await _audit_actions(database_urls, tenant_users.tenant_id)
    assert "medical_record.create" in actions
    assert "medical_record.list" in actions


async def test_attachment_presign_and_url(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    record = await _create_record(auth_client, owner_token, client["id"])

    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(owner_token),
        json={
            "filename": "antes-depois.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 1024,
        },
    )

    assert presign.status_code == 201
    data = presign.json()
    assert data["expires_in"] == 60
    assert data["upload_url"].startswith("/api/v1/storage/upload/")

    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(owner_token),
    )

    assert url.status_code == 200
    assert url.json()["expires_in"] == 60
    assert url.json()["url"].startswith("/api/v1/storage/download/")

    actions = await _audit_actions(database_urls, tenant_users.tenant_id)
    assert "attachment.presign_upload" in actions
    assert "attachment.view_url" in actions


async def test_attachment_upload_and_download_through_api_with_s3(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    record = await _create_record(auth_client, owner_token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(owner_token),
        json={
            "filename": "s3.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 16,
        },
    )
    assert presign.status_code == 201, presign.text
    data = presign.json()
    payload = b"\xff\xd8\xff\xe0fake-s3-jpeg"
    uploaded = await auth_client.put(
        data["upload_url"],
        content=payload,
        headers={"Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 204, uploaded.text

    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(owner_token),
    )
    assert url.status_code == 200, url.text
    downloaded = await auth_client.get(url.json()["url"])
    assert downloaded.status_code == 200
    assert downloaded.content == payload
    assert downloaded.headers["content-type"].startswith(
        "application/octet-stream"
    )
    assert downloaded.headers["content-disposition"].startswith("attachment;")


async def test_invalid_attachment_mime_is_rejected(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    record = await _create_record(auth_client, owner_token, client["id"])

    response = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(owner_token),
        json={
            "filename": "script.sh",
            "content_type": "text/plain",
            "size_bytes": 100,
        },
    )

    assert response.status_code == 422


async def test_oversized_attachment_is_rejected(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])
    record = await _create_record(auth_client, owner_token, client["id"])

    response = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(owner_token),
        json={
            "filename": "grande.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 11 * 1024 * 1024,
        },
    )

    assert response.status_code == 422


async def test_cross_tenant_client_returns_404(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    suffix = uuid4().hex[:8]
    signup = await auth_client.post(
        TENANTS,
        json={
            "name": "Clínica B",
            "slug": f"clinica-b-{suffix}",
            "tax_regime": "COMPLETE",
            "owner_full_name": "Owner B",
            "owner_email": f"owner-b-{suffix}@example.com",
            "owner_password": "senha-forte-123",
        },
    )
    assert signup.status_code == 201

    login_b = await auth_client.post(
        LOGIN,
        json={
            "tenant_slug": f"clinica-b-{suffix}",
            "email": f"owner-b-{suffix}@example.com",
            "password": "senha-forte-123",
        },
    )
    assert login_b.status_code == 200
    token_b = login_b.json()["access_token"]

    get_response = await auth_client.get(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token_b),
    )
    patch_response = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token_b),
        json={"full_name": "Invasor"},
    )

    assert get_response.status_code == 404
    assert patch_response.status_code == 404


async def test_client_automation_preferences_cross_tenant_and_audit(
    auth_client,
    tenant_users,
    auth_user,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(
        auth_client,
        owner_token,
        uuid4().hex[:8],
        whatsapp_opt_in=True,
    )
    assert client["whatsapp_opt_in"] is True
    assert client["automation_paused"] is False

    other_token = await _login(auth_client, auth_user)
    cross = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(other_token),
        json={"whatsapp_opt_in": False},
    )
    assert cross.status_code == 404

    updated = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"whatsapp_opt_in": False, "automation_paused": True},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["whatsapp_opt_in"] is False
    assert updated.json()["automation_paused"] is True

    actions = await _audit_actions(database_urls, tenant_users.tenant_id)
    assert "client.update" in actions
    assert "client.contact_preferences" in actions

    null_preferences = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"whatsapp_opt_in": None, "automation_paused": None},
    )
    assert null_preferences.status_code == 200, null_preferences.text
    assert null_preferences.json()["whatsapp_opt_in"] is False
    assert null_preferences.json()["automation_paused"] is True


async def test_new_client_defaults_whatsapp_opt_in_false(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    assert client["whatsapp_opt_in"] is False
    assert client["whatsapp_opt_in_at"] is None
    assert client["whatsapp_opt_out_at"] is None
    assert client["whatsapp_consent_source"] is None
    assert client["whatsapp_consent_terms_version"] is None
    consent_audits = await _audit_records(
        database_urls,
        tenant_users.tenant_id,
        action="client.whatsapp_consent",
    )
    assert consent_audits == []


async def test_client_created_with_opt_in_records_consent_and_audit(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])

    client = await _create_client(
        auth_client,
        owner_token,
        uuid4().hex[:8],
        whatsapp_opt_in=True,
    )

    assert client["whatsapp_opt_in"] is True
    assert client["whatsapp_opt_in_at"] is not None
    assert client["whatsapp_opt_out_at"] is None
    assert client["whatsapp_consent_source"] == "PANEL"
    assert client["whatsapp_consent_terms_version"] == "v1"
    audits = await _audit_records(
        database_urls,
        tenant_users.tenant_id,
        action="client.whatsapp_consent",
    )
    assert len(audits) == 1
    audit = audits[0]
    assert audit.resource_id == client["id"]
    assert dict(audit.details or {}) == {
        "whatsapp_opt_in": True,
        "source": "PANEL",
        "terms_version": "v1",
    }


async def test_client_opt_in_update_records_sources_timestamps_and_audit(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(
        auth_client,
        owner_token,
        uuid4().hex[:8],
        whatsapp_opt_in=True,
    )
    first_opt_in_at = client["whatsapp_opt_in_at"]
    assert first_opt_in_at is not None

    disabled = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"whatsapp_opt_in": False},
    )
    assert disabled.status_code == 200, disabled.text
    disabled_body = disabled.json()
    assert disabled_body["whatsapp_opt_in"] is False
    assert datetime.fromisoformat(
        str(disabled_body["whatsapp_opt_in_at"])
    ) == datetime.fromisoformat(str(first_opt_in_at))
    assert disabled_body["whatsapp_opt_out_at"] is not None
    assert disabled_body["whatsapp_consent_source"] == "PANEL"
    assert disabled_body["whatsapp_consent_terms_version"] == "v1"

    contact_audits = await _audit_records(
        database_urls,
        tenant_users.tenant_id,
        action="client.contact_preferences",
    )
    assert len(contact_audits) == 1
    details = dict(contact_audits[0].details or {})
    assert details["source"] == "PANEL"
    assert details["terms_version"] == "v1"
    assert datetime.fromisoformat(
        str(details["whatsapp_opt_in_at"])
    ) == datetime.fromisoformat(str(first_opt_in_at))
    assert details["whatsapp_opt_out_at"] is not None

    enabled = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"whatsapp_opt_in": True},
    )
    assert enabled.status_code == 200, enabled.text
    enabled_body = enabled.json()
    assert enabled_body["whatsapp_opt_in"] is True
    assert enabled_body["whatsapp_opt_in_at"] is not None
    assert enabled_body["whatsapp_opt_out_at"] is None
    assert enabled_body["whatsapp_consent_source"] == "PANEL"
    assert enabled_body["whatsapp_consent_terms_version"] == "v1"

    consent_audits = await _audit_records(
        database_urls,
        tenant_users.tenant_id,
        action="client.whatsapp_consent",
    )
    assert len(consent_audits) == 3
    assert any(
        dict(row.details or {}).get("whatsapp_opt_in") is False
        for row in consent_audits
    )
    assert any(
        dict(row.details or {}).get("whatsapp_opt_out_at") is not None
        for row in consent_audits
    )


async def test_admin_can_block_client(auth_client, tenant_users) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token, uuid4().hex[:8])

    response = await auth_client.patch(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(owner_token),
        json={"is_blocked": True},
    )

    assert response.status_code == 200
    assert response.json()["is_blocked"] is True


async def test_audit_log_is_immutable(app_session, tenant_users) -> None:
    await set_tenant_context(app_session, tenant_users.tenant_id)

    with pytest.raises(DBAPIError):
        await app_session.execute(text("UPDATE audit_logs SET action = 'x'"))
    await app_session.rollback()

    await set_tenant_context(app_session, tenant_users.tenant_id)
    with pytest.raises(DBAPIError):
        await app_session.execute(text("DELETE FROM audit_logs"))
    await app_session.rollback()


async def test_client_profile_address_and_encrypted_notes(
    auth_client,
    tenant_users,
    database_urls,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    suffix = uuid4().hex[:8]
    notes = "Prefere atendimento pela manhã. Alergia a henna."
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(owner_token),
        json={
            "full_name": f"Cliente Perfil {suffix}",
            "phone": "(11) 98888-7777",
            "email": f"perfil-{suffix}@example.com",
            "birth_date": "1992-05-10",
            "address_zip": "01310-100",
            "address_street": "Avenida Paulista",
            "address_number": "1000",
            "address_complement": "Sala 12",
            "address_neighborhood": "Bela Vista",
            "address_city": "São Paulo",
            "address_state": "SP",
            "notes": notes,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["birth_date"] == "1992-05-10"
    assert body["address_city"] == "São Paulo"
    assert body["address_state"] == "SP"
    assert body["notes"] == notes

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            client = await session.get(Client, body["id"])
            assert client is not None
            assert client.notes_encrypted is not None
            assert client.notes_encrypted != notes
            assert decrypt_text(client.notes_encrypted) == notes
    finally:
        await engine.dispose()

    updated = await auth_client.patch(
        f"{CLIENTS}/{body['id']}",
        headers=_auth(owner_token),
        json={
            "address_city": "Campinas",
            "notes": "Atualizado",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["address_city"] == "Campinas"
    assert updated.json()["notes"] == "Atualizado"


async def test_client_profile_rejects_invalid_zip_and_state(
    auth_client,
    tenant_users,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(owner_token),
        json={
            "full_name": "Cliente Inválido",
            "phone": "(11) 98888-7777",
            "address_zip": "123",
            "address_state": "sp",
        },
    )
    assert response.status_code == 422
