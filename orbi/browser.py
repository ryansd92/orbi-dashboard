"""Optional isolated Firefox reader. No clicks, form submissions, traces or HARs."""
import asyncio
import re
from urllib.parse import urlsplit

from .parsing import CollectionError, parse_logs
from .transport import readonly_page
from .credentials import router_password
from .config import ROUTER_HOSTNAMES


async def read_firefox(settings, inspect=False):
    if settings.router_host in ROUTER_HOSTNAMES:
        # Playwright cannot verify this pin before sending Basic credentials.
        raise CollectionError("firefox_hostname_pin_unavailable")
    try:
        from playwright.async_api import async_playwright
    except ImportError:
        raise CollectionError("firefox_not_installed") from None
    readonly_page(settings.logs_path)
    if settings.tls_mode != "system" and not settings.firefox_insecure:
        raise CollectionError("firefox_tls_exception_not_enabled")
    password = router_password(settings)
    origin = f"https://{settings.router_host}:{settings.router_port}"
    requests = set()
    async with async_playwright() as p:
        browser = await p.firefox.launch(headless=True)
        try:
            context = await browser.new_context(
                ignore_https_errors=settings.firefox_insecure,
                http_credentials={"username": settings.username, "password": password, "origin": origin},
                service_workers="block", accept_downloads=False,
            )
            async def guard(route):
                url = urlsplit(route.request.url)
                same = url.scheme == "https" and url.hostname == settings.router_host and (url.port or 443) == settings.router_port
                asset = bool(re.fullmatch(r"/[A-Za-z0-9_./-]+\.(?:js|css|png|gif|jpg|svg|woff2?)", url.path))
                page = url.path == settings.logs_path
                allowed = same and route.request.method == "GET" and not url.query and (asset or page)
                if allowed:
                    requests.add(url.path)
                    await route.continue_()
                else:
                    await route.abort()
            await context.route("**/*", guard)
            await context.route_web_socket("**/*", lambda route: route.close())
            page = await context.new_page()
            page.set_default_timeout(settings.timeout * 1000)
            response = await page.goto(origin + settings.logs_path, wait_until="domcontentloaded", timeout=settings.timeout * 1000)
            if not response or response.status >= 400:
                raise CollectionError("firefox_page_failed")
            if inspect:
                # Only approved path names; no response bodies, headers, query strings or values.
                frames = []
                for frame in page.frames:
                    for path in await frame.locator("iframe,frame").evaluate_all("els => els.map(e => e.getAttribute('src') || '')"):
                        try:
                            frames.append(readonly_page("/" + path.lstrip("/")))
                        except CollectionError:
                            pass
                return {"allowed_get_paths": sorted(requests), "frame_paths_for_local_review": frames}
            # Includes rendered frame content where the approved page itself is framed.
            matches = []
            for frame in page.frames:
                locator = frame.locator(settings.logs_selector)
                if await locator.count() == 1:
                    text = await locator.evaluate("el => el.value ?? el.innerText")
                    if len(text) > 2 * 1024 * 1024:
                        raise CollectionError("response_too_large")
                    matches.append(text)
            if len(matches) != 1:
                raise CollectionError("log_selector_mismatch")
            return {"records": parse_logs(matches[0], settings.router_timezone, settings.logs_newest_first)}
        except CollectionError:
            raise
        except Exception:
            raise CollectionError("firefox_failed") from None
        finally:
            await browser.close()


def firefox_logs(settings, inspect=False):
    async def bounded():
        try:
            return await asyncio.wait_for(read_firefox(settings, inspect), timeout=settings.timeout * 4 + 10)
        except TimeoutError:
            raise CollectionError("firefox_timeout") from None
    return asyncio.run(bounded())
