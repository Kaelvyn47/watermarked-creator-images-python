import unittest

from src.watermark_service import PublishRequest, WatermarkPublishingService


class FakeClient:
    def __init__(self):
        self.calls = []

    def ensure_bucket(self, bucket):
        self.calls.append(("bucket", bucket))

    def upload(self, image, filename):
        self.calls.append(("upload", image, filename))
        return "uploaded-image"

    def watermark(self, image, text):
        self.calls.append(("watermark", image, text))
        return "watermarked-image"

    def presign_put(self, bucket, key):
        self.calls.append(("put", bucket, key))
        return "https://storage.example/put"

    def presign_get(self, bucket, key):
        self.calls.append(("get", bucket, key))
        return "https://storage.example/get"


class PublishingDecisionTest(unittest.TestCase):
    def test_active_tenant_publishes_watermarked_file_under_one_key(self):
        client = FakeClient()
        service = WatermarkPublishingService(client)
        service.onboard_tenant("studio")
        service.set_active("studio")

        result = service.publish(PublishRequest("studio", "portrait.jpg", "source-data", "Studio"))

        self.assertEqual(result.key, "studio/portrait.jpg")
        self.assertEqual(result.download_url, "https://storage.example/get")
        self.assertEqual(client.calls[0], ("bucket", "tenant-studio"))
        self.assertEqual(client.calls[-2:], [("put", "tenant-studio", "studio/portrait.jpg"), ("get", "tenant-studio", "studio/portrait.jpg")])

    def test_new_tenant_cannot_publish(self):
        service = WatermarkPublishingService(FakeClient())
        service.onboard_tenant("studio")
        with self.assertRaisesRegex(ValueError, "active"):
            service.publish(PublishRequest("studio", "portrait.jpg", "source-data", "Studio"))


if __name__ == "__main__":
    unittest.main()
