import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

try:
    from playwright.sync_api import BrowserContext, Locator, Page, TimeoutError, sync_playwright
except ModuleNotFoundError:
    BrowserContext = Locator = Page = object  # type: ignore
    TimeoutError = Exception  # type: ignore
    sync_playwright = None  # type: ignore


JD_HOME = "https://www.jd.com/"
DEFAULT_CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"
DEFAULT_CDP_URL = "http://127.0.0.1:9222"


TEXT_SEARCH = "\u641c\u7d22"
TEXT_SALES = "\u9500\u91cf"
TEXT_REVIEWS_TAB = "\u5546\u54c1\u8bc4\u4ef7"
TEXT_GOT_IT = "\u77e5\u9053\u4e86"
TEXT_STAR = "\u661f"
TEXT_ANONYMOUS = "\u533f\u540d\u7528\u6237"
TEXT_ALL_REVIEWS = "\u5168\u90e8\u8bc4\u4ef7"
TEXT_BIG_REVIEWS = "\u5927\u5bb6\u8bc4"
TEXT_SUPER_PRAISE = "\u8d85\u8d5e"
TEXT_GOOD_REVIEW = "\u597d\u8bc4"
TEXT_BAD_REVIEW = "\u5dee\u8bc4"
TEXT_GLOBAL_BUY = "\u5168\u7403\u8d2d"
PRODUCT_CARD_SELECTOR = (
    "[data-sku].plugin_goodsCardWrapper, "
    "[data-sku][class*='goodsCard'], "
    "[data-sku][class*='qmgi3'], "
    ".gl-item, "
    "[class*='gl-item']"
)
REVIEW_CARD_SELECTOR = ".jdc-pc-rate-card, #comment-root li.item, .comment-root li.item"


def log(message: str) -> None:
    print(f"[jd-rpa] {message}", flush=True)


def normalize_jd_url(url: str) -> str:
    if url.startswith("//"):
        return "https:" + url
    return urljoin(JD_HOME, url)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def path_exists(path: str) -> bool:
    return bool(path) and Path(path).exists()


def detect_local_browser_data() -> Dict[str, Optional[str]]:
    local_app_data = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        {
            "channel": "chrome",
            "user_data_dir": str(Path(local_app_data) / "Google" / "Chrome" / "User Data"),
            "executable_path": DEFAULT_CHROME_EXE,
        },
        {
            "channel": "msedge",
            "user_data_dir": str(Path(local_app_data) / "Microsoft" / "Edge" / "User Data"),
            "executable_path": None,
        },
    ]
    for candidate in candidates:
        if path_exists(candidate["user_data_dir"]):
            return candidate
    return {"channel": None, "user_data_dir": None, "executable_path": None}


def build_browser_launch_options(args: argparse.Namespace) -> Dict[str, object]:
    detected = detect_local_browser_data()
    user_data_dir = args.user_data_dir or detected["user_data_dir"]
    channel = args.browser_channel
    if channel == "auto":
        channel = detected["channel"]
    if channel == "chromium":
        channel = None
    executable_path = args.browser_executable or detected.get("executable_path")
    if executable_path and not path_exists(executable_path):
        raise RuntimeError(f"Browser executable does not exist: {executable_path}")

    if not user_data_dir:
        raise RuntimeError(
            "Cannot find local Chrome user data. Pass --user-data-dir manually."
        )

    browser_args = [
        f"--profile-directory={args.profile_directory}",
        "--disable-blink-features=AutomationControlled",
        "--start-maximized",
    ]
    launch_options: Dict[str, object] = {
        "user_data_dir": user_data_dir,
        "headless": args.headless,
        "slow_mo": args.slow_mo,
        "viewport": {"width": 1366, "height": 900},
        "locale": "zh-CN",
        "args": browser_args,
    }
    if channel:
        launch_options["channel"] = channel
    if executable_path:
        launch_options["executable_path"] = executable_path
        launch_options.pop("channel", None)

    log(f"Use local browser profile: {user_data_dir}")
    log(f"Browser executable: {executable_path or 'not specified'}")
    log(f"Browser channel: {channel or 'playwright chromium'}")
    log(f"Chrome profile directory: {args.profile_directory}")
    return launch_options


