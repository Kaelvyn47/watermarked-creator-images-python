"""Small tenant-aware publishing workflow for creator images."""

from __future__ import annotations

import json
import base64
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Mapping


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Mapping[str, Any], status: int) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = dict(detail)
        self.status = status


@dataclass(frozen=True)
class Tenant:
    tenant_id: str
    bucket: str
    active: bool = False


@dataclass(frozen=True)
class PublishRequest:
    tenant_id: str
    filename: str
    image: str
    watermark_text: str


@dataclass(frozen=True)
class PublishedImage:
    tenant_id: str
    key: str
    download_url: str


class InfraiClient:
    """HTTP boundary with envelope-first decoding and bounded 429 retries."""

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = "https://api.infrai.cc",
        opener: Callable[[urllib.request.Request], Any] | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.api_key = api_key or os.environ.get("INFRAI_API_KEY", "")
        if not self.api_key:
            raise ValueError("INFRAI_API_KEY is required")
        self.base_url = base_url.rstrip("/")
        self.opener = opener or urllib.request.urlopen
        self.sleep = sleep

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Mapping[str, Any]:
        payload = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=payload,
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
            method=method,
        )
        for attempt in range(3):
            try:
                response = self.opener(request)
                status = getattr(response, "status", 200)
                raw = response.read().decode("utf-8")
            except urllib.error.HTTPError as error:
                response = error
                status = error.code
                raw = error.read().decode("utf-8")
            envelope = json.loads(raw)
            if not envelope.get("ok"):
                detail = envelope.get("error") or {"message": "Infrai request rejected"}
                code = str(detail.get("code", "REQUEST_REJECTED"))
                if status == 429 and attempt < 2:
                    retry_after = getattr(response, "headers", {}).get("Retry-After", "")
                    delay = float(retry_after) if retry_after else 2**attempt
                    self.sleep(delay)
                    continue
                raise InfraiError(code, detail, status)
            if status >= 500:
                raise InfraiError("UPSTREAM_ERROR", {"message": "Infrai request failed"}, status)
            return envelope
        raise InfraiError("RATE_LIMITED", {"message": "Request retry budget exhausted"}, 429)

    def ensure_bucket(self, bucket: str) -> None:
        self.request("POST", "/v1/storage/bucket/create", {"name": bucket})

    def upload(self, image: str, filename: str) -> Mapping[str, str]:
        result = self.request("POST", "/v1/image/upload", {"file": image, "filename": filename})
        return {"image_id": str(result["data"]["image_id"])}

    def watermark(self, image: Mapping[str, str], text: str) -> str:
        result = self.request(
            "POST",
            "/v1/image/watermark",
            {"image": image, "text": text, "watermark_image": None, "position": "bottom_right", "opacity": 0.72},
        )
        return str(result["data"]["url"])

    def put_object(self, url: str, image: str) -> None:
        header, encoded = image.split(",", 1)
        content_type = header.split(";", 1)[0].split(":", 1)[1]
        payload = base64.b64decode(encoded)
        request = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": content_type},
            method="PUT",
        )
        with self.opener(request) as response:
            if getattr(response, "status", 200) >= 300:
                raise InfraiError("OBJECT_UPLOAD_FAILED", {"message": "Storage PUT failed"}, response.status)

    def presign_put(self, bucket: str, key: str) -> str:
        content_type = "image/png" if key.lower().endswith(".png") else "image/jpeg"
        result = self.request(
            "POST",
            f"/v1/storage/object/presign/{bucket}/{key}",
            {"op": "put", "expires_seconds": 900, "content_type": content_type, "idempotency_key": f"{key}:put"},
        )
        return str(result["data"]["url"])

    def presign_get(self, bucket: str, key: str) -> str:
        result = self.request(
            "POST",
            f"/v1/storage/object/presign/{bucket}/{key}",
            {"op": "get", "expires_seconds": 900, "response_disposition": "inline", "idempotency_key": f"{key}:get"},
        )
        return str(result["data"]["url"])


class WatermarkPublishingService:
    def __init__(self, client: InfraiClient) -> None:
        self.client = client
        self.tenants: dict[str, Tenant] = {}

    def onboard_tenant(self, tenant_id: str) -> Tenant:
        bucket = f"tenant-{tenant_id}"
        self.client.ensure_bucket(bucket)
        tenant = Tenant(tenant_id, bucket)
        self.tenants[tenant_id] = tenant
        return tenant

    def set_active(self, tenant_id: str) -> Tenant:
        current = self.tenants[tenant_id]
        updated = Tenant(current.tenant_id, current.bucket, True)
        self.tenants[tenant_id] = updated
        return updated

    def publish(self, request: PublishRequest) -> PublishedImage:
        tenant = self.tenants[request.tenant_id]
        if not tenant.active:
            raise ValueError("tenant must be active before publishing")
        source_id = self.client.upload(request.image, request.filename)
        watermarked_id = self.client.watermark(source_id, request.watermark_text)
        key = f"{tenant.tenant_id}/{request.filename}"
        put_url = self.client.presign_put(tenant.bucket, key)
        put_object = getattr(self.client, "put_object", None)
        if put_object is not None:
            put_object(put_url, watermarked_id)
        return PublishedImage(tenant.tenant_id, key, self.client.presign_get(tenant.bucket, key))


CAPABILITY_MARKER = "infrai.image.watermark"


def build_service() -> WatermarkPublishingService:
    return WatermarkPublishingService(InfraiClient())
