#!/usr/bin/env python3
"""Plan or explicitly apply Markdown image URL replacements for R2-compatible storage."""

import argparse
import datetime as dt
import hashlib
import hmac
import json
import os
import re
import shutil
import sys
import http.client
import urllib.parse
import ssl
from pathlib import Path


INLINE_IMAGE_RE = re.compile(r"!\[[^\]]*\]\(([^)]+)\)")
HTML_IMAGE_RE = re.compile(r"(<img\b[^>]*?\bsrc\s*=\s*)([\"']?)([^\"'>\s]+)(\2)", re.IGNORECASE)
IMAGE_REFERENCE_RE = re.compile(r"!\[[^\]]*\]\[([^\]]+)\]")
REFERENCE_DEF_RE = re.compile(r"^\[([^\]]+)\]\s*:\s*(.+)$", re.MULTILINE)
REMOTE_PREFIXES = ("http://", "https://", "data:", "mailto:")


def is_remote(value):
    return value.strip().lower().startswith(REMOTE_PREFIXES)


def split_target(value):
    text = value.strip()
    if text.startswith("<"):
        close = text.find(">")
        if close >= 0:
            return text[1:close].strip(), text[close + 1 :]
    pieces = text.split(maxsplit=1)
    return pieces[0], "" if len(pieces) == 1 else " " + pieces[1]


def find_markdown_files(target, recursive):
    if target.is_file():
        return [target]
    pattern = "**/*.md" if recursive else "*.md"
    return sorted(path for path in target.glob(pattern) if path.is_file())


def normalize_source(markdown_file, raw):
    value = urllib.parse.unquote(raw)
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = markdown_file.parent / candidate
    return candidate.resolve()


def safe_name(name):
    value = re.sub(r"[^A-Za-z0-9._-]+", "-", name.strip())
    value = re.sub(r"-{2,}", "-", value).strip(".-")
    return value or "image"


def object_key(local_file, prefix):
    digest = hashlib.sha256(local_file.read_bytes()).hexdigest()[:16]
    base = f"{digest}-{safe_name(local_file.name)}"
    clean_prefix = prefix.strip("/")
    return f"{clean_prefix}/{base}" if clean_prefix else base


def public_url(base, key):
    return base.rstrip("/") + "/" + urllib.parse.quote(key, safe="/-_.~")


def replace_spans(text, spans):
    result = text
    for start, end, replacement in sorted(spans, reverse=True):
        result = result[:start] + replacement + result[end:]
    return result


def collect_occurrences(markdown_file, text):
    items = []
    used_reference_labels = {match.group(1).strip().lower() for match in IMAGE_REFERENCE_RE.finditer(text)}
    for match in INLINE_IMAGE_RE.finditer(text):
        raw, tail = split_target(match.group(1))
        items.append({"kind": "markdown", "start": match.start(1), "end": match.end(1), "raw": raw, "tail": tail})
    for match in HTML_IMAGE_RE.finditer(text):
        items.append({"kind": "html", "start": match.start(3), "end": match.end(3), "raw": match.group(3), "tail": ""})
    for match in REFERENCE_DEF_RE.finditer(text):
        if match.group(1).strip().lower() not in used_reference_labels:
            continue
        raw, tail = split_target(match.group(2))
        items.append({"kind": "reference", "start": match.start(2), "end": match.end(2), "raw": raw, "tail": tail})
    return items


def report_path(markdown_file):
    return markdown_file.with_suffix(markdown_file.suffix + ".image-publish-plan.json")


