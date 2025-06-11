import requests
import time
import concurrent.futures
import urllib3
from bs4 import BeautifulSoup
import re
import json # For parsing JSON responses from httpbin

# Suppress InsecureRequestWarning from urllib3
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# --- Constants ---
DEFAULT_CHECK_URL = "http://httpbin.org/ip"
HEADERS_CHECK_URL = "http://httpbin.org/headers" # For checking anonymity
DEFAULT_CHECK_TIMEOUT = 10  # Increased slightly for two requests if needed, or keep per request
MAX_CONCURRENT_CHECKS = 15 # Reduced slightly due to more intensive checks
OUTPUT_FILENAME = "working_proxies.txt"
REQUEST_TIMEOUT = 15
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"

# Global variable to store real IP, fetched once
REAL_IP = None

def get_real_ip():
    """Fetches the real IP address of the machine running the script."""
    global REAL_IP
    if REAL_IP is None:
        try:
            print("Fetching your real IP address...")
            # Attempt to get IP without using any proxy
            response = requests.get(DEFAULT_CHECK_URL, timeout=REQUEST_TIMEOUT, headers={'User-Agent': USER_AGENT})
            response.raise_for_status()
            REAL_IP = response.json().get("origin")
            if REAL_IP:
                print(f"Real IP detected: {REAL_IP}")
            else:
                print("Could not detect real IP. Anonymity checks might be affected.")
                REAL_IP = "UNKNOWN" # Set to a known string if undetected
        except requests.exceptions.RequestException as e:
            print(f"Error fetching real IP: {e}. Anonymity checks might be affected.")
            REAL_IP = "UNKNOWN"
        except json.JSONDecodeError:
            print(f"Error decoding JSON from real IP check. Anonymity checks might be affected.")
            REAL_IP = "UNKNOWN"
    return REAL_IP

# --- Proxy Fetching Functions ---
def fetch_proxyscrape(protocol='http'):
    v3_url = f"https://api.proxyscrape.com/v3/free-proxy-list/get?request=displayproxies&protocol={protocol}"
    print(f"Fetching proxies from ProxyScrape: {v3_url}")
    try:
        response = requests.get(v3_url, timeout=REQUEST_TIMEOUT, headers={'User-Agent': USER_AGENT})
        response.raise_for_status()
        proxies = []
        for line in response.text.splitlines():
            line = line.strip()
            if re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d+$", line):
                proxies.append(line)
        return proxies
    except Exception as e:
        print(f"Error fetching from ProxyScrape: {e}")
        return []

def fetch_sslproxies_org():
    url_sslproxies = "https://www.sslproxies.org/"
    print(f"Fetching proxies from SSLProxies (sslproxies.org): {url_sslproxies}")
    proxies = []
    try:
        response = requests.get(url_sslproxies, timeout=REQUEST_TIMEOUT, headers={'User-Agent': USER_AGENT})
        response.raise_for_status()
        soup = BeautifulSoup(response.content, 'html.parser')
        proxy_table = soup.find("table", id="proxylisttable")
        if not proxy_table: # Fallback if id not found
            proxy_table = soup.find("table", class_="table")

        if proxy_table:
            tbody = proxy_table.find("tbody")
            rows_container = tbody if tbody else proxy_table # Handle tables with or without explicit tbody
            for row in rows_container.find_all("tr"):
                cols = row.find_all("td")
                if len(cols) >= 2:
                    ip = cols[0].text.strip()
                    port = cols[1].text.strip()
                    if re.match(r"^\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}$", ip) and port.isdigit():
                        proxies.append(f"{ip}:{port}")
        else:
            print(f"Could not find proxy table on {url_sslproxies}, trying regex fallback.")
            raw_text = soup.get_text()
            found_ips = re.findall(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}:\d+", raw_text)
            if found_ips:
                proxies.extend(found_ips)
                print(f"Found {len(found_ips)} proxies via regex fallback.")
        return list(set(proxies))
    except Exception as e:
        print(f"Error fetching/parsing {url_sslproxies}: {e}")
        return []

