"""Fluxo HTTP de upload/download/exclusão com o storage local assinado."""

from pathlib import Path
from uuid import uuid4

import pytest
from app.core.auth.service import revoke_all_sessions
from app.core.storage import LocalStorage, get_storage
from app.db.session import create_engine, create_session_factory
from app.main import app
from app.models import Tenant, UserRole

pytestmark = [pytest.mark.security, pytest.mark.integration]

CLIENTS = "/api/v1/clients"
LOGIN = "/api/v1/auth/login"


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


async def _create_client(auth_client, token: str) -> dict:
    response = await auth_client.post(
        CLIENTS,
        headers=_auth(token),
        json={
            "full_name": f"Anexo Local {uuid4().hex[:6]}",
            "phone": f"119{uuid4().int % 10**8:08d}",
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def _create_record(auth_client, token: str, client_id: str) -> dict:
    response = await auth_client.post(
        f"{CLIENTS}/{client_id}/records",
        headers=_auth(token),
        json={"title": "Avaliação", "notes": "Notas clínicas"},
    )
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def local_storage(tmp_path: Path):
    storage = LocalStorage(root=tmp_path, signing_secret="integration-secret")
    app.dependency_overrides[get_storage] = lambda: storage
    try:
        yield storage
    finally:
        app.dependency_overrides.pop(get_storage, None)


async def test_local_upload_download_and_delete(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])

    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201, presign.text
    data = presign.json()
    assert data["upload_url"].startswith("/api/v1/storage/upload/")

    upload = await auth_client.put(
        data["upload_url"],
        content=b"\xff\xd8\xff\xe0fake-jpeg-12",
        headers={"Content-Type": "image/jpeg"},
    )
    assert upload.status_code == 204, upload.text

    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(token),
    )
    assert url.status_code == 200
    assert url.json()["url"].startswith("/api/v1/storage/download/")

    download = await auth_client.get(url.json()["url"])
    assert download.status_code == 200
    assert download.content == b"\xff\xd8\xff\xe0fake-jpeg-12"
    assert download.headers["content-type"].startswith("application/octet-stream")
    assert download.headers["content-disposition"].startswith("attachment;")
    assert download.headers["x-content-type-options"] == "nosniff"

    deleted = await auth_client.delete(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}",
        headers=_auth(token),
    )
    assert deleted.status_code == 204, deleted.text

    gone = await auth_client.get(url.json()["url"])
    assert gone.status_code == 404


async def test_local_upload_rejects_wrong_content_type(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201

    upload = await auth_client.put(
        presign.json()["upload_url"],
        content=b"%PDF-1.7",
        headers={"Content-Type": "application/pdf"},
    )
    assert upload.status_code == 422


async def test_local_upload_rejects_html_disguised_as_image(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "ataque.html",
            "content_type": "image/png",
            "size_bytes": 32,
        },
    )
    assert presign.status_code == 201, presign.text

    upload = await auth_client.put(
        presign.json()["upload_url"],
        content=b"<html><script>alert(1)</script></html>",
        headers={"Content-Type": "image/png"},
    )
    assert upload.status_code == 422


async def test_local_upload_rejects_tampered_token(
    auth_client,
    local_storage: LocalStorage,
) -> None:
    upload = await auth_client.put(
        "/api/v1/storage/upload/eyJhIjoidSJ9.AAAA",
        content=b"x",
        headers={"Content-Type": "image/jpeg"},
    )
    assert upload.status_code == 404


async def test_collaborator_cannot_delete_attachment(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    owner_token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, owner_token)
    record = await _create_record(auth_client, owner_token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(owner_token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 4,
        },
    )
    assert presign.status_code == 201
    attachment_id = presign.json()["attachment_id"]

    collaborator_token = await _login(
        auth_client,
        tenant_users.users[UserRole.COLLABORATOR],
    )
    deleted = await auth_client.delete(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{attachment_id}",
        headers=_auth(collaborator_token),
    )
    assert deleted.status_code == 403


