import time 
import json
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from bs4 import BeautifulSoup
from selenium.common.exceptions import TimeoutException
import re
from bs4 import NavigableString
from urllib3.exceptions import ReadTimeoutError
from datetime import datetime, timedelta
import os
import argparse
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException, JavascriptException
# --------------------------------------------------
# 经验级别映射
# --------------------------------------------------
EXPERIENCE_MAP = {
    "实习": 1,
    "初级": 2,
    "助理": 3,
    "中高级": 4,
    "总监/主管": 5,
    "高管人员": 6
}
# json_map = {}
pattern = re.compile(r'\d+\s*(?:个|個)?\s*(?:周|週|天|日|月|小时|小時|年)\s*前')
# 你想筛选的级别，比如 初级 + 助理
experience_needed = ["初级", "助理"]

JSON_PATH = "script_hk_finance_jobs.json"

def normalize_text(s: str) -> str:
    # Lowercase, collapse whitespace, strip, and normalize full-width spaces
    s = (s or "").replace("\u3000", " ")
    return re.sub(r"\s+", " ", s).strip().lower()

def make_key(title: str, company_name: str, location: str) -> str:
    return "|".join([
        normalize_text(title),
        normalize_text(company_name),
        normalize_text(location),
    ])

def load_existing_jobs(json_path: str):
    if not os.path.exists(json_path):
        print("未找到 JSON 文件，创建新的。")
        return [], set()
    try:
        with open(json_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if not isinstance(data, list):
                print("JSON 根结构不是列表，已重置为空列表。")
                return [], set()
            print(f"已加载 {len(data)} 条现有职位数据。")
            keys = {
                make_key(d.get("title", ""),
                         d.get("company_name", ""),
                         d.get("location", ""))
                for d in data if isinstance(d, dict)
            }
            return data, keys
    except (json.JSONDecodeError, OSError) as e:
        print(f"读取 JSON 出错: {e}，将从空数据开始。")
        return [], set()


def save_jobs(json_path: str, jobs: list[dict]):
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(jobs, f, ensure_ascii=False, indent=2)


def build_search_url(keyword: str, offset: int, exp_list: list[str]) -> str:
    """
    构建带 experience 过滤的 LinkedIn 搜索 URL。
      f_E 参数 中的数字通过 EXPERIE NCE_MAP 映射得到。
    """
    codes = [str(EXPERIENCE_MAP[exp]) for exp in exp_list if exp in EXPERIENCE_MAP]
    # 用 URL-encoded 逗号分隔 (%2C)
    exp_param = "%2C".join(codes)
    return (
        f"https://www.linkedin.com/jobs/search/"
        f"?keywords={keyword}"
        f"&f_E={exp_param}"
        f"&start={offset}"
    )


def wait_for_container(driver, css_selector, timeout=15):
    return WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, css_selector))
    )

def scroll_and_collect(driver,
                       container_sel: str,
                       list_ul_sel: str,
                       step: int = 400,
                       pause: float = 0.25,
                       settle_pause: float = 0.5,
                       max_no_growth: int = 7):
    """
    在指定滚动容器内平滑小步滚动并实时采集，
    如果 li 数量连续 max_no_growth 次没有变化则停止。
    返回: {path: title}
    """
    container = wait_for_container(driver, container_sel, timeout=15)

    try:
        driver.execute_script("arguments[0].focus();", container)
    except Exception:
        pass

    seen = {}
    last_count = 0
    no_growth = 0

    while no_growth < max_no_growth:
        # 采集当前可见职位
        try:
            links = container.find_elements(By.CSS_SELECTOR, "a[href^='/jobs/view']")
        except StaleElementReferenceException:
            time.sleep(pause)
            continue

        for a in links:
            try:
                href = a.get_attribute("href") or ""
                if not href:
                    continue
                path = href.split("?")[0]
                strongs = a.find_elements(By.TAG_NAME, "strong")
                title = (strongs[0].text if strongs else a.text).strip()
                if path and title:
                    seen[path] = title
            except StaleElementReferenceException:
                continue

        # 滚动一点
        try:
            driver.execute_script(
                "arguments[0].scrollTop = Math.min(arguments[0].scrollTop + arguments[1], arguments[0].scrollHeight);",
                container, step
            )
        except (StaleElementReferenceException, JavascriptException):
            pass

        time.sleep(settle_pause)

        # 检查 li 数量
        try:
            li_count = len(container.find_elements(By.CSS_SELECTOR, f"{list_ul_sel} > li"))
        except StaleElementReferenceException:
            li_count = last_count

        if li_count > last_count:
            last_count = li_count
            no_growth = 0
        else:
            no_growth += 1

    print(f"滚动完成：列表 li 数 {last_count}，已收集职位 {len(seen)}")
    return seen


