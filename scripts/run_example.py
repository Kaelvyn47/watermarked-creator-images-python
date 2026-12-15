"""Run the real publish path with values supplied by the environment."""

import os
import sys
from pathlib import Path

# Make the documented direct script invocation resolve the repository package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.watermark_service import PublishRequest, build_service


def main() -> None:
    service = build_service()
    tenant_id = os.environ.get("DEMO_TENANT", "acme-studio")
    filename = os.environ.get("DEMO_FILENAME", "launch.jpg")
    image = os.environ.get("DEMO_IMAGE", "data:image/jpeg;base64,REPLACE_WITH_IMAGE_DATA")
    service.onboard_tenant(tenant_id)
    service.set_active(tenant_id)
    published = service.publish(PublishRequest(tenant_id, filename, image, "ACME Studio"))
    print({"tenant_id": published.tenant_id, "key": published.key, "download_url": published.download_url})


if __name__ == "__main__":
    main()
