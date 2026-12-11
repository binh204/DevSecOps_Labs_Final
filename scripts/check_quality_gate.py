#!/usr/bin/env python3
"""DefectDojo Security Quality Gate check for CI/CD pipelines."""

import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

DEFAULT_DEFECTDOJO_URL = "http://192.168.11.130:8080"
DEFAULT_PRODUCT_NAME = "Juice Shop"
DEFAULT_ENGAGEMENT_NAME = "CI/CD Pipeline Scan"
REQUEST_TIMEOUT_SECONDS = 30


def configure_console_encoding() -> None:
    """Ensure stdout/stderr never crash on non-UTF-8 Windows consoles."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def api_get(url: str, api_token: str, timeout: int = REQUEST_TIMEOUT_SECONDS) -> dict:
    """Perform an authenticated GET request to DefectDojo API v2."""
    req = urllib.request.Request(url)
    req.add_header("Authorization", f"Token {api_token}")
    req.add_header("Accept", "application/json")

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code} {exc.reason} from {url}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Connection error to {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise RuntimeError(f"Request timed out after {timeout}s: {url}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid JSON response from {url}: {exc}") from exc


def pick_exact_or_first(results: list[dict], expected_name: str) -> dict | None:
    """Prefer an exact name match from DefectDojo search results."""
    if not results:
        return None
    for item in results:
        if item.get("name") == expected_name:
            return item
    return results[0]


def resolve_product_id(base_url: str, api_token: str, product_name: str) -> int:
    """Find Product ID by name on DefectDojo."""
    url = f"{base_url}/api/v2/products/?name={urllib.parse.quote(product_name)}"
    data = api_get(url, api_token)
    match = pick_exact_or_first(data.get("results", []), product_name)
    if not match:
        raise RuntimeError(f"Product '{product_name}' not found on DefectDojo.")
    return match["id"]


def resolve_engagement_id(
    base_url: str,
    api_token: str,
    engagement_name: str,
    product_id: int | None,
    run_number: str | None,
) -> int:
    """Find Engagement ID by name (with optional product scope and CI build fallback)."""
    def fetch_engagement(name: str) -> dict | None:
        params = {"name": name}
        if product_id is not None:
            params["product"] = str(product_id)
        query = urllib.parse.urlencode(params)
        data = api_get(f"{base_url}/api/v2/engagements/?{query}", api_token)
        return pick_exact_or_first(data.get("results", []), name)

    if engagement_name:
        match = fetch_engagement(engagement_name)
        if match:
            return match["id"]

    if run_number:
        fallback_name = f"CI/CD Build #{run_number}"
        match = fetch_engagement(fallback_name)
        if match:
            return match["id"]
        raise RuntimeError(
            f"Engagement '{engagement_name}' or '{fallback_name}' not found on DefectDojo."
        )

    raise RuntimeError(f"Engagement '{engagement_name}' not found on DefectDojo.")


def build_next_page_url(base_url: str, next_link: str | None) -> str | None:
    """Rewrite DefectDojo pagination link to keep the configured base URL."""
    if not next_link:
        return None
    parsed = urllib.parse.urlparse(next_link)
    base_parsed = urllib.parse.urlparse(base_url)
    base_prefix = f"{base_parsed.scheme}://{base_parsed.netloc}"
    return f"{base_prefix}{parsed.path}?{parsed.query}" if parsed.query else f"{base_prefix}{parsed.path}"


def fetch_severity_counts(base_url: str, api_token: str, engagement_id: int) -> dict[str, int]:
    """Count active, non-duplicate, non-exempt findings by severity."""
    counts = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0, "Info": 0}
    query = urllib.parse.urlencode({
        "test__engagement": engagement_id,
        "active": "true",
        "duplicate": "false",
        "risk_accepted": "false",
        "false_p": "false",
        "out_of_scope": "false",
        "limit": 100,
    })
    current_url: str | None = f"{base_url}/api/v2/findings/?{query}"

    while current_url:
        data = api_get(current_url, api_token)
        for finding in data.get("results", []):
            # Double-check flags in case a DefectDojo version ignores a query filter
            if (
                finding.get("duplicate")
                or finding.get("risk_accepted")
                or finding.get("false_p")
                or finding.get("out_of_scope")
            ):
                continue

            sev = (finding.get("severity") or "").capitalize()
            if sev in counts:
                counts[sev] += 1
            else:
                counts["Info"] += 1

        current_url = build_next_page_url(base_url, data.get("next"))

    return counts


def main() -> None:
    configure_console_encoding()

    defectdojo_url = os.environ.get("DEFECTDOJO_URL", DEFAULT_DEFECTDOJO_URL).strip().rstrip("/")
    api_token = os.environ.get("API_TOKEN", "").strip()
    run_number = os.environ.get("RUN_NUMBER", "").strip() or None
    product_name = os.environ.get("PRODUCT_NAME", DEFAULT_PRODUCT_NAME).strip()
    engagement_name = os.environ.get("ENGAGEMENT_NAME", DEFAULT_ENGAGEMENT_NAME).strip()

    if not api_token:
        print("ERROR: API_TOKEN environment variable is missing!", file=sys.stderr)
        sys.exit(1)

    if not engagement_name and not run_number:
        print("ERROR: ENGAGEMENT_NAME or RUN_NUMBER environment variable is required!", file=sys.stderr)
        sys.exit(1)

    print("========== DEFECTDOJO SECURITY QUALITY GATE ==========")
    print(f"Product   : '{product_name or 'ALL'}'")
    print(f"Engagement: '{engagement_name}'")

    try:
        product_id = (
            resolve_product_id(defectdojo_url, api_token, product_name)
            if product_name
            else None
        )
        engagement_id = resolve_engagement_id(
            defectdojo_url, api_token, engagement_name, product_id, run_number
        )
        counts = fetch_severity_counts(defectdojo_url, api_token, engagement_id)
    except RuntimeError as exc:
        print(f"[FAILED] QUALITY GATE ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    print("\n--- SECURITY FINDINGS SUMMARY ---")
    print(f" Critical: {counts['Critical']}")
    print(f" High    : {counts['High']}")
    print(f" Medium  : {counts['Medium']}")
    print(f" Low     : {counts['Low']}")
    print(f" Info    : {counts['Info']}")
    print("---------------------------------\n")

    # Fail pipeline IF Critical > 0 or High > 0
    if counts["Critical"] > 0 or counts["High"] > 0:
        print(
            f"[FAILED] QUALITY GATE FAILED: Found {counts['Critical']} CRITICAL "
            f"and {counts['High']} HIGH vulnerability(ies)!"
        )
        print("Production Deployment BLOCKED by Security Policy.")
        sys.exit(1)

    print("[PASSED] QUALITY GATE PASSED: 0 Critical and 0 High vulnerabilities found.")
    if counts["Medium"] > 0 or counts["Low"] > 0:
        print(
            f"[WARNING] Found {counts['Medium']} Medium and {counts['Low']} Low findings. "
            "Allowed for deployment."
        )
    print("Production Deployment APPROVED.")
    sys.exit(0)


if __name__ == "__main__":
    main()
