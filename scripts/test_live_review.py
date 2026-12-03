#!/usr/bin/env python3
"""Offline tests for the SpaceGhostKilla live-review verifier."""

from email.message import Message
import io
from pathlib import Path
import re
import tempfile
import unittest
from urllib.request import Request

from check_live_review import (
    ASSETS,
    CSS_URL,
    ENDPOINTS,
    EXPECTED_CSP,
    FAVICON_URL,
    HERO_URL,
    JS_URL,
    LIMITS,
    PDF_PATH,
    PDF_URL,
    REQUIRED_TEXT,
    SERVICES_URL,
    TYPES,
    ZIP_PATH,
    ZIP_URL,
    ExactRedirectHandler,
    LiveReviewError,
    fetch_url,
    run,
    validate_url,
    verify_file,
    verify_services,
)


ROOT = Path(__file__).resolve().parents[1]
LIVE_REVIEW_WORKFLOW = ROOT / ".github/workflows/live-review.yml"
EXPECTED_LIVE_REVIEW_WORKFLOW = """name: Live services and download integrity

on:
  pull_request:
    branches: [main]
    paths:
      - 'scripts/check_live_review.py'
      - 'scripts/test_live_review.py'
      - 'services.html'
      - 'service-assets/**'
      - 'assets/downloads/SpaceGhostKilla-Cloud-Security-Quick-Audit-v1.2.pdf'
      - 'assets/downloads/sgk-quick-audit-v1.2.zip'
      - '.github/workflows/live-review.yml'
  push:
    branches: [main]
    paths:
      - 'scripts/check_live_review.py'
      - 'scripts/test_live_review.py'
      - 'services.html'
      - 'service-assets/**'
      - 'assets/downloads/SpaceGhostKilla-Cloud-Security-Quick-Audit-v1.2.pdf'
      - 'assets/downloads/sgk-quick-audit-v1.2.zip'
      - '.github/workflows/live-review.yml'
  schedule:
    - cron: '29 14 * * 4'
  workflow_dispatch:

permissions:
  contents: read

concurrency:
  group: live-review-${{ github.ref }}
  cancel-in-progress: true

jobs:
  validate:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Check out without persisted credentials
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
        with:
          persist-credentials: false
      - name: Run offline verifier tests
        run: python3 scripts/test_live_review.py

  live:
    if: (github.event_name == 'schedule' || github.event_name == 'workflow_dispatch') && github.ref == 'refs/heads/main'
    needs: validate
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - name: Check out trusted main without persisted credentials
        uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7
        with:
          persist-credentials: false
          ref: ${{ github.sha }}
      - name: Verify live services review and downloads
        run: python3 scripts/check_live_review.py
"""


def valid_services(extra: str = "", text_extra: str = "") -> bytes:
    markers = " ".join(REQUIRED_TEXT)
    return f"""<!doctype html><html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{EXPECTED_CSP}">
<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="robots" content="noindex,nofollow">
<meta name="description" content="review"><meta property="og:title" content="review"><meta property="og:type" content="website">
<title>Review</title><link rel="icon" href="service-assets/favicon.svg" type="image/svg+xml">
<link rel="stylesheet" href="service-assets/site.css">{extra}</head><body>
<a href="https://ill.network/review.html">Reviews</a><a href="index.html">Home</a><a href="#main">Main</a>
<a href="legal.html">Legal</a><a href="https://github.com/jordanistan">GitHub</a>
<a href="https://github.com/jordanistan/spaceghostkilla">Source</a>
<main id="main"><img src="service-assets/hero.svg" alt="">{markers} {text_extra}</main>
<script src="service-assets/site.js" defer></script></body></html>""".encode()


class FakeResponse:
    def __init__(self, body: bytes, *, url: str, content_type: str, status: int = 200, content_length: str | None = None) -> None:
        self.status = status
        self._url = url
        self._stream = io.BytesIO(body)
        self.headers = Message()
        self.headers["Content-Type"] = content_type
        if content_length is not None:
            self.headers["Content-Length"] = content_length

    def getcode(self) -> int:
        return self.status

    def geturl(self) -> str:
        return self._url

    def read(self, size: int = -1) -> bytes:
        return self._stream.read(size)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:  # noqa: ANN001
        return None


class FakeOpener:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = iter(responses)
        self.requests: list[tuple[Request, int | float | None]] = []

    def open(self, request: Request, timeout=None):  # noqa: ANN001
        self.requests.append((request, timeout))
        return next(self.responses)