def ensure_cdp_available(cdp_url: str) -> None:
    version_url = cdp_url.rstrip("/") + "/json/version"
    try:
        with urllib.request.urlopen(version_url, timeout=3) as response:
            if response.status != 200:
                raise RuntimeError(f"CDP endpoint returned HTTP {response.status}: {version_url}")
    except (urllib.error.URLError, TimeoutError) as exc:
        raise RuntimeError(
            "Cannot connect to Chrome CDP endpoint. Start Chrome first with:\n"
            f'"{DEFAULT_CHROME_EXE}" --remote-debugging-port=9222 '
            f'--user-data-dir="{Path(__file__).resolve().parent / "chrome-cdp-profile"}" '
            '--profile-directory="Default"\n'
            "Chrome 136+ blocks CDP on the default Chrome user data directory, "
            "so use a dedicated CDP profile and log in to JD once there.\n"
            f"Then run this script again. CDP URL: {cdp_url}"
        ) from exc


def connect_context(p, args: argparse.Namespace) -> Tuple[BrowserContext, Optional[object]]:
    if args.browser_mode == "cdp":
        ensure_cdp_available(args.cdp_url)
        log(f"Connect to existing Chrome through CDP: {args.cdp_url}")
        browser = p.chromium.connect_over_cdp(args.cdp_url)
        if not browser.contexts:
            raise RuntimeError("Connected to Chrome, but no browser context was found.")
        return browser.contexts[0], browser

    launch_options = build_browser_launch_options(args)
    context = p.chromium.launch_persistent_context(**launch_options)
    return context, None


def first_visible(locator: Locator, timeout: int = 3000) -> Optional[Locator]:
    count = locator.count()
    for index in range(count):
        item = locator.nth(index)
        try:
            item.wait_for(state="visible", timeout=timeout)
            return item
        except TimeoutError:
            continue
    return None


def close_popups(page: Page) -> None:
    selectors = [
        ".ui-dialog-close",
        ".J-close",
        ".close",
        f"button:has-text('{TEXT_GOT_IT}')",
        f"text={TEXT_GOT_IT}",
    ]
    for selector in selectors:
        try:
            candidate = page.locator(selector).first
            if candidate.count() and candidate.is_visible(timeout=800):
                candidate.click(timeout=1000)
        except Exception:
            pass


def wait_network_quiet(page: Page, timeout: int) -> None:
    try:
        page.wait_for_load_state("networkidle", timeout=timeout)
    except TimeoutError:
        log("Network is still active; continue with current DOM.")


def wait_for_manual_login(page: Page, seconds: int) -> None:
    if seconds <= 0:
        return
    log(f"Manual login window is open. Continue after {seconds} seconds.")
    deadline = time.time() + seconds
    while time.time() < deadline:
        remaining = int(deadline - time.time())
        print(f"\rcontinue in {remaining:02d}s", end="", flush=True)
        time.sleep(1)
    print()
    close_popups(page)


def open_home(page: Page, timeout: int) -> None:
    log(f"Open JD home: {JD_HOME}")
    page.goto(JD_HOME, wait_until="domcontentloaded", timeout=timeout)
    wait_network_quiet(page, timeout)
    close_popups(page)


def search_keyword(page: Page, keyword: str, timeout: int) -> None:
    search_box = page.locator(f"#key, input[name='keyword'], input[aria-label*='{TEXT_SEARCH}']").first
    search_box.wait_for(state="visible", timeout=timeout)
    search_box.fill(keyword)
    search_box.press("Enter")
    page.wait_for_load_state("domcontentloaded", timeout=timeout)
    page.wait_for_selector(PRODUCT_CARD_SELECTOR, timeout=timeout)
    log("Search result page loaded.")