def collect_job_paths(driver, keyword, start_page=0, end_page=None, max_pages=None, exp_list=None):
    exp_list = exp_list or []

    # 计算结束页
    if end_page is None:
        if max_pages is None:
            max_pages = 1
        end_page = start_page + max_pages - 1
    if start_page < 0:
        start_page = 0
    if end_page < start_page:
        end_page = start_page

    job_index = {}  # {path: title}

    for page_index in range(start_page, end_page + 1):
        offset = page_index * 25
        url = build_search_url(keyword, offset, exp_list)
        print(f"加载第 {page_index+1} 页: {url}")

        driver.get(url)
        time.sleep(3)

        try:
            container_sel = ".IwpeeIRcSlEXWwTclyiDQNxTjLCVZciIo"
            list_ul_sel   = "ul.nCeEmjyITZIWOfWganYaBNgtRamiLriko"

            seen_jobs = scroll_and_collect(
                driver,
                container_sel=".IwpeeIRcSlEXWwTclyiDQNxTjLCVZciIo",   # 滚动条容器
                list_ul_sel="ul.nCeEmjyITZIWOfWganYaBNgtRamiLriko",   # 列表 ul
                step=400,
                pause=0.25,
                settle_pause=0.5,
                max_no_growth=7
            )


            # 本页新增数量计算
            before_count = len(job_index)
            job_index.update(seen_jobs)
            after_count = len(job_index)
            print(f"本页新增职位数: {after_count - before_count}")
            print(f"累计去重职位: {after_count}")

        except TimeoutException:
            print("  → 滚动容器未出现，改用整页解析")
            before_count = len(job_index)

            soup = BeautifulSoup(driver.page_source, "html.parser")
            for a in soup.find_all("a", href=lambda h: h and h.startswith("/jobs/view")):
                path = a["href"].split("?")[0]
                strong_tag = a.find("strong")
                title = strong_tag.get_text(strip=True) if strong_tag else a.get_text(strip=True)
                if path and title:
                    job_index[path] = title

            after_count = len(job_index)
            print(f"本页新增职位数: {after_count - before_count}")
            print(f"累计去重职位: {after_count}")

    # 转换为列表形式
    return [{"path": p, "title": t} for p, t in job_index.items()]


def format_posting_date_relative(posting_date: str) -> str:
    """Convert relative date string like '3 周前' into 'YYYY/M' based on actual date math."""
    now = datetime.now()
    m = re.search(r'(\d+)\s*(?:个|個)?\s*(周|週|天|日|月|小时|小時|年)', posting_date)
    if not m:
        return posting_date

    num = int(m.group(1))
    unit = m.group(2)

    # Default: no change
    target_date = now

    if unit in ("小时", "小時"):
        target_date = now - timedelta(hours=num)
    elif unit in ("天", "日"):
        target_date = now - timedelta(days=num)
    elif unit in ("周", "週"):
        target_date = now - timedelta(weeks=num)
    elif unit == "月":
        # manual month subtraction
        y, mo = now.year, now.month - num
        while mo <= 0:
            mo += 12
            y -= 1
        target_date = target_date.replace(year=y, month=mo)
    elif unit == "年":
        target_date = target_date.replace(year=now.year - num)

    return f"{target_date.year}/{target_date.month}"

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException, StaleElementReferenceException