class EndpointTests(unittest.TestCase):
    def test_only_exact_endpoints_are_allowed(self) -> None:
        for endpoint in ENDPOINTS:
            validate_url(endpoint)
        invalid = [
            "http://spaceghostkilla.com/services.html",
            "https://evil.example/services.html",
            "https://user@spaceghostkilla.com/services.html",
            "https://spaceghostkilla.com:443/services.html",
            f"{SERVICES_URL}?x=1",
            f"{SERVICES_URL}#main",
            "https://spaceghostkilla.com/%73ervices.html",
            "https://spaceghostkilla.com/../services.html",
        ]
        for endpoint in invalid:
            with self.subTest(endpoint=endpoint), self.assertRaises(LiveReviewError):
                validate_url(endpoint)

    def test_redirects_revalidate_exact_destination(self) -> None:
        handler = ExactRedirectHandler(SERVICES_URL)
        request = Request(SERVICES_URL)
        self.assertEqual(handler.redirect_request(request, None, 302, "Found", {}, SERVICES_URL).full_url, SERVICES_URL)
        with self.assertRaises(LiveReviewError):
            handler.redirect_request(request, None, 302, "Found", {}, PDF_URL)


class FetchTests(unittest.TestCase):
    def test_get_has_bounds_and_no_ambient_credentials(self) -> None:
        opener = FakeOpener([FakeResponse(valid_services(), url=SERVICES_URL, content_type="text/html")])
        self.assertEqual(fetch_url(SERVICES_URL, opener=opener), valid_services())
        request, timeout = opener.requests[0]
        headers = {key.casefold(): value for key, value in request.header_items()}
        self.assertEqual(request.get_method(), "GET")
        self.assertEqual(timeout, 10)
        self.assertEqual(headers["accept-encoding"], "identity")
        for forbidden in ("authorization", "cookie", "referer"):
            self.assertNotIn(forbidden, headers)

    def test_status_type_final_url_and_sizes_are_strict(self) -> None:
        cases = [
            FakeResponse(b"x", url=SERVICES_URL, content_type="text/html", status=503),
            FakeResponse(b"x", url=SERVICES_URL, content_type="application/json"),
            FakeResponse(b"x", url=PDF_URL, content_type="text/html"),
            FakeResponse(b"x", url=SERVICES_URL, content_type="text/html", content_length=str(LIMITS[SERVICES_URL] + 1)),
            FakeResponse(b"x", url=SERVICES_URL, content_type="text/html", content_length="bad"),
        ]
        for response in cases:
            with self.subTest(response=response), self.assertRaises(LiveReviewError):
                fetch_url(SERVICES_URL, opener=FakeOpener([response]))

    def test_streamed_limit_is_enforced(self) -> None:
        previous = LIMITS[SERVICES_URL]
        LIMITS[SERVICES_URL] = 4
        try:
            with self.assertRaises(LiveReviewError):
                fetch_url(SERVICES_URL, opener=FakeOpener([FakeResponse(b"12345", url=SERVICES_URL, content_type="text/html")]))
        finally:
            LIMITS[SERVICES_URL] = previous


class ServicesTests(unittest.TestCase):
    def test_reviewed_services_page_passes(self) -> None:
        self.assertEqual(len(verify_services(valid_services())), 64)

    def test_every_required_boundary_is_required(self) -> None:
        for marker in REQUIRED_TEXT:
            with self.subTest(marker=marker), self.assertRaises(LiveReviewError):
                verify_services(valid_services().replace(marker.encode(), b"removed", 1))

    def test_active_and_external_content_is_rejected(self) -> None:
        extras = [
            '<form action="https://evil.example"></form>',
            '<script src="https://evil.example/x.js" defer></script>',
            '<script>alert(1)</script>',
            '<link rel="stylesheet" href="https://evil.example/x.css">',
            '<img src="https://evil.example/pixel.png">',
            '<meta http-equiv="refresh" content="0;url=https://evil.example">',
            '<base href="https://evil.example/">',
            '<iframe src="https://evil.example"></iframe>',
            '<svg><use href="https://evil.example/icons.svg#x"></use></svg>',
            '<video poster="https://evil.example/pixel.png"></video>',
            '<div data="https://evil.example/x">x</div>',
            '<a href="#main" ping="https://evil.example/collect">x</a>',
            '<div onclick="alert(1)">x</div>',
            '<div style="background:url(https://evil.example)">x</div>',
        ]
        for extra in extras:
            with self.subTest(extra=extra), self.assertRaises(LiveReviewError):
                verify_services(valid_services(extra=extra))

    def test_capture_tracker_and_held_domain_markers_are_rejected(self) -> None:
        markers = [
            "mailto:support@spaceghostkilla.com",
            "tel:+15125550100",
            "formspree",
            "stripe.com",
            "paypal.com",
            "cloudflareinsights",
            "beacon.min.js",
            "localStorage",
            "sessionStorage",
            "XMLHttpRequest",
            "sxswasted.com",
            "austinfcsoccer.com",
            "Field Manual is now available",
            "now accepting clients",
            "FedRAMP certified",
        ]
        for marker in markers:
            with self.subTest(marker=marker), self.assertRaises(LiveReviewError):
                verify_services(valid_services(text_extra=marker))

    def test_invalid_utf8_and_resource_drift_are_rejected(self) -> None:
        with self.assertRaises(LiveReviewError):
            verify_services(b"\xff")
        with self.assertRaises(LiveReviewError):
            verify_services(valid_services().replace(b"service-assets/site.js", b"service-assets/other.js"))