def sort_by_sales(page: Page, timeout: int) -> None:
    log("Switch to sales sorting.")
    candidates = [
        f"[class*='sort-tag-inner']:has-text('{TEXT_SALES}')",
        f"[class*='sort-tag']:has-text('{TEXT_SALES}')",
        f"a:has-text('{TEXT_SALES}')",
        f"button:has-text('{TEXT_SALES}')",
        f"text={TEXT_SALES}",
        f"a.curr:has-text('{TEXT_SALES}')",
        f".f-sort a:has-text('{TEXT_SALES}')",
        f"#J_filter a:has-text('{TEXT_SALES}')",
    ]
    for selector in candidates:
        try:
            locator = page.locator(selector).first
            if locator.count() and locator.is_visible(timeout=1500):
                locator.click(timeout=timeout, force=True)
                page.wait_for_load_state("domcontentloaded", timeout=timeout)
                page.wait_for_timeout(2500)
                page.wait_for_selector(PRODUCT_CARD_SELECTOR, timeout=timeout)
                return
        except Exception:
            continue
    raise RuntimeError("Cannot find the sales sorting entry. JD page structure may have changed.")


def collect_products(page: Page, product_count: int, timeout: int) -> List[Dict[str, str]]:
    log(f"Collect top {product_count} product links.")
    page.wait_for_selector(PRODUCT_CARD_SELECTOR, timeout=timeout)
    page.mouse.wheel(0, 900)
    page.wait_for_timeout(1200)

    products: List[Dict[str, str]] = []
    items = page.locator(PRODUCT_CARD_SELECTOR)
    total = min(items.count(), product_count * 4)

    for index in range(total):
        item = items.nth(index)
        try:
            sku = item.get_attribute("data-sku", timeout=1200)
            href = None
            link = item.locator("a[href*='item.jd.com']").first
            if link.count():
                href = link.get_attribute("href", timeout=1200)
            if sku:
                url = build_product_url_from_card(item, sku)
            elif href:
                url = normalize_jd_url(href)
            else:
                continue
            if any(product["product_url"] == url for product in products):
                continue
            title = extract_product_card_title(item)
            log(f"Product candidate {len(products) + 1}: {title[:40]} -> {url}")
            products.append({"product_title": title, "product_url": url})
            if len(products) >= product_count:
                break
        except Exception:
            continue

    if len(products) < product_count:
        raise RuntimeError(f"Only collected {len(products)} products, expected {product_count}.")
    return products


def build_product_url_from_card(item: Locator, sku: str) -> str:
    try:
        card_html = item.evaluate("el => el.outerHTML")
        if TEXT_GLOBAL_BUY in card_html or "npcitem.jd.hk" in card_html or "pitem.jd.hk" in card_html:
            return f"https://npcitem.jd.hk/{sku}.html"
    except Exception:
        pass
    return f"https://item.jd.com/{sku}.html"


def extract_product_card_title(item: Locator) -> str:
    selectors = [
        "[class*='goods_title_container'] [title]",
        "span[title]",
        "[title]",
        "[class*='goods_title_container']",
        ".p-name em",
        ".p-name a",
        "a[href*='item.jd.com']",
    ]
    for selector in selectors:
        try:
            locator = item.locator(selector).first
            if not locator.count():
                continue
            title = clean_text(locator.get_attribute("title", timeout=1000) or "")
            if title:
                return title
            text = clean_text(locator.inner_text(timeout=1000))
            if text:
                return text
        except Exception:
            continue
    return "unknown product"


def get_product_title(page: Page, fallback: str, timeout: int) -> str:
    selectors = [
        ".sku-title-name",
        ".sku-title-text",
        ".sku-name",
        ".itemInfo-wrap .sku-name",
        "h1",
        "title",
    ]
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count():
                text = clean_text(locator.inner_text(timeout=3000))
                if text:
                    return text
        except Exception:
            continue
    return fallback