def wait_best_effort(driver,
                     essential_selectors: list[tuple[str, str, int]],
                     optional_selectors: list[tuple[str, str, int]] = None,
                     total_timeout: float = 12.0,
                     min_desc_targets=(80, 40, 10),
                     poll: float = 0.25,
                     refresh_once: bool = True):
    """
    Best-effort wait:
      - Ensures essentials exist.
      - Tries descending content-length targets; never raises.
      - Collects counts for optional selectors but doesn't block on them.

    Returns: (ready: bool, snapshot: dict)
    """
    end = time.time() + total_timeout
    optional_selectors = optional_selectors or []
    snapshot = {}
    did_refresh = False

    # Helper: count elements
    def count(by, sel):
        try:
            return len(driver.find_elements(by, sel))
        except StaleElementReferenceException:
            return 0

    # Pre-wait for essential presence (not content) quickly
    for by, sel, min_count in essential_selectors:
        try:
            WebDriverWait(driver, min(total_timeout, 4)).until(
                lambda d, b=by, s=sel, m=min_count: len(d.find_elements(b, s)) >= m
            )
        except TimeoutException:
            # Not present; keep going best-effort
            snapshot[sel] = count(by, sel)

    # Try descending description length targets
    for target in min_desc_targets:
        while time.time() < end:
            all_essentials = True
            for by, sel, min_count in essential_selectors:
                c = count(by, sel)
                snapshot[sel] = c
                if c < min_count:
                    all_essentials = False

            # Optional counts (non-blocking)
            for by, sel, _ in optional_selectors:
                snapshot[sel] = count(by, sel)

            # Check description content length if container exists
            desc_ok = False
            try:
                jd = driver.find_elements(By.CSS_SELECTOR, "#job-details")
                if jd:
                    desc_ok = len(jd[0].text.strip()) >= target
            except StaleElementReferenceException:
                desc_ok = False

            if all_essentials and desc_ok:
                return True, snapshot

            # One-time refresh if stalled and container text is tiny
            if refresh_once and not did_refresh and jd and not desc_ok and (end - time.time()) > 4:
                did_refresh = True
                try:
                    driver.refresh()
                except Exception:
                    pass
                # brief settle
                time.sleep(0.8)

            time.sleep(poll)

    # Timed out → best-effort: return whatever we saw, don't raise
    return False, snapshot

def scrape_job_details(driver, jobs_meta, existing_keys: set[str]):
    results = []
    total = len(jobs_meta)
    driver.set_page_load_timeout(15)
    count = 0
    restart_driver_times = 25

    # selectors you asked to wait for
    ESSENTIAL = [
    (By.CSS_SELECTOR, "#job-details", 1),
    (By.CSS_SELECTOR, "#job-details .mt4", 1),
    ]
    OPTIONAL = [
        (By.CSS_SELECTOR, "div.job-details-jobs-unified-top-card__tertiary-description-container", 1),
        (By.CSS_SELECTOR, "span.tvm__text.tvm__text--positive", 1),
        (By.CSS_SELECTOR, "span.tvm__text.tvm__text--low-emphasis", 1),
    ]

    for idx, job in enumerate(jobs_meta, start=1):
        count += 1
        url   = job["path"]
        title = job["title"]
        print(f"[{idx}/{total}] Visit {url}")

        if count % restart_driver_times == 0:
            print("Restarting browser to avoid memory leaks")
            driver.quit()
            driver = init_driver(headless=False)
            driver.get("https://www.linkedin.com/login")
            print("Please log in; resuming in 30s…")
            time.sleep(50)

        driver.get(url)
        ready, snap = wait_best_effort(
            driver,
            essential_selectors=ESSENTIAL,
            optional_selectors=OPTIONAL,
            total_timeout=12.0,
            min_desc_targets=(80, 40, 10),  # relax if slow/short
            poll=0.25,
            refresh_once=True
        )

        if not ready:
            print("  → Proceeding with partial page (best-effort). Snapshot:", snap)
        # No continue here: we always parse whatever is present

        # Now parse safely
        soup = BeautifulSoup(driver.page_source, "html.parser")

        # location (top card)
        top_card = soup.find("div", class_="job-details-jobs-unified-top-card__tertiary-description-container")
        loc_parent = top_card.find("span", attrs={"dir": "ltr"}) if top_card else None
        location = ""
        if loc_parent:
            first_span = loc_parent.find("span")
            if first_span:
                location = first_span.get_text(strip=True)

        # posting date
        scope = loc_parent or soup
        posting_date = ""
        positive_span = scope.find("span", class_="tvm__text tvm__text--positive")
        if positive_span:
            pos_text = positive_span.get_text(" ", strip=True)
            if pattern.search(pos_text):
                strong_tags = positive_span.find_all("strong")
                posting_date = " ".join(
                    st.get_text(" ", strip=True) for st in strong_tags if st.get_text(strip=True)
                ) or pos_text

        if not posting_date:
            for sp in scope.find_all("span", class_="tvm__text tvm__text--low-emphasis"):
                text = sp.get_text(" ", strip=True)
                m = pattern.search(text)
                if m:
                    posting_date = m.group(0)
                    break

        formatted_date = format_posting_date_relative(posting_date)

        # company
        company_tag = soup.find(
            "a",
            attrs={"data-test-app-aware-link": True, "tabindex": "0", "target": "_self"},
            href=lambda h: h and "/company/" in h
        )
        company_name = company_tag.get_text(strip=True) if company_tag else ""
        company_url  = company_tag["href"] if company_tag else ""

        # description
        job_details_div = soup.find("div", id="job-details")
        if job_details_div:
            mt4_blocks = job_details_div.find_all("div", class_="mt4")
            blocks = mt4_blocks if mt4_blocks else [job_details_div]
            parts = [blk.get_text("\n", strip=True) for blk in blocks]
            description = "\n\n".join(p for p in parts if p)
            description = re.sub(r"^(职位简介|Job\s*Description)\s*\n+", "", description, flags=re.I)
        else:
            description = ""

        print(f"Description length: {len(description)} chars")

        key = make_key(title, company_name, location)
        if key in existing_keys:
            print(f"  → Skip duplicate: {title} - {company_name} - {location}")
            continue

        results.append({
            "url":           url,
            "title":         title,
            "company_name":  company_name,
            "company_url":   company_url,
            "location":      location,
            "posting_date":  formatted_date,
            "description":   description
        })
        existing_keys.add(key)
        with open(JSON_PATH, "r", encoding="utf-8") as f:
            try:
                all_data = json.load(f)
            except json.JSONDecodeError:
                all_data = []
        all_data.append(results[-1])
        with open(JSON_PATH, "w", encoding="utf-8") as f:
            json.dump(all_data, f, ensure_ascii=False, indent=2)
        print(f"length of json file: {len(all_data)}")
        time.sleep(0.3)

    return results

