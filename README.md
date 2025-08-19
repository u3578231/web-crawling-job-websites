# web-crawling-job-websites
web crawling of liepin, linkedin available

# Linkedin:

1. Linkedin scrape available with chromedriver.
2. The script has to log in everytime to avoid memory issues in chrome.
3. Beware of Linkedin account being suspended.
4. please use the collowing command
   <pre>python liepin_crawler.py -k {keyword} -s {page} -e {page}</pre>

# Liepin crawler

1. Liepin crawler is much faster than Linkedin crawler. This crawler applies to 应届生 and 实习生 jobs only.
2. This crawler does not have log in issues, thus, accounts won't be suspended.
3. please use the collowing command
   <pre>python liepin_crawler.py -k {keyword} --start_page {page} --end_page {page}</pre>

   
   