# --- Proxy Checking Function (Enhanced) ---
def check_proxy(proxy_address, target_url=DEFAULT_CHECK_URL, headers_url=HEADERS_CHECK_URL, timeout=DEFAULT_CHECK_TIMEOUT):
    proxies_dict = {"http": f"http://{proxy_address}", "https": f"https://{proxy_address}"}
    anonymity = "Unknown"
    start_time = time.time()

    try:
        # 1. Check connectivity and get proxy's apparent IP
        response_ip_check = requests.get(target_url, proxies=proxies_dict, timeout=timeout, verify=False, headers={'User-Agent': USER_AGENT})
        response_ip_check.raise_for_status()
        proxy_apparent_ip = response_ip_check.json().get("origin")
        end_time = time.time()
        response_time = end_time - start_time

        if not proxy_apparent_ip:
             return proxy_address, False, None, "Error", "Failed to get apparent IP"

        # 2. Check headers for anonymity clues
        real_ip_global = REAL_IP

        if real_ip_global == "UNKNOWN": # If real IP couldn't be fetched
            anonymity = "Unknown (Real IP Undetected)"
        elif proxy_apparent_ip == real_ip_global:
            anonymity = "Transparent"
        else: # Apparent IP is different from Real IP, proceed to check headers
            try:
                response_headers = requests.get(headers_url, proxies=proxies_dict, timeout=timeout, verify=False, headers={'User-Agent': USER_AGENT})
                response_headers.raise_for_status()
                headers_from_proxy = response_headers.json().get("headers", {})
                headers_lower = {k.lower(): v for k,v in headers_from_proxy.items()}

                # Common headers that might indicate a proxy or reveal original IP
                proxy_revealing_headers = ["x-forwarded-for", "x-real-ip", "via"]
                # Headers that just indicate a proxy is used but don't necessarily reveal original IP
                general_proxy_headers = ["proxy-connection", "xroxy-connection", "forwarded", "x-proxy-id", "mt-proxy-id", "proxy-agent"]

                found_revealing_header = False
                for p_header_key in proxy_revealing_headers:
                    if p_header_key in headers_lower:
                        # If X-Forwarded-For (or similar) shows the real IP
                        if real_ip_global in headers_lower[p_header_key]:
                            anonymity = "Transparent (Reveals IP in specific header)"
                            found_revealing_header = True
                            break
                        else: # Header present but doesn't show real IP (might show other IPs in chain)
                            anonymity = "Anonymous" # At least anonymous
                            found_revealing_header = True # Mark as having found a revealing header anyway for logic simplicity
                            break

                if not found_revealing_header: # If no explicitly revealing headers found
                    found_general_proxy_header = False
                    for p_header_key in general_proxy_headers:
                        if p_header_key in headers_lower:
                            anonymity = "Anonymous" # Standard anonymous if other proxy headers are present
                            found_general_proxy_header = True
                            break
                    if not found_general_proxy_header: # No common proxy headers found, and IP is different
                         anonymity = "Elite" # Considered Elite if IP is masked and no proxy headers detected

            except requests.exceptions.RequestException:
                anonymity = "Anonymous (Headers Check Failed)"
            except json.JSONDecodeError:
                anonymity = "Anonymous (Headers JSON Error)"

        return proxy_address, True, response_time, anonymity, None

    except requests.exceptions.Timeout: return proxy_address, False, None, "N/A", "Timeout"
    except requests.exceptions.ProxyError: return proxy_address, False, None, "N/A", "ProxyError"
    except requests.exceptions.RequestException: return proxy_address, False, None, "N/A", "RequestException (IP Check)"
    except json.JSONDecodeError: return proxy_address, False, None, "N/A", "IPCheckJSONError"
    except Exception as e: return proxy_address, False, None, "N/A", f"UnexpectedError: {str(e)[:50]}"

# --- Main Execution Block ---
if __name__ == '__main__':
    print("Starting Proxy Harvester...")
    get_real_ip()
    all_scraped_proxies = []

    print("\nFetching HTTP proxies from ProxyScrape...")
    proxyscrape_list = fetch_proxyscrape(protocol='http')
    if proxyscrape_list: all_scraped_proxies.extend(proxyscrape_list)

    print("\nFetching HTTP proxies from SSLProxies.org...")
    sslproxies_list = fetch_sslproxies_org()
    if sslproxies_list: all_scraped_proxies.extend(sslproxies_list)

    if not all_scraped_proxies:
        print("No proxies fetched. Exiting.")
    else:
        print(f"\nTotal proxies (before deduplication): {len(all_scraped_proxies)}")
        unique_proxies = sorted(list(set(all_scraped_proxies)))
        print(f"Unique proxies to check: {len(unique_proxies)}")

        limit_checks = 50
        proxies_to_check = unique_proxies
        if limit_checks > 0 and len(unique_proxies) > limit_checks:
             proxies_to_check = unique_proxies[:limit_checks]

        if limit_checks > 0 : print(f"Limiting checks to {len(proxies_to_check)} proxies for this run.")

        print(f"\nChecking {len(proxies_to_check)} proxies (max workers: {MAX_CONCURRENT_CHECKS})...")
        working_proxies_details = []

        with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_CONCURRENT_CHECKS) as executor:
            future_to_proxy = {executor.submit(check_proxy, p): p for p in proxies_to_check}
            checked_count = 0
            for future in concurrent.futures.as_completed(future_to_proxy):
                proxy = future_to_proxy[future]
                try:
                    p_addr, is_ok, r_t, anon, err_msg = future.result()
                    if is_ok:
                        working_proxies_details.append((p_addr, r_t, anon))
                    # else:
                        # print(f"Failed: {p_addr} Error: {err_msg} Anonymity: {anon}") # For debugging
                except Exception as exc:
                    print(f"Exception for proxy {proxy} in main loop: {exc}") # Should be rare

                checked_count +=1
                update_interval = max(1, len(proxies_to_check) // 10) # Progress update ~10%
                if checked_count % update_interval == 0 or checked_count == len(proxies_to_check):
                    print(f"  Progress: {checked_count}/{len(proxies_to_check)}. Working: {len(working_proxies_details)}")

        print(f"\nFinished. Found {len(working_proxies_details)} working proxies.")

        if working_proxies_details:
            working_proxies_details.sort(key=lambda x: x[1])
            print("\nTop 10 working proxies (sorted by speed):")
            for proxy, r_time, anon_lvl in working_proxies_details[:10]:
                print(f"  {proxy} - Time: {r_time:.2f}s - Anonymity: {anon_lvl}")

            print(f"\nSaving {len(working_proxies_details)} working proxies (IP:Port only) to {OUTPUT_FILENAME}...")
            try:
                with open(OUTPUT_FILENAME, 'w') as f:
                    # Save proxy, response time, and anonymity level
                    f.write("Proxy,ResponseTimeSeconds,AnonymityLevel\n") # Header row
                    for proxy_address, r_time, anon_lvl in working_proxies_details:
                        f.write(f"{proxy_address},{r_time:.2f},{anon_lvl}\n")
                print(f"Successfully saved detailed proxy info to {OUTPUT_FILENAME}")
            except IOError as e: print(f"Error writing to file: {e}")
        else: print("\nNo working proxies found.")

# End of proxy_harvester.py
