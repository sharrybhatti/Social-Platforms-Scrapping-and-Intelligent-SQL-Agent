import os
import time
import json
import csv
import re
import random
import sqlite3
from datetime import datetime
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.keys import Keys
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration
EMAIL = os.getenv("pandora_email", "adil.muben@gmail.com")
PASSWORD = os.getenv("pandora_password", "Aridiantechnologies.com")
ARTIST_ID = "AR:30949"
BASE_URL = f"https://amp.pandora.com/creator/{ARTIST_ID}"
LOGIN_URL = f"{BASE_URL}/home"
INSIGHTS_URL = f"{BASE_URL}/insights"
TRACKS_URL = f"{BASE_URL}/tracks" # Assumed tracks URL, or we can find it in nav

# Database setup
DB_PATH = os.path.join(os.getcwd(), 'social_media_data.db')

# Output Directories
BASE_DIR = os.path.join(os.getcwd(), "pandora_insights_data")
DOWNLOAD_DIR = os.path.join(BASE_DIR, "downloads")
JSON_DIR = os.path.join(BASE_DIR, "json_output")

for d in [DOWNLOAD_DIR, JSON_DIR]:
    os.makedirs(d, exist_ok=True)

def setup_database():
    """Initialize Pandora tables in database"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Lifetime Stats
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_lifetime_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            mode TEXT,
            lifetime_streams TEXT,
            lifetime_adds TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Placements
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_placements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT,
            type TEXT,
            details TEXT,
            songs TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Artist Metrics
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_artist_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            range TEXT,
            overview_value TEXT,
            percent_change TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Audience Map
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_audience_map (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            metric_type TEXT,
            range TEXT,
            value TEXT,
            label TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Tracks
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_tracks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            streams TEXT,
            station_adds TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Sources
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_name TEXT,
            value TEXT,
            percent TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Geographic
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_geographic (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            location TEXT,
            metric TEXT,
            value TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')

    # Demographics
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS pandora_demographics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            category TEXT,
            segment TEXT,
            percentage TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    conn.commit()
    conn.close()
    print("[SUCCESS] Database initialized")

def get_driver():
    options = webdriver.ChromeOptions()
    options.add_argument("--start-maximized")
    options.add_argument("--disable-blink-features=AutomationControlled")
    
    # Anti-detection settings
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    options.add_experimental_option('useAutomationExtension', False)
    
    prefs = {
        "download.default_directory": DOWNLOAD_DIR,
        "download.prompt_for_download": False,
        "download.directory_upgrade": True,
        "safebrowsing.enabled": True,
        "profile.default_content_setting_values.automatic_downloads": 1,
        "credentials_enable_service": False,
        "profile.password_manager_enabled": False
    }
    options.add_experimental_option("prefs", prefs)
    
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=options)
    
    # Execute CDP commands to mask webdriver
    driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {
        "source": """
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined
            })
        """
    })
    
    return driver

def type_human(element, text):
    """Simulate human typing with random delays"""
    for char in text:
        element.send_keys(char)
        # Random delay between keystrokes (0.1 to 0.3 seconds)
        time.sleep(random.uniform(0.1, 0.3))

def login(driver):
    print("Navigating to login page...")
    driver.get(LOGIN_URL)
    wait = WebDriverWait(driver, 30)
    
    # Check if already logged in first
    try:
        WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.XPATH, "//div[contains(text(), 'Insights')]")))
        print("Already logged in.")
        return
    except:
        pass

    # Handle Cookie Consent if it appears
    try:
        WebDriverWait(driver, 5).until(EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Accept Cookies')]"))).click()
        print("Cookies accepted.")
    except:
        pass

    print("Attempting human-like automated login...")
    try:
        # Wait a random amount of time before starting
        time.sleep(random.uniform(2, 4))
        
        email_input = wait.until(EC.presence_of_element_located((By.CSS_SELECTOR, "input[placeholder='Email']")))
        email_input.clear()
        print("Typing email...")
        type_human(email_input, EMAIL)
        
        # Random pause between fields
        time.sleep(random.uniform(1, 2))
        
        pass_input = driver.find_element(By.CSS_SELECTOR, "input[placeholder='Password']")
        pass_input.clear()
        print("Typing password...")
        type_human(pass_input, PASSWORD)
        
        # Random pause before clicking login
        time.sleep(random.uniform(1, 2))
        
        # Explicitly wait for button and click
        login_btn = wait.until(EC.element_to_be_clickable((By.CSS_SELECTOR, "button.button.filled")))
        print("Clicking login button...")
        # Try multiple click methods
        try:
            login_btn.click()
        except:
            driver.execute_script("arguments[0].click();", login_btn)
        
        # Check for error message
        try:
            error_msg = WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.XPATH, "//div[contains(text(), 'An unexpected error occurred')]")))
            if error_msg.is_displayed():
                print("\n!!! LOGIN ERROR DETECTED !!!")
                print("Pandora detected automation despite human-like typing.")
                print("PLEASE LOG IN MANUALLY IN THE BROWSER WINDOW NOW.")
        except:
            pass
            
    except Exception as e:
        print(f"Automated login failed: {e}")
        print("PLEASE LOG IN MANUALLY.")

    # Wait for successful login (URL change to home)
    print("Waiting for login to complete (max 300 seconds)...")
    try:
        wait_long = WebDriverWait(driver, 600)
        wait_long.until(EC.url_contains("home"))
        print("Login successful! Proceeding...")
    except:
        print("Login timed out. Exiting.")
        raise Exception("Manual login timeout")

def save_lifetime_stats(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for mode, metrics in data.items():
            cursor.execute('''
                INSERT INTO pandora_lifetime_stats (mode, lifetime_streams, lifetime_adds)
                VALUES (?, ?, ?)
            ''', (mode, metrics.get("Lifetime Streams"), metrics.get("Lifetime Artist Station Adds")))
        conn.commit()
        print("[SUCCESS] Saved lifetime stats to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Lifetime: {e}")
    finally:
        conn.close()

def extract_lifetime_performance(driver):
    print("\n--- Extracting Lifetime Performance ---")
    data = {}
    
    def get_values():
        streams = "N/A"
        adds = "N/A"
        try:
            streams_el = driver.find_element(By.XPATH, "//div[contains(text(), 'Lifetime Streams')]/following-sibling::div")
            streams = streams_el.text
            
            adds_el = driver.find_element(By.XPATH, "//div[contains(text(), 'Lifetime Artist Station Adds')]/following-sibling::div")
            adds = adds_el.text
        except Exception as e:
            print(f"Error extracting values: {e}")
        return {"Lifetime Streams": streams, "Lifetime Artist Station Adds": adds}

    try:
        # Determine mode
        toggle_btn = None
        try:
            toggle_btn = driver.find_element(By.XPATH, "//button[contains(., 'Hide Collaborators')]")
            current_mode = "Artist & Collaborations"
        except:
            try:
                toggle_btn = driver.find_element(By.XPATH, "//button[contains(., 'Show Collaborators')]")
                current_mode = "Artist Only"
            except:
                print("Could not find toggle button.")
                current_mode = "Unknown"

        print(f"Current mode: {current_mode}")
        data[current_mode] = get_values()
        
        # Switch mode if possible
        if toggle_btn:
            try:
                toggle_btn.click()
                time.sleep(3)
                new_mode = "Artist Only" if current_mode == "Artist & Collaborations" else "Artist & Collaborations"
                print(f"Switched to: {new_mode}")
                data[new_mode] = get_values()
                
                # Restore state
                if new_mode == "Artist Only":
                    driver.find_element(By.XPATH, "//button[contains(., 'Show Collaborators')]").click()
                else:
                    driver.find_element(By.XPATH, "//button[contains(., 'Hide Collaborators')]").click()
                time.sleep(2)
            except Exception as e:
                print(f"Error switching mode: {e}")

    except Exception as e:
        print(f"Error in lifetime extraction: {e}")

    # Save to DB
    if data:
        save_lifetime_stats(data)

def save_placements(placements):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for p in placements:
            songs_str = " | ".join(p.get("songs", []))
            cursor.execute('''
                INSERT INTO pandora_placements (name, type, details, songs)
                VALUES (?, ?, ?, ?)
            ''', (p.get("name"), p.get("type"), p.get("details"), songs_str))
        conn.commit()
        print(f"[SUCCESS] Saved {len(placements)} placements to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Placements: {e}")
    finally:
        conn.close()

def extract_programming_placements(driver):
    print("\n--- Extracting Programming Placements ---")
    placements = []
    
    try:
        target = driver.find_element(By.XPATH, "//*[contains(text(), 'Programming Placements')]")
        driver.execute_script("arguments[0].scrollIntoView(true);", target)
        time.sleep(2)
        
        items = driver.find_elements(By.XPATH, "//li[@data-test='carousel-item']")
        print(f"Found {len(items)} placement items in DOM.")
        
        for item in items:
            try:
                title = item.find_element(By.XPATH, ".//p[@data-test='content-card-title']").text
                p_type = item.find_element(By.XPATH, ".//p[@data-test='content-card-type']").text
                contents = item.find_element(By.XPATH, ".//p[@data-test='content-card-contents']").text
                
                # Expand
                try:
                    view_btn = item.find_element(By.XPATH, ".//button[contains(@class, 'view-contents')]")
                    if view_btn.is_displayed():
                        driver.execute_script("arguments[0].click();", view_btn)
                        time.sleep(0.5)
                except:
                    pass

                songs = []
                song_elements = item.find_elements(By.XPATH, ".//ul[contains(@class, 'content-items')]//li//span")
                for song in song_elements:
                    song_text = song.text.strip()
                    if song_text:
                        songs.append(song_text)
                
                if not songs and "Song" not in contents and contents.strip():
                     songs.append(contents)

                placements.append({
                    "name": title,
                    "type": p_type,
                    "details": contents,
                    "songs": songs
                })
                # print(f"  ✓ {title} ({len(songs)} songs)")
                
                # Close
                try:
                    close_btn = item.find_element(By.XPATH, ".//button[contains(@class, 'close-contents')]")
                    if close_btn.is_displayed():
                        driver.execute_script("arguments[0].click();", close_btn)
                except:
                    pass

            except Exception as e:
                pass

    except Exception as e:
        print(f"Error extracting placements: {e}")

    # Save to DB
    if placements:
        save_placements(placements)

def save_artist_metrics(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for item in data:
            cursor.execute('''
                INSERT INTO pandora_artist_metrics (range, overview_value, percent_change)
                VALUES (?, ?, ?)
            ''', (item.get("range"), item.get("overview_value"), item.get("percent_change")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(data)} artist metrics to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Artist Metrics: {e}")
    finally:
        conn.close()

def extract_artist_metrics(driver):
    print("\n--- Extracting Artist Metrics ---")
    summary_data = []
    
    try:
        target = driver.find_element(By.XPATH, "//*[contains(text(), 'Artist Metrics')]")
        driver.execute_script("arguments[0].scrollIntoView(true);", target)
        time.sleep(2)
    except:
        pass

    date_ranges = ["7 Days", "28 Days", "90 Days", "365 Days", "Quarter", "Year To Date"]
    
    for range_name in date_ranges:
        # print(f"Processing {range_name}...")
        try:
            btn = driver.find_element(By.XPATH, f"//button[contains(., '{range_name}')] | //div[contains(text(), '{range_name}')]")
            driver.execute_script("arguments[0].click();", btn)
            time.sleep(4)
            
            overview_val = "N/A"
            percent_change = "N/A"
            
            # Extraction logic (simplified for brevity but robust)
            try:
                # Try finding value
                elements = driver.find_elements(By.XPATH, "//div[contains(@class, 'metric') or contains(@class, 'stat') or contains(@class, 'value')]")
                for elem in elements:
                    text = elem.text.strip()
                    if re.search(r'^\d+\.?\d*[KMB]$', text):
                        overview_val = text
                        break
                
                # Try finding percentage
                p_elements = driver.find_elements(By.XPATH, "//*[contains(text(), '%')]")
                for elem in p_elements:
                    text = elem.text.strip()
                    if re.search(r'[+-]?\d+\.?\d*\s*%', text):
                        percent_change = text
                        break
                        
            except:
                pass
            
            summary_data.append({
                "range": range_name,
                "overview_value": overview_val,
                "percent_change": percent_change
            })
            
        except Exception as e:
            print(f"Error processing {range_name}: {e}")

    if summary_data:
        save_artist_metrics(summary_data)

def save_audience_map(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for item in data:
            cursor.execute('''
                INSERT INTO pandora_audience_map (metric_type, range, value, label)
                VALUES (?, ?, ?, ?)
            ''', (item.get("metric_type"), item.get("range"), item.get("value"), item.get("label")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(data)} audience map entries to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Audience Map: {e}")
    finally:
        conn.close()

def extract_audience_map(driver):
    print("\n--- Extracting Audience Map ---")
    summary_data = []
    
    try:
        target = driver.find_element(By.XPATH, "//*[contains(text(), 'Audience Map')]")
        driver.execute_script("arguments[0].scrollIntoView(true);", target)
        time.sleep(3)
    except:
        pass

    metric_types = ["Streams", "Thumbs", "Station Adds"]
    date_ranges = ["7 Days", "28 Days", "90 Days", "365 Days", "Quarter", "Year To Date"]
    
    for metric_type in metric_types:
        # print(f"\n=== Metric: {metric_type} ===")
        
        # Select Metric Type
        try:
            # Trigger dropdown
            triggers = driver.find_elements(By.XPATH, "//div[contains(@class, 'trigger')]")
            trigger = None
            for t in triggers:
                if any(m in t.text for m in ["Streams", "Thumbs", "Station Adds"]):
                    trigger = t
                    break
            
            if trigger:
                driver.execute_script("arguments[0].click();", trigger)
                time.sleep(1)
                
                # Click option
                options = driver.find_elements(By.XPATH, f"//*[contains(text(), '{metric_type}')]")
                for opt in options:
                    if opt.is_displayed():
                        driver.execute_script("arguments[0].click();", opt)
                        time.sleep(2)
                        break
        except Exception as e:
            # print(f"Error selecting metric {metric_type}: {e}")
            continue

        for range_name in date_ranges:
            try:
                # Select Range
                btns = driver.find_elements(By.XPATH, f"//button[contains(., '{range_name}')]")
                btn = btns[-1] if btns else None
                if btn:
                    driver.execute_script("arguments[0].click();", btn)
                    time.sleep(2)
                
                # Extract Data
                value_text = "N/A"
                label_text = "N/A"
                
                # Look for text like "= 4,367 Streams"
                try:
                    elements = driver.find_elements(By.XPATH, f"//*[contains(text(), '{metric_type}')]")
                    for el in elements:
                        text = el.text
                        if re.search(r'=\s*[\d,]+\s*' + metric_type, text) or re.search(r'[\d,]+\s*' + metric_type, text):
                            if len(text) < 50: # Avoid long paragraphs
                                value_text = text.strip()
                                label_text = metric_type
                                break
                except:
                    pass
                
                summary_data.append({
                    "metric_type": metric_type,
                    "range": range_name,
                    "value": value_text,
                    "label": label_text
                })
                # print(f"  {range_name}: {value_text}")
                
            except Exception as e:
                # print(f"  Error {range_name}: {e}")
                pass

    if summary_data:
        save_audience_map(summary_data)

def save_tracks(tracks):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for t in tracks:
            cursor.execute('''
                INSERT INTO pandora_tracks (title, streams, station_adds)
                VALUES (?, ?, ?)
            ''', (t.get("title"), t.get("streams"), t.get("station_adds")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(tracks)} tracks to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Tracks: {e}")
    finally:
        conn.close()

def save_sources(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for item in data:
            cursor.execute('''
                INSERT INTO pandora_sources (source_name, value, percent)
                VALUES (?, ?, ?)
            ''', (item.get("source_name"), item.get("value"), item.get("percent")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(data)} source entries to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Sources: {e}")
    finally:
        conn.close()

def save_geographic(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for item in data:
            cursor.execute('''
                INSERT INTO pandora_geographic (location, metric, value)
                VALUES (?, ?, ?)
            ''', (item.get("location"), item.get("metric"), item.get("value")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(data)} geographic entries to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Geographic: {e}")
    finally:
        conn.close()

def save_demographics(data):
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    try:
        for item in data:
            cursor.execute('''
                INSERT INTO pandora_demographics (category, segment, percentage)
                VALUES (?, ?, ?)
            ''', (item.get("category"), item.get("segment"), item.get("percentage")))
        conn.commit()
        print(f"[SUCCESS] Saved {len(data)} demographic entries to DB")
    except Exception as e:
        print(f"[ERROR] DB Save Demographics: {e}")
    finally:
        conn.close()

def extract_sources(driver):
    print("\n--- Extracting Sources ---")
    data = []
    try:
        # Look for "Source" or breakdown headers
        # Common structure: List of sources with counts
        # Heuristic: look for rows with "Radio", "Collection", etc.
        
        # Try to find a specific container first
        container = None
        try:
            container = driver.find_element(By.XPATH, "//*[contains(text(), 'Source')]/ancestor::div[contains(@class, 'card') or contains(@class, 'section')]")
            driver.execute_script("arguments[0].scrollIntoView(true);", container)
            time.sleep(2)
        except:
            pass

        # Look for rows that look like source data
        rows = driver.find_elements(By.XPATH, "//div[contains(@class, 'row') or contains(@class, 'item')]")
        
        for row in rows:
            text = row.text
            if not text: continue
            
            # Heuristic: Name + Number + Percentage
            # e.g., "Pandora Radio 12,345 60%"
            if re.search(r'\d', text) and ("%" in text or re.search(r'\d+K', text)):
                parts = text.split('\n')
                if len(parts) >= 2:
                    name = parts[0]
                    val = "N/A"
                    pct = "N/A"
                    
                    for p in parts[1:]:
                        if '%' in p:
                            pct = p
                        elif re.search(r'\d', p):
                            val = p
                    
                    # Filter out noise
                    if len(name) < 30 and (val != "N/A" or pct != "N/A"):
                        data.append({
                            "source_name": name,
                            "value": val,
                            "percent": pct
                        })
    except Exception as e:
        print(f"Error extracting sources: {e}")
    
    if data:
        save_sources(data)

def extract_geographic(driver):
    print("\n--- Extracting Geographic Data ---")
    data = []
    try:
        # Look for "Top Cities" or "Top Countries"
        # Often tabs or separate headers
        
        sections = ["Cities", "Countries", "Regions"]
        
        for section in sections:
            try:
                # Click tab if exists
                tab = driver.find_element(By.XPATH, f"//button[contains(text(), '{section}')] | //div[contains(text(), '{section}')]")
                if tab.is_displayed():
                    driver.execute_script("arguments[0].click();", tab)
                    time.sleep(2)
            except:
                pass
            
            # Find list items
            # Heuristic: Number + Text (Location)
            items = driver.find_elements(By.XPATH, "//ol/li | //ul/li")
            for item in items:
                text = item.text
                if not text: continue
                
                # Format: "1. New York, NY 123,456"
                if re.match(r'\d+\.', text):
                    parts = text.split('\n')
                    if len(parts) >= 2:
                        location = parts[0]
                        value = parts[-1] # Usually the number is last
                        
                        # Clean location (remove ranking number)
                        location = re.sub(r'^\d+\.\s*', '', location)
                        
                        data.append({
                            "location": location,
                            "metric": section, # rough guess
                            "value": value
                        })
    except Exception as e:
        print(f"Error extracting geographic: {e}")
        
    if data:
        save_geographic(data)

def extract_demographics(driver):
    print("\n--- Extracting Demographics ---")
    data = []
    try:
        # Look for Age / Gender keywords
        # Often charts or simple lists
        
        categories = ["Gender", "Age"]
        for cat in categories:
            try:
                header = driver.find_element(By.XPATH, f"//*[contains(text(), '{cat}')]")
                driver.execute_script("arguments[0].scrollIntoView(true);", header)
            except:
                continue
                
            # Find data near header
            # Heuristic: Text + Percentage
            elements = driver.find_elements(By.XPATH, f"//*[contains(text(), '{cat}')]/following::*[contains(text(), '%')]")
            
            count = 0
            for el in elements:
                if count > 10: break # Limit lookahead
                text = el.text
                if '%' in text and len(text) < 20:
                    # Often "Male 55%" or just "55%" with sibling label
                    # Try to find label
                    try:
                        label = el.find_element(By.XPATH, "./preceding-sibling::*").text
                    except:
                        label = "Unknown"
                    
                    data.append({
                        "category": cat,
                        "segment": label,
                        "percentage": text
                    })
                count += 1
                
    except Exception as e:
        print(f"Error extracting demographics: {e}")
        
    if data:
        save_demographics(data)

def extract_tracks(driver):
    print("\n--- Extracting Tracks ---")
    tracks = []
    
    try:
        # Try navigating to Tracks URL
        print(f"Navigating to {TRACKS_URL}...")
        driver.get(TRACKS_URL)
        time.sleep(5)
        
        # Check if we are actually on a tracks page or redirected
        current_url = driver.current_url
        print(f"Current URL: {current_url}")
        
        rows = []
        # Strategy 1: Table Rows
        rows = driver.find_elements(By.TAG_NAME, "tr")
        if not rows:
            # Strategy 2: Grid Rows / List Items
            rows = driver.find_elements(By.CSS_SELECTOR, "[role='row'], li.list-item, div.track-row")
        
        if not rows:
             # Strategy 3: Generic containers with text and numbers
             rows = driver.find_elements(By.XPATH, "//div[contains(@class, 'row')]")

        print(f"Found {len(rows)} potential track rows.")
        
        for row in rows:
            try:
                text = row.text.strip()
                if not text: continue
                
                # Filter out header/nav rows
                if "Home" in text and "Insights" in text: continue
                
                # Check for track-like patterns (Title + Number)
                # Example: "Song Title\n1,234 Streams"
                if re.search(r'[\d,]+', text) and len(text) > 5:
                    lines = text.split('\n')
                    title = lines[0]
                    streams = "N/A"
                    adds = "N/A"
                    
                    # Try to identify metrics
                    for line in lines[1:]:
                        if re.search(r'[\d,]+', line):
                            if "Stream" in line or not streams: # Prioritize streams or first number
                                streams = line
                            elif "Add" in line:
                                adds = line
                    
                    tracks.append({
                        "title": title,
                        "streams": streams,
                        "station_adds": adds
                    })
            except:
                pass

        print(f"Extracted {len(tracks)} tracks.")
        
        # If no tracks found, save page source for debugging
        if len(tracks) == 0:
            print("[WARNING] No tracks found. Saving page source for debugging...")
            with open("pandora_tracks_page_source.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)

    except Exception as e:
        print(f"Error extracting tracks: {e}")
        import traceback
        traceback.print_exc()

    if tracks:
        save_tracks(tracks)

def main():
    print("Initializing Pandora Scraper...")
    setup_database()
    driver = get_driver()
    try:
        login(driver)
        
        # Insights
        print("Navigating to Insights...")
        driver.get(INSIGHTS_URL)
        time.sleep(8)
        
        # DEBUG: Save page source and text
        try:
            with open("pandora_insights_source.html", "w", encoding="utf-8") as f:
                f.write(driver.page_source)
            with open("pandora_insights_text.txt", "w", encoding="utf-8") as f:
                f.write(driver.find_element(By.TAG_NAME, "body").text)
        except Exception as e:
            print(f"Debug save failed: {e}")
        
        extract_lifetime_performance(driver)
        extract_programming_placements(driver)
        extract_artist_metrics(driver)
        extract_audience_map(driver)
        
        # New Comprehensive Extractions
        extract_sources(driver)
        extract_geographic(driver)
        extract_demographics(driver)
        
        # Tracks
        extract_tracks(driver)
        
        print("\nAll tasks completed.")
        
    except Exception as e:
        print(f"Global Error: {e}")
        driver.save_screenshot("error.png")
    finally:
        print("Closing browser in 5 seconds...")
        time.sleep(5)
        driver.quit()

if __name__ == "__main__":
    main()
