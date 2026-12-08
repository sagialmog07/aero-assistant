"""Smoke test of a deployed Aero-Assistant, run after each release (docs/runbook.md).

    uv run python scripts/smoke.py https://aero-assistant-staging.onrender.com

It only reads and never logs in, so it is safe to run against any address at any time. It
prints how long each answer took; the first one includes waking a service that was asleep.
It exits with 1 when something is wrong.
"""

import re
import sys
import time
from collections.abc import Callable

import httpx2

# A free instance that sleeps takes about a minute to wake (D21).
FIRST_ANSWER_SECONDS = 180

HEADERS = (
    "strict-transport-security",
    "content-security-policy",
    "x-content-type-options",
    "referrer-policy",
)
# The API's description must not be served in production (D9).
CLOSED = ("/api/docs", "/api/redoc", "/api/openapi.json")
# Answers that need a login, asked without one.
PRIVATE = ("/api/auth/me", "/api/users")


def check(client: httpx2.Client, report: Callable[[str], None] = print) -> list[str]:
    """Everything found wrong at the client's address; an empty list when all is well."""
    wrong: list[str] = []

    def get(path: str, **options: object) -> httpx2.Response:
        started = time.perf_counter()
        response = client.get(path, **options)  # type: ignore[arg-type]
        report(f"{response.status_code}  {time.perf_counter() - started:6.2f} s  {path}")
        return response

    def expect(condition: bool, problem: str) -> None:
        if not condition:
            wrong.append(problem)

    for path in ("/api/health", "/api/health/db"):
        response = get(path)
        ok = response.status_code == 200 and response.text.replace(" ", "") == '{"status":"ok"}'
        expect(ok, f"{path} does not answer ok")

    page = get("/")
    expect(page.status_code == 200, "the page does not load")
    for name in HEADERS:
        expect(name in page.headers, f"the page has no {name} header")
    expect(
        "frame-ancestors 'none'" in page.headers.get("content-security-policy", ""),
        "other sites may show the page in a frame",
    )

    # The page is only a shell: a build that is missing or half copied shows here.
    script = re.search(r'src="(/assets/[^"]+\.js)"', page.text)
    if script is None:
        wrong.append("the page names no script")
    else:
        expect(get(script[1]).status_code == 200, "the page's script does not load")

    # A made-up other site asks: no answer may allow it to read (one address, no CORS).
    foreign = get("/api/health", headers={"Origin": "https://elsewhere.example"})
    expect("access-control-allow-origin" not in foreign.headers, "another site may read answers")
    expect(foreign.headers.get("cache-control") == "no-store", "API answers may be cached")

    for path in CLOSED:
        expect(get(path).status_code == 404, f"{path} is open")
    for path in PRIVATE:
        expect(get(path).status_code == 401, f"{path} answers without a login")

    if client.base_url.scheme == "https":
        plain = get(str(client.base_url.copy_with(scheme="http")), follow_redirects=False)
        moved = plain.status_code in (301, 308)
        secure = plain.headers.get("location", "").startswith("https://")
        expect(moved and secure, "plain http is not sent to https")

    return wrong


def main(arguments: list[str]) -> int:
    if len(arguments) != 1 or not arguments[0].startswith(("http://", "https://")):
        print("Usage: uv run python scripts/smoke.py https://<address>", file=sys.stderr)
        return 2
    try:
        with httpx2.Client(base_url=arguments[0], timeout=FIRST_ANSWER_SECONDS) as client:
            wrong = check(client)
    except httpx2.HTTPError as error:
        print(f"Could not reach the site: {type(error).__name__}", file=sys.stderr)
        return 1
    for problem in wrong:
        print(f"WRONG: {problem}", file=sys.stderr)
    print("Smoke test failed." if wrong else "Smoke test passed.")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
