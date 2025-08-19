import argparse
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, WebDriverException
import urllib.parse
import time
import json
import os
import tempfile

json_file = "liepin_job_details.json"

def parse_arguments():
    parser = argparse.ArgumentParser(description="Scrape Liepin job list and details")
    parser.add_argument("-k", "--keyword", required=True, help="Search keyword")
    parser.add_argument("--start-page", type=int, required=True, help="Start page number (1-based)")
    parser.add_argument("--end-page", type=int, required=True, help="End page number (1-based, inclusive)")
    parser.add_argument("--driver-path", default=None, help="Optional ChromeDriver path")
    parser.add_argument("--headless", action="store_true", help="Run headless")
    parser.add_argument("--retries", type=int, default=1, help="Retries per URL on timeout")
    return parser.parse_args()


def init_driver(headless=False, page_load_strategy="eager", driver_path=None):
    opts = Options()
    if headless:
        opts.add_argument("--headless=new")
    opts.add_argument("--disable-extensions")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--window-size=1280,1600")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.page_load_strategy = page_load_strategy

    service = Service(driver_path) if driver_path else Service()
    driver = webdriver.Chrome(service=service, options=opts)
    driver.set_page_load_timeout(15)
    driver.set_script_timeout(15)
    return driver


def restart_driver(old_driver, headless, driver_path, page_load_strategy="eager", cool_down=0.6):
    try:
        old_driver.quit()
    except Exception:
        pass
    time.sleep(cool_down)
    return init_driver(headless=headless, page_load_strategy=page_load_strategy, driver_path=driver_path)


def wait_for_job_cards(driver, timeout=15):
    selector = 'a[data-nick="job-detail-job-info"]'
    WebDriverWait(driver, timeout).until(
        EC.presence_of_element_located((By.CSS_SELECTOR, selector))
    )


def smooth_scroll_to_bottom(driver, step_px=350, frame_delay=0.018, idle_wait=0.6, stable_needed=3, max_steps=20000):
    js_get_height = "return Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);"
    js_get_scroll = "return window.scrollY || document.documentElement.scrollTop;"
    js_is_bottom = """
        return (window.innerHeight + (window.scrollY || document.documentElement.scrollTop)) 
               >= Math.max(document.body.scrollHeight, document.documentElement.scrollHeight) - 2;
    """
    last_height = driver.execute_script(js_get_height)
    stable = 0
    steps = 0
    while True:
        current_y = driver.execute_script(js_get_scroll)
        target_y = current_y + step_px
        driver.execute_script("window.scrollTo(0, arguments[0]);", target_y)
        time.sleep(frame_delay)
        steps += 1
        if steps >= max_steps:
            break
        at_bottom = driver.execute_script(js_is_bottom)
        if not at_bottom:
            continue
        time.sleep(idle_wait)
        new_height = driver.execute_script(js_get_height)
        if new_height > last_height:
            last_height = new_height
            stable = 0
            continue
        stable += 1
        if stable >= stable_needed:
            break


def collect_links_from_current_page(driver):
    anchors = driver.find_elements(By.CSS_SELECTOR, 'a[data-nick="job-detail-job-info"]')
    links = []
    seen = set()
    for a in anchors:
        href = (a.get_attribute("href") or "").strip()
        print(f"[Debug] Found link: {href}")
        if href and href not in seen:
            seen.add(href)
            links.append(href)
    return links

def extract_detail_once(driver, url):
    driver.get(url)
    
    # Wait for the core job box to appear
    WebDriverWait(driver, 10).until(
        EC.presence_of_element_located(
            (By.CSS_SELECTOR, 'div.job-apply-content div.name-box')
        )
    )

    name_box = driver.find_element(By.CSS_SELECTOR, 'div.job-apply-content div.name-box')
    job_properties_box = driver.find_element(By.CSS_SELECTOR, 'div.job-apply-content div.job-properties')
    
    # Job title
    try:
        title = name_box.find_element(By.CSS_SELECTOR, '.job-title').text.strip()
    except Exception:
        title = ""

    # Salary
    try:
        salary = name_box.find_element(By.CSS_SELECTOR, '.salary').text.strip()
    except Exception:
        salary = ""

    # Location = first <span> inside .job-properties
    try:
        location = job_properties_box.find_element(By.CSS_SELECTOR, 'span').text.strip()
    except Exception:
        location = ""

    # Job description (wait a bit longer in case it’s loaded later)
    try:
        job_description_elem = WebDriverWait(driver, 10).until(
            EC.presence_of_element_located((By.CSS_SELECTOR, 'dd[data-selector="job-intro-content"]'))
        )
        job_description = job_description_elem.text.strip()
    except Exception:
        job_description = ""

     # company_name
    company_name = ""
    spans = driver.find_elements(By.CSS_SELECTOR, 'div.title-box span')
    for span in spans:
        try:
            a = span.find_element(By.TAG_NAME, 'a')
            company_name = a.text.strip().lstrip('·').strip()
            if company_name:
                break
        except:
            continue
    return {
        "title": title,
        "salary": salary,
        "location": location,
        "url": url, 
        "job_description": job_description,
        "company_name": company_name
    }