async def test_upload_grant_is_single_use_and_rejected_after_delete(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201, presign.text
    data = presign.json()
    upload_url = data["upload_url"]
    jpeg = b"\xff\xd8\xff\xe0fake-jpeg-12"
    uploaded = await auth_client.put(
        upload_url,
        content=jpeg,
        headers={"Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 204, uploaded.text

    replay = await auth_client.put(
        upload_url,
        content=jpeg,
        headers={"Content-Type": "image/jpeg"},
    )
    assert replay.status_code == 404

    second = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "outro.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert second.status_code == 201
    second_data = second.json()
    deleted = await auth_client.delete(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{second_data['attachment_id']}",
        headers=_auth(token),
    )
    assert deleted.status_code == 204

    after_delete = await auth_client.put(
        second_data["upload_url"],
        content=jpeg,
        headers={"Content-Type": "image/jpeg"},
    )
    assert after_delete.status_code == 404


async def test_delete_client_removes_attachment_objects_and_revokes_grants(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201
    data = presign.json()
    uploaded = await auth_client.put(
        data["upload_url"],
        content=b"\xff\xd8\xff\xe0fake-jpeg-12",
        headers={"Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 204

    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(token),
    )
    assert url.status_code == 200
    download_url = url.json()["url"]

    pending = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "pendente.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert pending.status_code == 201
    pending_upload_url = pending.json()["upload_url"]

    deleted = await auth_client.delete(
        f"{CLIENTS}/{client['id']}",
        headers=_auth(token),
    )
    assert deleted.status_code == 204, deleted.text
    assert [p for p in local_storage.root.rglob("*") if p.is_file()] == []

    gone = await auth_client.get(download_url)
    assert gone.status_code == 404
    reupload = await auth_client.put(
        pending_upload_url,
        content=b"\xff\xd8\xff\xe0fake-jpeg-12",
        headers={"Content-Type": "image/jpeg"},
    )
    assert reupload.status_code == 404
    assert [p for p in local_storage.root.rglob("*") if p.is_file()] == []


async def test_attachment_grants_rejected_after_session_revocation(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
    test_redis,
) -> None:
    owner = tenant_users.users[UserRole.OWNER]
    token = await _login(auth_client, owner)
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201
    data = presign.json()
    uploaded = await auth_client.put(
        data["upload_url"],
        content=b"\xff\xd8\xff\xe0fake-jpeg-12",
        headers={"Content-Type": "image/jpeg"},
    )
    assert uploaded.status_code == 204
    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(token),
    )
    assert url.status_code == 200
    download_url = url.json()["url"]

    pending = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "pendente.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert pending.status_code == 201
    pending_upload_url = pending.json()["upload_url"]
    files_before = sorted(
        p for p in local_storage.root.rglob("*") if p.is_file()
    )

    await revoke_all_sessions(
        test_redis,
        tenant_id=tenant_users.tenant_id,
        user_id=owner.user_id,
    )

    assert (await auth_client.get(download_url)).status_code == 404
    assert (
        await auth_client.put(
            pending_upload_url,
            content=b"\xff\xd8\xff\xe0fake-jpeg-12",
            headers={"Content-Type": "image/jpeg"},
        )
    ).status_code == 404
    assert sorted(
        p for p in local_storage.root.rglob("*") if p.is_file()
    ) == files_before


async def test_attachment_grants_rejected_when_tenant_inactive(
    auth_client,
    tenant_users,
    local_storage: LocalStorage,
    database_urls,
) -> None:
    token = await _login(auth_client, tenant_users.users[UserRole.OWNER])
    client = await _create_client(auth_client, token)
    record = await _create_record(auth_client, token, client["id"])
    presign = await auth_client.post(
        f"{CLIENTS}/{client['id']}/records/{record['id']}/attachments/presign",
        headers=_auth(token),
        json={
            "filename": "foto.jpg",
            "content_type": "image/jpeg",
            "size_bytes": 12,
        },
    )
    assert presign.status_code == 201
    data = presign.json()
    assert (
        await auth_client.put(
            data["upload_url"],
            content=b"\xff\xd8\xff\xe0fake-jpeg-12",
            headers={"Content-Type": "image/jpeg"},
        )
    ).status_code == 204
    url = await auth_client.get(
        f"{CLIENTS}/{client['id']}/records/{record['id']}"
        f"/attachments/{data['attachment_id']}/url",
        headers=_auth(token),
    )
    assert url.status_code == 200
    download_url = url.json()["url"]

    engine = create_engine(database_urls["owner"])
    factory = create_session_factory(engine)
    try:
        async with factory() as session:
            tenant = await session.get(Tenant, tenant_users.tenant_id)
            assert tenant is not None
            tenant.is_active = False
            await session.commit()
    finally:
        await engine.dispose()

    blocked = await auth_client.get(download_url)
    assert blocked.status_code == 403
