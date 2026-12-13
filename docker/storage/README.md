# Storage - SeaweedFS (S3 API)

Object storage for pilot documents, the wiki, geo-zone packages and drone model photos. Clients never get storage credentials:
documents are uploaded through the backend, downloads go through short-lived presigned URLs.

- `storage` - SeaweedFS all-in-one (master, volume, filer, S3 gateway). Only the S3 port `8333` is meant to be reachable from outside
- `storage-init` - one-shot job: creates buckets, enables default encryption and TTL, uploads the generic drone photo. Safe to rerun

## Buckets and key tree

```
verification/                                   private, SSE-S3, objects expire after 30 days
  requests/{request_id}/{document_type}/{uuid}.{ext}
organizer/                                      private, SSE-S3, no expiration
  pilots/{pilot_id}/{document_type}/{uuid}.{ext}
wiki/                                           public read
  (layout is defined by the wiki ticket)
geozone/                                        private, read by presigned URLs
  geometry/{country}/... activity/{country}/...
catalog/                                        public read, no encryption
  models/{model_id}/{uuid}.webp
  defaults/generic.webp
```

- `verification` - documents of a `verification_request`, visible only to the moderator who reviews it.
  `{document_type}` matches `verification_document_type` enum (`privilege_a1` ... `privilege_sts02`, `operator_number`).
  Every closed request deletes its documents explicitly. TTL is a safety net
- `organizer` - pilot's personal documents, visible only to the pilot.
  On approval documents of a request with `keep_documents` are copied from `verification/` to `organizer/`, then the originals are deleted. Without the flag nothing is kept
- Object names are random UUIDs. Original file names live only in the database, keys contain no personal data
- `verification_document.document_path` stores the key without the bucket name

## Access model

| Identity    | Rights                                                    | Used by        |
|-------------|-----------------------------------------------------------|----------------|
| `admin`     | `Admin` on everything                                     | `storage-init` |
| `app`       | `Read`, `Write`, `List`, `Tagging` on every bucket        | backend        |
| `anonymous` | `Read:wiki`, `Read:catalog`                               | everyone       |

`app` cannot create or delete buckets, nor change their encryption. Private buckets are never readable anonymously.
Which prefix a user may touch (`requests/{id}` for the assigned moderator, `pilots/{own id}` for the pilot) is decided by the backend before signing a URL.

## Uploads and downloads

- Uploads go through the backend in two steps: a JSON preview checks the form and issues a token, then multipart `document_types` + `files` with that token. Files are read only after the token passes
- Limits (`backend_src/storage/files.py`): up to 10 MB, PDF, JPEG or PNG detected by file signature, not by name or `Content-Type`
- Downloads are presigned GET URLs with lifetime up to 5 minutes, except the public `catalog` bucket
- `GET /pilots/me/documents` lists the pilot's `organizer/` files with such URLs, the prefix comes from the access token
- URLs are signed for `STORAGE_PUBLIC_URL`, the backend itself talks to `STORAGE_URL`
- Dev, client on another device: set `STORAGE_BIND_HOST=0.0.0.0` and `STORAGE_PUBLIC_URL=http://<host LAN IP>:8333`, then `docker compose up -d storage app`.
  The client must use exactly this address, the host is part of the signature

## Drone model photos

- `catalog/` holds one photo per catalog drone model, `model.photo_path` stores the key without the bucket name
- Served directly, without signing: `{STORAGE_PUBLIC_URL}/catalog/{key}`. API returns it as `photo_url`.
  A CDN can be put in front of `STORAGE_PUBLIC_URL` without code changes
- A model without `photo_path` (a model a pilot typed in, a catalog model with no photo yet) gets `defaults/generic.webp` as `photo_url`.
  `storage-init` uploads it from `data/photo/generic.webp` on every run, with `Cache-Control: public, max-age=86400` since the key is fixed.
  To change it, replace the file and rerun `storage-init`
- Keys are random and never overwritten, objects are stored with `Cache-Control: public, max-age=31536000, immutable`.
  A new photo gets a new key, the old object is deleted after the database points to the new one
- Uploads: moderator only, up to 5 MB, JPEG, PNG or WebP detected by file signature, from 256 px on the longer side to 40 megapixels.
  Stored as a 512x512 lossy WebP (`backend_src/photo`): fitted whole on a transparent square, EXIF orientation applied, metadata dropped
- Existing deployments: rebuild and restart `storage` (new `s3.json` rights), rerun `storage-init` (creates the bucket),
  then `alembic upgrade head`

## Secrets

Set in `.env`, see `.env.example`:

- `STORAGE_ADMIN_KEY` / `STORAGE_ADMIN_SECRET`, `STORAGE_APP_KEY` / `STORAGE_APP_SECRET` - S3 credentials, rendered into `s3.json` at start (`chmod 600`, never committed)
- `STORAGE_SSE_KEY` - master key for SSE-S3. **Losing or changing it makes encrypted objects unreadable**
- `STORAGE_FILER_JWT_KEY` - protects the filer IAM API. Without it anyone reaching the filer port can create users

## Production notes

- Put a reverse proxy with TLS in front of `8333`, SeaweedFS S3 serves plain HTTP here
- Do not publish master (`9333`), volume (`8080`) and filer (`8888`) ports
- Back up the `storage_data` volume together with `STORAGE_SSE_KEY`