def read_url_map(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("URL map must be a JSON object of local reference to public URL.")
    for target in payload.values():
        if not isinstance(target, str) or not re.fullmatch(r"""https://[^\s<>"'()]+""", target):
            raise ValueError("Expected an HTTPS URL safe for Markdown and HTML.")
        parsed = urllib.parse.urlsplit(target)
        if not parsed.hostname or parsed.username is not None or parsed.port == 0:
            raise ValueError("Every URL map entry must use a string source and an HTTPS public URL.")
    return payload


def environment_or_arg(value, name, default=None):
    return value or os.getenv(name) or default


R2_HOST = re.compile(r"[a-f0-9]{32}(?:[.](?:eu|fedramp))?[.]r2[.]cloudflarestorage[.]com")
DNS_NAME = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.])+[a-z]{2,63}")


def https_url(value, origin_only=False):
    if not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?(?:/[a-zA-Z0-9._~%/-]*)?", value):
        raise ValueError("Use an HTTPS DNS address without credentials, query or fragment.")
    url = urllib.parse.urlsplit(value)
    if not url.hostname or not DNS_NAME.fullmatch(url.hostname) or url.port == 0:
        raise ValueError("Invalid HTTPS hostname or port.")
    if origin_only and url.path not in ("", "/"):
        raise ValueError("Upload endpoint must be an origin without a path.")
    return url


def upload_config(args):
    if not args.apply or not args.confirm_upload or args.confirm_write or args.url_map:
        raise ValueError("Upload requires --apply --confirm-upload.")
    account_id = environment_or_arg(args.account_id, "R2_ACCOUNT_ID")
    endpoint = environment_or_arg(args.endpoint, "R2_ENDPOINT")
    if not endpoint and account_id:
        if not re.fullmatch("[a-fA-F0-9]{32}", account_id):
            raise ValueError("Expected a 32-character hexadecimal R2 account ID.")
        endpoint = f"https://{account_id}.r2.cloudflarestorage.com"
    url = https_url(endpoint or "", origin_only=True)
    origin = "https://" + url.netloc.lower()
    trusted = R2_HOST.fullmatch(url.hostname) and url.port in (None, 443)
    if (not trusted or args.confirm_endpoint) and args.confirm_endpoint != origin:
        raise ValueError("Review the custom HTTPS origin and pass its exact value with --confirm-endpoint.")
    config = {
        "access_key_id": os.environ.get("R2_ACCESS_KEY_ID"),
        "secret_access_key": os.environ.get("R2_SECRET_ACCESS_KEY"),
        "bucket": environment_or_arg(args.bucket, "R2_BUCKET"),
        "public_base_url": environment_or_arg(args.public_base_url, "R2_PUBLIC_BASE_URL"),
        "endpoint": origin,
        "region": environment_or_arg(args.region, "R2_REGION", "auto"),
        "key_prefix": environment_or_arg(args.key_prefix, "R2_KEY_PREFIX", "md-assets"),
    }
    missing = [name for name in ("access_key_id", "secret_access_key", "bucket", "public_base_url", "endpoint") if not config[name]]
    if missing:
        raise ValueError("Missing upload configuration: " + ", ".join(missing))
    https_url(config["public_base_url"])
    if not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", config["bucket"]):
        raise ValueError("Invalid storage bucket name.")
    if not re.fullmatch(r"[A-Za-z0-9-]+", config["region"]):
        raise ValueError("Invalid storage region.")
    return config


def signing_key(secret, date_text, region):
    def signed(key, value):
        return hmac.new(key, value.encode("utf-8"), hashlib.sha256).digest()

    date_key = signed(("AWS4" + secret).encode("utf-8"), date_text)
    region_key = signed(date_key, region)
    service_key = signed(region_key, "s3")
    return signed(service_key, "aws4_request")