def init_driver(headless=False, page_load_strategy="eager", driver_path=None):
    """
    page_load_strategy:
      - "normal": wait for full load (most fragile)
      - "eager":  wait until DOMContentLoaded (recommended)
      - "none":   do not wait; you must do explicit waits yourself
    """
    opts = Options()
    # Headless handling
    if headless:
        opts.add_argument("--headless=new")
    # Stability flags
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-gpu")
    # opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--dns-prefetch-disable")
    # Mild stealth
    opts.add_experimental_option("excludeSwitches", ["enable-automation"])
    opts.add_experimental_option("useAutomationExtension", False)
    opts.add_argument("--disable-blink-features=AutomationControlled")

    # Page load strategy
    opts.page_load_strategy = page_load_strategy  # "eager" or "none" recommended

    service = Service(driver_path) if driver_path else Service()
    driver = webdriver.Chrome(service=service, options=opts)

    # Global timeouts
    driver.set_page_load_timeout(15)   # hard cap for navigations
    driver.set_script_timeout(15)      # guard long-running scripts
    return driver

def parse_args():
    parser = argparse.ArgumentParser(description="LinkedIn job scraper")
    parser.add_argument("-k", "--keyword", default="finance", help="搜索关键词（默认：finance）")
    # 可选：保留 max_pages 做兼容；如果提供了 end_page 则忽略 max_pages
    parser.add_argument("-p", "--max-pages", dest="max_pages", type=int, default=2,
                        help="抓取页数（默认：2）。当提供 --end-page 时将被忽略。")
    parser.add_argument("-s", "--start-page", dest="start_page", type=int, default=0,
                        help="起始页（0 为第 1 页，默认：0）")
    parser.add_argument("-e", "--end-page", dest="end_page", type=int, default=None,
                        help="结束页（包含式）。不提供时按 --max-pages 计算。")
    return parser.parse_args()

def main():
    # 1) Parse user input
    args = parse_args()

    # 2) Load existing JSON and keys
    existing_jobs, existing_keys = load_existing_jobs(JSON_PATH)

    driver = init_driver(headless=False)
    try:
        driver.get("https://www.linkedin.com/login")
        print("请登录，20 秒后继续…")
        time.sleep(50)

        jobs_meta = collect_job_paths(
            driver,
            keyword=args.keyword,
            start_page=args.start_page,
            end_page=args.end_page,     # 若提供则使用
            max_pages=args.max_pages,   # 若未提供 end_page 则用它推导
            exp_list=experience_needed
        )

        # 3) Scrape new jobs while skipping existing ones
        new_jobs = scrape_job_details(driver, jobs_meta, existing_keys)

        # 4) Merge and save
        merged = existing_jobs + new_jobs
        save_jobs(JSON_PATH, merged)
        print(f"✅ 新增 {len(new_jobs)} 条，合计 {len(merged)} 条，已写入 {JSON_PATH}")

    finally:
        driver.quit()



if __name__ == "__main__":
    main()