def build_list_page_url(encoded_kw, current_page_param):
    return (
        "https://www.liepin.com/zhaopin/"
        f"?city=410&dq=410&pubTime=&currentPage={current_page_param}&pageSize=40"
        f"&key={encoded_kw}"
        "&suggestTag=&workYearCode=0$1&compId=&compName=&compTag=&industry="
        "&salaryCode=&jobKind=&compScale=&compKind=&compStage=&eduLevel="
        "&otherCity=&ckId=m4bbnuek4ycget9u8osomgnp25yg6gmb&scene=input"
        "&skId=wsut94ukabu9uanvdmp7ht9ahvgy5kva"
        "&fkId=m4bbnuek4ycget9u8osomgnp25yg6gmb&sfrom=search_job_pc&suggestId="
    )


def get_list_page_with_retries(driver, url, headless, wait_timeout=15):
    try:
        driver.get(url)
        wait_for_job_cards(driver, timeout=wait_timeout)
        smooth_scroll_to_bottom(driver)
        return driver, True
    except (TimeoutException, WebDriverException) as e:
        print(f"[Warn] List page load failed. Restarting driver...")
        driver = restart_driver(
            driver,
            headless=headless,
            cool_down=0.6
        )
    return driver, False


def get_detail_with_retries(driver, job_url, headless, driver_path, retries=1):
    attempt = 0
    while attempt < retries:
        try:
            data = extract_detail_once(driver, job_url)
            print(f"[Info] Fetched details for {job_url}")
            return driver, data, True
        except (TimeoutException, WebDriverException) as e:
            attempt += 1
            print(f"[Warn] Detail fetch failed for {job_url} (attempt {attempt}/{retries}): {e}. Restarting driver...")
            driver = restart_driver(
                driver,
                headless=headless,
                driver_path=driver_path,
                page_load_strategy="eager",
                cool_down=0.6
            )
    # Give up after retries, but keep the URL in the output
    return driver, {"title": "", "salary": "", "url": job_url}, False

def save_json(results, json_file):
    """
    Atomically write results to json_file.
    Prevents partial writes if the process is interrupted.
    """
    os.makedirs(os.path.dirname(json_file) or ".", exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix="jobs_", suffix=".tmp", dir=os.path.dirname(json_file) or ".")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, json_file)  # atomic on most OSes (Windows/POSIX)
        print(f"Saved {len(results)} job details to {json_file}")
    except Exception as e:
        # Clean up temp file on failure
        try:
            os.remove(tmp_path)
        except Exception:
            pass
        print(f"[Error] Failed to save JSON: {e}")

def main():
    args = parse_arguments()
    encoded_kw = urllib.parse.quote(args.keyword)

    # --- Load existing results & build a duplicate set ---
    existing_results = []
    seen_triplets = set()
    if os.path.exists(json_file):
        with open(json_file, "r", encoding="utf-8") as f:
            try:
                existing_results = json.load(f)
                for r in existing_results:
                    triplet = (r.get("title", "").strip(),
                               r.get("company_name", "").strip(),
                               r.get("location", "").strip())
                    seen_triplets.add(triplet)
            except json.JSONDecodeError:
                pass

    # --- Phase 1: collect links ---
    driver = init_driver(headless=args.headless, driver_path=args.driver_path)
    all_links = []
    seen_links = set()

    try:
        for page_num in range(args.start_page, args.end_page + 1):
            current_page_param = page_num - 1
            url = build_list_page_url(encoded_kw, current_page_param)
            print(f"\n=== Collecting links from page {page_num} ===")
            driver, ok = get_list_page_with_retries(
                driver, url, headless=args.headless
            )
            if not ok:
                print(f"[Error] Skipping page {page_num}")
                continue

            links = collect_links_from_current_page(driver)
            new_links = [l for l in links if l not in seen_links]
            seen_links.update(new_links)
            all_links.extend(new_links)
            print(f"Found {len(links)} on page {page_num} | New: {len(new_links)} | Total: {len(all_links)}")
    finally:
        try: driver.quit()
        except: pass

    if not all_links:
        print("No links collected. Exiting.")
        return

    # --- Phase 2: scrape details, skipping duplicates ---
    results = existing_results[:]  # start with whatever we loaded
    processed = 0
    total = len(all_links)

    driver = init_driver(headless=args.headless, driver_path=args.driver_path)
    try:
        for job_url in all_links:
            driver, detail, ok = get_detail_with_retries(
                driver, job_url,
                headless=args.headless,
                driver_path=args.driver_path,
                retries=args.retries
            )
            if not ok:
                print(f"[Error] Failed to fetch: {job_url}")
                continue

            triplet = (
                detail.get("title", "").strip(),
                detail.get("company_name", "").strip(),
                detail.get("location", "").strip()
            )
            if triplet in seen_triplets:
                print(f"[Skip] Duplicate job: {triplet}")
                continue

            seen_triplets.add(triplet)
            results.append(detail)
            processed += 1

            # Save every 15 processed URLs
            if processed % 15 == 0:
                save_json(results, json_file)

            # Routine restart every 15 jobs (skip after the final job)
            if processed % 15 == 0 and processed < total:
                print(f"[Info] Processed {processed}/{total}, restarting driver...")
                driver = restart_driver(
                    driver,
                    headless=args.headless,
                    driver_path=args.driver_path,
                    page_load_strategy="eager",
                    cool_down=0.6
                )
    finally:
        try:
            driver.quit()
        except Exception:
            pass

    # Final save at the end
    save_json(results, json_file)
    


if __name__ == "__main__":
    main()