def signed_headers(url, access_key_id, secret_access_key, region, content_type, payload):
    parsed = urllib.parse.urlsplit(url)
    now = dt.datetime.now(dt.timezone.utc)
    amz_time = now.strftime("%Y%m%dT%H%M%SZ")
    date_text = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(payload).hexdigest()
    canonical_headers = {
        "content-type": content_type,
        "host": parsed.netloc,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_time,
    }
    header_names = ";".join(sorted(canonical_headers))
    canonical_header_text = "".join(f"{key}:{canonical_headers[key]}\n" for key in sorted(canonical_headers))
    query = urllib.parse.urlencode(sorted(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)))
    canonical_request = "\n".join(["PUT", parsed.path or "/", query, canonical_header_text, header_names, payload_hash])
    scope = f"{date_text}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_time, scope, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()])
    signature = hmac.new(signing_key(secret_access_key, date_text, region), string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Content-Type": content_type,
        "Host": parsed.netloc,
        "X-Amz-Content-Sha256": payload_hash,
        "X-Amz-Date": amz_time,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={access_key_id}/{scope}, SignedHeaders={header_names}, Signature={signature}",
    }


def image_type(payload):
    for marker, media in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
                          (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif")):
        if payload.startswith(marker):
            return media
    if payload.startswith(b"RIFF") and payload[8:12] == b"WEBP":
        return "image/webp"
    if payload[4:12] in (b"ftypavif", b"ftypavis"):
        return "image/avif"
    raise ValueError("Unsupported image signature. Use PNG, JPEG, GIF, WebP or AVIF.")


def put_object(config, local_file, key):
    payload = local_file.read_bytes()
    content_type = image_type(payload)
    if not key.split("/")[-1].startswith(hashlib.sha256(payload).hexdigest()[:16] + "-"):
        raise ValueError("Image changed after planning. Review a new plan.")
    path = "/" + config["bucket"] + "/" + urllib.parse.quote(key, safe="/-_.~")
    url = https_url(config["endpoint"], origin_only=True)
    headers = signed_headers(config["endpoint"] + path, config["access_key_id"],
                             config["secret_access_key"], config["region"], content_type, payload)
    # One TLS connection to the reviewed origin. Never forward a signed PUT on redirect.
    connection = http.client.HTTPSConnection(url.hostname, url.port, timeout=120, context=ssl.create_default_context())
    try:
        connection.request("PUT", path, body=payload, headers=headers)
        status = connection.getresponse().status
        if not 200 <= status < 300:
            raise RuntimeError(f"Upload failed with HTTP {status}. Redirects are disabled.")
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise RuntimeError("Upload failed. Check the HTTPS endpoint and credentials.") from exc
    finally:
        connection.close()
    return public_url(config["public_base_url"], key)


def build_plan(markdown_file, project_root, base_url, prefix):
    text = markdown_file.read_text(encoding="utf-8")
    report = {
        "file": markdown_file.name,
        "mode": "plan",
        "project_root": ".",
        "key_prefix": prefix.strip("/"),
        "planned": [],
        "skipped_remote": [],
        "issues": [],
        "replacements": [],
    }
    seen = {}
    for occurrence in collect_occurrences(markdown_file, text):
        raw = occurrence["raw"]
        if is_remote(raw):
            report["skipped_remote"].append({"kind": occurrence["kind"], "source": raw})
            continue
        local_file = normalize_source(markdown_file, raw)
        if not local_file.is_file():
            report["issues"].append({"kind": occurrence["kind"], "source": raw, "reason": "local image not found"})
            continue
        if project_root not in (local_file, *local_file.parents):
            report["issues"].append({"kind": occurrence["kind"], "source": raw, "reason": "local image is outside project root"})
            continue
        record = seen.setdefault(str(local_file), {"key": object_key(local_file, prefix), "sources": []})
        record["sources"].append({"kind": occurrence["kind"], "source": raw, "start": occurrence["start"], "end": occurrence["end"], "tail": occurrence["tail"]})
    for local_path, detail in sorted(seen.items()):
        report["planned"].append(
            {
                "local": str(Path(local_path).relative_to(project_root)) if project_root in (Path(local_path), *Path(local_path).parents) else str(Path(local_path)),
                "object_key": detail["key"],
                "planned_url": public_url(base_url, detail["key"]),
                "occurrences": len(detail["sources"]),
            }
        )
        for source in detail["sources"]:
            source["local_path"] = local_path
            source["object_key"] = detail["key"]
            report["replacements"].append(source)
    return text, report


def apply_plan(markdown_file, original, report, args, url_map):
    if not args.apply or (url_map is not None and (not args.confirm_write or args.confirm_upload)):
        raise ValueError("Missing explicit write confirmation.")
    if report["issues"]:
        report["mode"] = "blocked"
        report["apply_reason"] = "Resolve all issues before any upload or rewrite."
        return False
    urls = {}
    if url_map is not None:
        for replacement in report["replacements"]:
            mapped = url_map.get(replacement["source"])
            if not mapped:
                report["issues"].append({"source": replacement["source"], "reason": "URL map has no replacement"})
            else:
                urls[replacement["local_path"]] = mapped
        if report["issues"]:
            report["mode"] = "blocked"
            report["apply_reason"] = "Complete the URL map before rewriting."
            return False
        report["mode"] = "apply-url-map"
    else:
        try:
            config = upload_config(args)
            for item in report["planned"]:
                if ".." in item["object_key"].split("/") or "." in item["object_key"].split("/"):
                    raise ValueError("Invalid object key prefix.")
            for item in report["replacements"]:
                with Path(item["local_path"]).open("rb") as stream:
                    image_type(stream.read(16))
        except ValueError as error:
            report["issues"].append({"reason": str(error)})
            report["mode"] = "blocked"
            report["apply_reason"] = "Resolve the reported issue before uploading or rewriting."
            return False
        report["mode"] = "apply-upload"
        uploaded = {}
        for replacement in report["replacements"]:
            local_path = replacement["local_path"]
            if local_path not in uploaded:
                try:
                    uploaded[local_path] = put_object(config, Path(local_path), replacement["object_key"])
                except (RuntimeError, ValueError) as error:
                    report["issues"].append({"source": replacement["source"], "reason": str(error)})
                    report["apply_reason"] = "One or more uploads failed; Markdown was left unchanged."
                    return False
            urls[local_path] = uploaded[local_path]
    spans = []
    for replacement in report["replacements"]:
        replacement["public_url"] = urls[replacement["local_path"]]
        spans.append((replacement["start"], replacement["end"], urls[replacement["local_path"]] + replacement["tail"]))
    updated = replace_spans(original, spans)
    if updated == original:
        report["apply_reason"] = "No local references required rewriting."
        return True
    backup = markdown_file.with_suffix(markdown_file.suffix + ".bak")
    shutil.copy2(markdown_file, backup)
    markdown_file.write_text(updated, encoding="utf-8")
    report["backup"] = str(backup)
    report["apply_reason"] = "Uploaded or mapped public URLs and rewrote local references."
    return True


def write_report(path, report):
    clean = json.loads(json.dumps(report))
    for replacement in clean["replacements"]:
        for field in ("start", "end", "tail", "local_path"):
            replacement.pop(field, None)
    if "backup" in clean:
        clean["backup"] = Path(clean["backup"]).name
    path.write_text(json.dumps(clean, ensure_ascii=False, indent=2), encoding="utf-8")


def process(markdown_file, args, project_root, base_url, url_map):
    if project_root not in markdown_file.resolve().parents or markdown_file.is_symlink():
        raise SystemExit("Markdown must be inside the reviewed root and cannot be a symlink.")
    for output in (report_path(markdown_file), markdown_file.with_suffix(markdown_file.suffix + ".bak")):
        if output.is_symlink() or (output.exists() and (not output.is_file() or output.stat().st_nlink != 1)):
            raise SystemExit("Unsafe report or backup destination.")
    original, report = build_plan(markdown_file, project_root, base_url, args.key_prefix or os.getenv("R2_KEY_PREFIX", "md-assets"))
    success = True
    if args.apply:
        success = apply_plan(markdown_file, original, report, args, url_map)
    report_file = report_path(markdown_file)
    write_report(report_file, report)
    print(f"[{'OK' if success and not report['issues'] else 'BLOCKED'}] {markdown_file.name}")
    print(f"  planned={len(report['planned'])} skipped_remote={len(report['skipped_remote'])} issues={len(report['issues'])}")
    print(f"  report={report_file}")
    return success and not report["issues"]


def parser():
    class SafeParser(argparse.ArgumentParser):
        def error(self, message):
            self.exit(2, "Invalid arguments. Use --help. Supply R2 keys only through the environment.\n")

    result = SafeParser(allow_abbrev=False, description="Plan or explicitly apply Markdown image URL replacements for R2-compatible storage.")
    result.add_argument("target", help="Markdown file or directory")
    result.add_argument("--recursive", action="store_true", help="Process Markdown recursively when target is a directory")
    result.add_argument("--project-root", help="Reviewed root for local images; defaults to the target directory")
    result.add_argument("--apply", action="store_true", help="Allow an upload or a reviewed URL-map rewrite")
    result.add_argument("--confirm-upload", action="store_true", help="Confirm the external upload and Markdown rewrite path")
    result.add_argument("--confirm-write", action="store_true", help="Confirm the URL-map Markdown rewrite path")
    result.add_argument("--url-map", help="Reviewed JSON map from local image reference to public URL")
    result.add_argument("--key-prefix", help="Override R2_KEY_PREFIX")
    result.add_argument("--public-base-url", help="Override R2_PUBLIC_BASE_URL")
    result.add_argument("--confirm-endpoint", help="Exact reviewed custom HTTPS origin for upload")
    result.add_argument("--endpoint", help="Override R2_ENDPOINT")
    result.add_argument("--account-id", help="Override R2_ACCOUNT_ID")
    result.add_argument("--bucket", help="Override R2_BUCKET")
    result.add_argument("--region", help="Override R2_REGION")
    return result


def main():
    args = parser().parse_args()
    if args.confirm_endpoint and not (args.apply and args.confirm_upload and not args.url_map):
        raise SystemExit("--confirm-endpoint requires upload mode.")
    if Path(args.target).expanduser().is_symlink():
        raise SystemExit("Choose a real Markdown file or directory.")
    target = Path(args.target).expanduser().resolve()
    if not target.exists():
        raise SystemExit(f"Target not found: {target}")
    if args.apply and args.url_map:
        if not args.confirm_write or args.confirm_upload:
            raise SystemExit("URL-map apply requires --apply --confirm-write and must not include --confirm-upload.")
    elif args.apply:
        if not args.confirm_upload or args.confirm_write:
            raise SystemExit("Upload apply requires --apply --confirm-upload and must not include --confirm-write.")
    elif args.confirm_upload or args.confirm_write or args.url_map:
        raise SystemExit("Confirmation and URL-map options require --apply.")
    try:
        url_map = read_url_map(Path(args.url_map).expanduser().resolve()) if args.url_map else None
    except (ValueError, OSError) as error:
        raise SystemExit("Invalid URL map. Supply a readable JSON object with HTTPS targets.") from error
    default_root = target if target.is_dir() else target.parent
    project_root = Path(args.project_root).expanduser().resolve() if args.project_root else default_root
    if not project_root.is_dir():
        raise SystemExit(f"Project root is not a directory: {project_root}")
    base_url = environment_or_arg(args.public_base_url, "R2_PUBLIC_BASE_URL", "https://example.invalid")
    try:
        https_url(base_url)
    except ValueError as error:
        raise SystemExit(str(error)) from None
    files = find_markdown_files(target, args.recursive)
    if not files:
        print("No Markdown files found.")
        return 0
    outcomes = [process(markdown_file, args, project_root, base_url, url_map) for markdown_file in files]
    return 0 if all(outcomes) else 2


if __name__ == "__main__":
    sys.exit(main())