def open_reviews_tab(page: Page, timeout: int) -> None:
    log("Open product reviews.")
    page.mouse.wheel(0, 1800)
    page.wait_for_timeout(1000)
    selectors = [
        f"#comment-root .all-btn:has-text('{TEXT_ALL_REVIEWS}')",
        f".comment-root .all-btn:has-text('{TEXT_ALL_REVIEWS}')",
        f"[class*='all-btn']:has-text('{TEXT_ALL_REVIEWS}')",
        f"button:has-text('{TEXT_ALL_REVIEWS}')",
        f"text={TEXT_ALL_REVIEWS}",
        f"text={TEXT_BIG_REVIEWS}",
        f"#detail .tab-main li:has-text('{TEXT_REVIEWS_TAB}')",
        f"#detail a:has-text('{TEXT_REVIEWS_TAB}')",
        f"li:has-text('{TEXT_REVIEWS_TAB}')",
        f"a:has-text('{TEXT_REVIEWS_TAB}')",
    ]
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count():
                locator.scroll_into_view_if_needed(timeout=timeout)
                locator.click(timeout=timeout, force=True)
                page.wait_for_selector(REVIEW_CARD_SELECTOR, timeout=timeout)
                page.wait_for_timeout(2000)
                return
        except Exception:
            continue

    page.mouse.wheel(0, 2600)
    page.wait_for_selector(REVIEW_CARD_SELECTOR, timeout=timeout)


def parse_star(comment: Locator) -> int:
    try:
        star = comment.locator("[class*='star']").first
        class_name = star.get_attribute("class", timeout=1000) or ""
        match = re.search(r"star(?:-)?([1-5])", class_name)
        if match:
            return int(match.group(1))
    except Exception:
        pass

    try:
        star_img = comment.locator("img[alt='star']").first
        width_value = star_img.get_attribute("width", timeout=1000) or ""
        width = int(float(width_value)) if width_value else 0
        if width:
            return max(1, min(5, round(width / 76 * 5)))
    except Exception:
        pass

    text = ""
    try:
        text = comment.inner_text(timeout=1000)
    except Exception:
        pass
    match = re.search(rf"([1-5])\s*{TEXT_STAR}", text)
    if match:
        return int(match.group(1))
    if TEXT_BAD_REVIEW in text:
        return 1
    if TEXT_SUPER_PRAISE in text or TEXT_GOOD_REVIEW in text:
        return 5
    return 5


def parse_review_item(comment: Locator) -> Optional[Dict[str, object]]:
    user_selectors = [
        ".jdc-pc-rate-card-nick",
        ".comment-user .nickname",
        ".user-info",
        ".nickname",
        ".user-name",
        "[class*='user']",
    ]
    content_selectors = [
        ".jdc-pc-rate-card-main-desc",
        ".info.text-ellipsis-2",
        ".comment-con",
        ".comment-content",
        ".content",
        "p",
    ]

    user = ""
    content = ""
    for selector in user_selectors:
        try:
            value = clean_text(comment.locator(selector).first.inner_text(timeout=1200))
            if value:
                user = value
                break
        except Exception:
            continue

    for selector in content_selectors:
        try:
            value = clean_text(comment.locator(selector).first.inner_text(timeout=1200))
            if value and value != user:
                content = value
                break
        except Exception:
            continue

    if not content:
        try:
            content = clean_text(comment.inner_text(timeout=1200))
        except Exception:
            content = ""

    if not content:
        return None

    return {
        "user": user or TEXT_ANONYMOUS,
        "content": content,
        "stars": parse_star(comment),
    }


def collect_reviews(page: Page, review_count: int, timeout: int) -> List[Dict[str, object]]:
    reviews: List[Dict[str, object]] = []
    seen = set()

    for attempt in range(4):
        comments = page.locator(REVIEW_CARD_SELECTOR)
        count = comments.count()
        for index in range(count):
            item = parse_review_item(comments.nth(index))
            if not item:
                continue
            key = (item["user"], item["content"])
            if key in seen:
                continue
            seen.add(key)
            reviews.append(item)
            if len(reviews) >= review_count:
                return reviews

        scroll_reviews(page)
        page.wait_for_timeout(1200 + attempt * 500)

    return reviews[:review_count]


def scroll_reviews(page: Page) -> None:
    try:
        page.evaluate(
            """
            () => {
              const scroller =
                document.querySelector('[data-virtuoso-scroller="true"]') ||
                document.querySelector('.jdc-pc-rate-card')?.closest('[style*="overflow"]') ||
                document.scrollingElement;
              if (scroller) scroller.scrollTop = scroller.scrollTop + 900;
              window.scrollBy(0, 900);
            }
            """
        )
    except Exception:
        page.mouse.wheel(0, 900)


