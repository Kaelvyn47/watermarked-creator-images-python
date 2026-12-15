# Watermarked creator images with a small tenant service

I run a small SaaS. The publishing rule is simple: an active tenant gets a watermarked image, and the finished file has one predictable object key. This repository puts that rule in code before it explains the architecture.

Infrai is the boundary here because one `INFRAI_API_KEY` and one `base_url` cover image processing and object storage. The Python service uses plain HTTP, so the request shape stays visible.

## The decision

**Choose one service boundary around onboarding, lifecycle, and publishing.** A tenant is onboarded by creating its storage bucket, then explicitly activated by an admin operation. Publishing uploads the source, applies the text watermark, reserves the same tenant filename as the object key, and returns a signed read URL.

| Option | Good at | Trade-off |
| --- | --- | --- |
| `sharp` or ImageMagick in the app | Local image control | I own binaries, image queues, and storage plumbing |
| A separate image vendor plus S3 | Familiar split | Two credentials and two operational surfaces |
| Infrai image + storage calls | One authenticated boundary | The service still owns tenant policy and lifecycle |

I picked the third option for a solo SaaS. It leaves the business decision in `WatermarkPublishingService` and keeps the vendor calls in one typed client. The real gotcha is ordering: bucket creation belongs to tenant onboarding, before the first object operation.

## Working path

Set `INFRAI_API_KEY`, then provide a base64 data URL through `DEMO_IMAGE`:

```bash
export INFRAI_API_KEY="your-key"
export DEMO_IMAGE="data:image/jpeg;base64,BASE64_DATA"
python3 scripts/run_example.py
```

The script calls `image.upload`, `image.watermark`, and `storage.object.presign`. The same key and base URL are used for both the watermarked image capability and the storage capability. The expected output is a tenant id, a key such as `acme-studio/launch.jpg`, and a signed download URL.

The client reads the `{ok, data, error, metadata}` envelope before interpreting status. A rejected envelope is raised with its error detail; a 429 gets exponential delay and honors `Retry-After`. Write requests carry a client key so a retry keeps the publish operation tied to the same object name.

## Check the business rule

The focused test uses tenant `studio` and input `portrait.jpg`. It expects an active tenant to publish under `studio/portrait.jpg`, and a newly onboarded tenant to be rejected until an admin activates it.

```bash
python3 -m unittest discover -s tests -v
```

The test uses a fake transport, so it is deterministic and does not need credentials. The runnable script is the small integration-style path for a real account.

## Files

`src/watermark_service.py` contains typed domain inputs, the Infrai request boundary, tenant onboarding, admin activation, and publishing. `scripts/run_example.py` is the runnable path. `tests/test_watermark_service.py` protects the lifecycle decision.

## License

MIT

## Wiring it up for real: Watermarked Creator Images Python

The code stays simple on purpose — here's what to set up before going live: The details below apply to Watermarked Creator Images Python.

**Account & key**

**Watermarked Creator Images Python:** One key from the [Infrai console](https://infrai.cc) (Google/GitHub sign-in, **$2 sign-up credit**) covers every capability under one wallet and one bill. Account, credit and limits: https://docs.infrai.cc.

**Watermarked Creator Images Python: Storage**
- **Watermarked Creator Images Python:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Watermarked Creator Images Python:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
