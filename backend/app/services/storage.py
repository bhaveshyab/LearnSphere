"""Small storage adapter: local disk by default, Supabase Storage when configured."""
from pathlib import Path

import httpx

from ..config import settings


def _supabase_headers(content_type: str | None = None) -> dict:
    key = settings.supabase_service_role_key
    headers = {"apikey": key, "Authorization": f"Bearer {key}"}
    if content_type:
        headers["Content-Type"] = content_type
    return headers


def is_supabase_backend() -> bool:
    return settings.storage_backend.lower() == "supabase" and bool(
        settings.supabase_url and settings.supabase_service_role_key)


def save_bytes(path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
    path = Path(path).name
    if is_supabase_backend():
        url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}/{path}"
        headers = _supabase_headers(content_type)
        headers["x-upsert"] = "true"
        r = httpx.post(url, content=data, headers=headers, timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase Storage upload failed (HTTP {r.status_code}): {r.text[:200]}")
        return f"supabase://{path}"
    target = settings.upload_path / path
    target.write_bytes(data)
    return path


def load_bytes(stored_path: str) -> bytes:
    if stored_path.startswith("supabase://"):
        name = stored_path.split("supabase://", 1)[1]
        url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}/{name}"
        r = httpx.get(url, headers=_supabase_headers(), timeout=60)
        if r.status_code >= 400:
            raise RuntimeError(f"Supabase Storage download failed (HTTP {r.status_code})")
        return r.content
    return (settings.upload_path / Path(stored_path).name).read_bytes()


def delete_stored(stored_path: str | None) -> None:
    if not stored_path:
        return
    if stored_path.startswith("supabase://"):
        name = stored_path.split("supabase://", 1)[1]
        url = f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{settings.supabase_storage_bucket}/{name}"
        try:
            httpx.delete(url, headers=_supabase_headers(), timeout=20)
        except Exception:
            pass
    else:
        try:
            (settings.upload_path / Path(stored_path).name).unlink(missing_ok=True)
        except Exception:
            pass