def scrape_product(context: BrowserContext, product: Dict[str, str], review_count: int, timeout: int) -> Dict[str, object]:
    page = context.new_page()
    try:
        log(f"Open product detail: {product['product_url']}")
        page.goto(product["product_url"], wait_until="domcontentloaded", timeout=timeout)
        wait_network_quiet(page, timeout)
        close_popups(page)
        title = get_product_title(page, product["product_title"], timeout)
        open_reviews_tab(page, timeout)
        reviews = collect_reviews(page, review_count, timeout)
        log(f"Collected {len(reviews)} reviews: {title[:40]}")
        return {
            "product_title": title,
            "product_url": page.url,
            "reviews": reviews,
        }
    finally:
        page.close()


def run(args: argparse.Namespace) -> List[Dict[str, object]]:
    if sync_playwright is None:
        raise RuntimeError(
            "Playwright is not installed. Run: pip install -r requirements.txt "
            "and python -m playwright install chromium"
        )

    with sync_playwright() as p:
        context, browser = connect_context(p, args)

        page = context.new_page()
        try:
            open_home(page, args.timeout)
            wait_for_manual_login(page, args.login_wait)
            search_keyword(page, args.keyword, args.timeout)
            sort_by_sales(page, args.timeout)
            products = collect_products(page, args.products, args.timeout)
            results = [
                scrape_product(context, product, args.reviews, args.timeout)
                for product in products
            ]
        finally:
            if args.browser_mode == "persistent":
                context.close()
            elif browser is not None:
                log("CDP run finished. Keep Chrome open; close it manually if needed.")
    return results


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Scrape JD milk powder product reviews with Playwright.")
    parser.add_argument("--keyword", default="\u5976\u7c89", help="Search keyword. Default: milk powder.")
    parser.add_argument("--products", type=int, default=2, help="Product count. Default: 2.")
    parser.add_argument("--reviews", type=int, default=10, help="Review count per product. Default: 10.")
    parser.add_argument("--output", default="result.json", help="Output JSON file. Default: result.json.")
    parser.add_argument("--timeout", type=int, default=30000, help="Playwright timeout in milliseconds.")
    parser.add_argument("--login-wait", type=int, default=45, help="Manual login wait seconds. Use 0 to skip.")
    parser.add_argument(
        "--browser-mode",
        default="cdp",
        choices=["cdp", "persistent"],
        help="Browser control mode. Default: cdp.",
    )
    parser.add_argument(
        "--cdp-url",
        default=DEFAULT_CDP_URL,
        help="Chrome DevTools Protocol URL. Default: http://127.0.0.1:9222.",
    )
    parser.add_argument(
        "--user-data-dir",
        default=None,
        help="Local Chrome/Edge user data directory. Auto-detected on Windows by default.",
    )
    parser.add_argument(
        "--browser-channel",
        default="chrome",
        choices=["auto", "chrome", "msedge", "chromium"],
        help="Browser channel. Default: chrome.",
    )
    parser.add_argument(
        "--browser-executable",
        default=DEFAULT_CHROME_EXE,
        help="Browser executable path. Default: local Google Chrome path.",
    )
    parser.add_argument(
        "--profile-directory",
        default="Default",
        help="Chrome/Edge profile directory under User Data. Default: Default.",
    )
    parser.add_argument("--headless", action="store_true", help="Run in headless mode.")
    parser.add_argument("--slow-mo", type=int, default=80, help="Slow motion milliseconds for visible runs.")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    output_path = Path(args.output)
    try:
        results = run(args)
        output_path.write_text(
            json.dumps(results, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        log(f"Done. Result saved to: {output_path.resolve()}")
        return 0
    except Exception as exc:
        log(f"Failed: {exc}")
        if not output_path.exists():
            output_path.write_text("[]\n", encoding="utf-8")
            log(f"Created empty result file for path check: {output_path.resolve()}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