class DownloadAndRunTests(unittest.TestCase):
    def test_download_requires_signature_and_exact_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.pdf"
            path.write_bytes(b"%PDF-reviewed")
            self.assertEqual(len(verify_file(b"%PDF-reviewed", path, b"%PDF-")), 64)
            with self.assertRaises(LiveReviewError):
                verify_file(b"%PDF-changed", path, b"%PDF-")
            with self.assertRaises(LiveReviewError):
                verify_file(b"not-pdf", path, b"%PDF-")

    def test_checked_in_review_and_assets_match_the_verifier(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(len(verify_services((root / "services.html").read_bytes())), 64)
        for path in ASSETS.values():
            asset = root / path
            self.assertTrue(asset.is_file())
            self.assertEqual(len(verify_file(asset.read_bytes(), asset)), 64)

    def test_full_run_fetches_seven_fixed_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / Path(PDF_PATH).parent).mkdir(parents=True)
            for path in ASSETS.values():
                (root / path).parent.mkdir(parents=True, exist_ok=True)
                (root / path).write_bytes(path.encode())
            (root / PDF_PATH).write_bytes(b"%PDF-reviewed")
            (root / ZIP_PATH).write_bytes(b"PK\x03\x04reviewed")
            opener = FakeOpener([
                FakeResponse(valid_services(), url=SERVICES_URL, content_type="text/html"),
                FakeResponse(b"service-assets/site.css", url=CSS_URL, content_type="text/css"),
                FakeResponse(b"service-assets/site.js", url=JS_URL, content_type="application/javascript"),
                FakeResponse(b"service-assets/hero.svg", url=HERO_URL, content_type="image/svg+xml"),
                FakeResponse(b"service-assets/favicon.svg", url=FAVICON_URL, content_type="image/svg+xml"),
                FakeResponse(b"%PDF-reviewed", url=PDF_URL, content_type="application/pdf"),
                FakeResponse(b"PK\x03\x04reviewed", url=ZIP_URL, content_type="application/x-zip-compressed"),
            ])
            evidence = run(opener=opener, root=root)
            self.assertEqual(
                [request.full_url for request, _ in opener.requests],
                [SERVICES_URL, CSS_URL, JS_URL, HERO_URL, FAVICON_URL, PDF_URL, ZIP_URL],
            )
            self.assertEqual(evidence["pdf_bytes"], 13)

    def test_complete_live_review_workflow_contract_is_exact(self) -> None:
        self.assertEqual(
            LIVE_REVIEW_WORKFLOW.read_bytes(),
            EXPECTED_LIVE_REVIEW_WORKFLOW.encode("utf-8"),
        )

    def test_read_only_build_workflows_do_not_persist_checkout_credentials(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for relative_path, expected_timeouts in (
            (".github/workflows/pages.yml", 2),
            (".github/workflows/site-checks.yml", 1),
        ):
            with self.subTest(workflow=relative_path):
                workflow = (root / relative_path).read_text()
                self.assertEqual(workflow.count("uses: actions/checkout@"), 1)
                self.assertEqual(workflow.count("persist-credentials: false"), 1)
                self.assertEqual(workflow.count("timeout-minutes: 10"), expected_timeouts)
                self.assertIn("permissions:\n  contents: read", workflow)

    def test_codeql_workflow_is_pinned_least_privilege_and_time_bounded(self) -> None:
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github/workflows/codeql.yml").read_text()
        analyze = workflow.split("\njobs:\n  analyze:\n", 1)[1]
        checkout_sha = "3d3c42e5aac5ba805825da76410c181273ba90b1"
        codeql_sha = "915412ff23e8b7659517e607487dbeae018f2934"

        self.assertIn("permissions:\n  contents: read", workflow)
        self.assertIn(
            "permissions:\n      actions: read\n      contents: read\n      security-events: write",
            analyze,
        )
        self.assertNotIn("pull_request_target", workflow)
        self.assertEqual(analyze.count("timeout-minutes: 15"), 1)
        self.assertEqual(
            analyze.count(
                "uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1"
            ),
            1,
        )
        self.assertEqual(analyze.count("persist-credentials: false"), 1)
        self.assertEqual(analyze.count(f"github/codeql-action/init@{codeql_sha}"), 1)
        self.assertEqual(analyze.count(f"github/codeql-action/analyze@{codeql_sha}"), 1)
        self.assertEqual(analyze.count("# v4.39.5"), 2)
        uses = re.findall(
            r"(?m)^[ \t]*(?:- )?uses:[ \t]*([^\s#]+)", workflow
        )
        self.assertEqual(
            uses,
            [
                f"actions/checkout@{checkout_sha}",
                f"github/codeql-action/init@{codeql_sha}",
                f"github/codeql-action/analyze@{codeql_sha}",
            ],
        )
        for action in uses:
            with self.subTest(action=action):
                self.assertRegex(action, r"^[^@\s]+@[0-9a-f]{40}$")
        self.assertIn("languages: javascript-typescript", analyze)
        self.assertIn("queries: security-extended", analyze)


if __name__ == "__main__":
    unittest.main()
    FAVICON_URL,
    HERO_URL,
    JS_URL,
