import os
import sys
import time
import json
import sqlite3
import re
from datetime import datetime, timedelta
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.firefox.options import Options
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from bs4 import BeautifulSoup
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Add project root to path
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Amazon Music credentials
AMAZON_EMAIL = os.getenv("amazon_music_email")
AMAZON_PASSWORD = os.getenv("amazon_music_password")

# Database setup
DB_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'social_media_data.db')

def init_database():
    """Initialize Amazon Music tables in database"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    # Create amazon_music_overview table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS amazon_music_overview (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            period_label TEXT,
            period_days INTEGER,
            total_streams INTEGER,
            total_listeners INTEGER,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create amazon_music_songs table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS amazon_music_songs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            song_title TEXT,
            artist_name TEXT,
            song_url TEXT,
            total_streams INTEGER,
            total_listeners INTEGER,
            playlist_adds INTEGER,
            avg_listen_duration TEXT,
            release_date TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Create amazon_music_song_stats table
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS amazon_music_song_stats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            song_id INTEGER,
            period_label TEXT,
            streams INTEGER,
            listeners INTEGER,
            stats_json TEXT,
            scraped_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (song_id) REFERENCES amazon_music_songs (id)
        )
    ''')
    
    conn.commit()
    conn.close()
    print("[SUCCESS] Database initialized")

def save_song_to_database(song_data):
    """Save song data to database"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    
    try:
        # Check if song already exists
        cursor.execute("SELECT id FROM amazon_music_songs WHERE song_url = ?", (song_data['song_url'],))
        result = cursor.fetchone()
        
        if result:
            song_id = result[0]
            # Update existing song
            cursor.execute('''
                UPDATE amazon_music_songs 
                SET song_title = ?, artist_name = ?, total_streams = ?, total_listeners = ?,
                    playlist_adds = ?, avg_listen_duration = ?, release_date = ?, scraped_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (song_data['song_title'], song_data['artist_name'], song_data['total_streams'],
                  song_data['total_listeners'], song_data['playlist_adds'], 
                  song_data['avg_listen_duration'], song_data['release_date'], song_id))
            print(f"[UPDATE] Updated song: {song_data['song_title']}")
        else:
            # Insert new song
            cursor.execute('''
                INSERT INTO amazon_music_songs (song_title, artist_name, song_url, total_streams, 
                                               total_listeners, playlist_adds, avg_listen_duration, release_date)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (song_data['song_title'], song_data['artist_name'], song_data['song_url'],
                  song_data['total_streams'], song_data['total_listeners'], song_data['playlist_adds'],
                  song_data['avg_listen_duration'], song_data['release_date']))
            song_id = cursor.lastrowid
            print(f"[SUCCESS] Saved new song: {song_data['song_title']}")
        
        # Save song stats if available
        if 'stats' in song_data:
            cursor.execute('''
                INSERT INTO amazon_music_song_stats (song_id, period_label, streams, listeners, stats_json)
                VALUES (?, ?, ?, ?, ?)
            ''', (song_id, song_data['stats'].get('period', 'Last 7 Days'),
                  song_data['stats'].get('streams', 0), song_data['stats'].get('listeners', 0),
                  json.dumps(song_data['stats'])))
        
        conn.commit()
        return song_id
    except Exception as e:
        print(f"[ERROR] Error saving song to database: {e}")
        conn.rollback()
        return None
    finally:
        conn.close()

def setup_driver():
    """Setup Firefox driver with options"""
    gecko_driver_path = r'geckodriver.exe'
    service = Service(gecko_driver_path)
    
    firefox_options = Options()
    firefox_options.set_preference("dom.webdriver.enabled", False)
    firefox_options.set_preference('useAutomationExtension', False)
    
    driver = webdriver.Firefox(service=service, options=firefox_options)
    return driver

def login_to_amazon(driver, email, password):
    """Automated login to Amazon Music for Artists"""
    try:
        print("\n[LOGIN] Starting automated login...")
        time.sleep(5)
        
        current_url = driver.current_url
        print(f"[LOGIN] Current URL: {current_url}")
        
        # Try to find and fill email field
        try:
            email_field = None
            try:
                email_field = driver.find_element(By.ID, "ap_email")
            except:
                try:
                    email_field = driver.find_element(By.NAME, "email")
                except:
                    try:
                        email_field = driver.find_element(By.XPATH, "//input[@type='email']")
                    except:
                        pass
            
            if email_field:
                print("[LOGIN] Found email field, entering email...")
                email_field.clear()
                email_field.send_keys(email)
                time.sleep(2)
                
                try:
                    continue_btn = driver.find_element(By.ID, "continue")
                    continue_btn.click()
                except:
                    try:
                        continue_btn = driver.find_element(By.XPATH, "//input[@type='submit']")
                        continue_btn.click()
                    except:
                        email_field.send_keys(Keys.RETURN)
                
                time.sleep(3)
                print("[LOGIN] Email submitted, waiting for password page...")
            else:
                print("[WARNING] Could not find email field")
                return False
                
        except Exception as e:
            print(f"[ERROR] Error entering email: {e}")
            return False
        
        # Try to find and fill password field
        try:
            password_field = None
            try:
                password_field = driver.find_element(By.ID, "ap_password")
            except:
                try:
                    password_field = driver.find_element(By.NAME, "password")
                except:
                    try:
                        password_field = driver.find_element(By.XPATH, "//input[@type='password']")
                    except:
                        pass
            
            if password_field:
                print("[LOGIN] Found password field, entering password...")
                password_field.clear()
                password_field.send_keys(password)
                time.sleep(2)
                
                try:
                    signin_btn = driver.find_element(By.ID, "signInSubmit")
                    signin_btn.click()
                except:
                    try:
                        signin_btn = driver.find_element(By.XPATH, "//input[@type='submit']")
                        signin_btn.click()
                    except:
                        password_field.send_keys(Keys.RETURN)
                
                time.sleep(5)
                print("[LOGIN] Password submitted, waiting for login to complete...")
            else:
                print("[WARNING] Could not find password field")
                return False
                
        except Exception as e:
            print(f"[ERROR] Error entering password: {e}")
            return False
        
        time.sleep(10)
        
        final_url = driver.current_url
        print(f"[LOGIN] Final URL: {final_url}")
        
        if "signin" not in final_url.lower() and "login" not in final_url.lower():
            print("[SUCCESS] Login appears successful!")
            return True
        else:
            print("[WARNING] Still on login page - waiting for manual intervention...")
            time.sleep(30)
            return True
            
    except Exception as e:
        print(f"[ERROR] Error during login: {e}")
        import traceback
        traceback.print_exc()
        return False

def extract_number_from_text(text):
    """Extract number from text like '182,098' or '1.2K'"""
    try:
        text = text.strip()
        # Remove commas
        text = text.replace(',', '')
        
        # Handle K, M abbreviations
        if 'K' in text.upper():
            return int(float(text.upper().replace('K', '')) * 1000)
        elif 'M' in text.upper():
            return int(float(text.upper().replace('M', '')) * 1000000)
        else:
            # Try to extract just numbers
            match = re.search(r'(\d+)', text)
            if match:
                return int(match.group(1))
    except:
        pass
    return 0

def scrape_song_details(driver, song_url, song_title):
    """Scrape detailed data for a specific song"""
    try:
        print(f"\n[SONG] Navigating to: {song_title}")
        driver.get(song_url)
        time.sleep(5)
        
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        song_data = {
            'song_title': song_title,
            'artist_name': 'N/A',
            'song_url': song_url,
            'total_streams': 0,
            'total_listeners': 0,
            'playlist_adds': 0,
            'avg_listen_duration': 'N/A',
            'release_date': 'N/A',
            'stats': {}
        }
        
        # Extract metrics using BeautifulSoup
        page_text = soup.get_text()
        
        # Try to find Total Streams
        streams_match = re.search(r'([\d,]+)\s*Total Streams', page_text)
        if streams_match:
            song_data['total_streams'] = extract_number_from_text(streams_match.group(1))
            print(f"[DATA] Total Streams: {song_data['total_streams']:,}")
        
        # Try to find Total Listeners
        listeners_match = re.search(r'([\d,]+)\s*Total Listeners', page_text)
        if listeners_match:
            song_data['total_listeners'] = extract_number_from_text(listeners_match.group(1))
            print(f"[DATA] Total Listeners: {song_data['total_listeners']:,}")
        
        # Try to find Playlist Adds
        playlist_match = re.search(r'([\d,]+)\s*Playlist [Aa]dds?', page_text)
        if playlist_match:
            song_data['playlist_adds'] = extract_number_from_text(playlist_match.group(1))
            print(f"[DATA] Playlist Adds: {song_data['playlist_adds']:,}")
        
        # Try to find Average Listen Duration
        duration_match = re.search(r'Average Listen Duration[:\s]*([\d:]+)', page_text)
        if duration_match:
            song_data['avg_listen_duration'] = duration_match.group(1)
            print(f"[DATA] Avg Duration: {song_data['avg_listen_duration']}")
        
        return song_data
        
    except Exception as e:
        print(f"[ERROR] Error scraping song details: {e}")
        return None

def scrape_amazon_music():
    """Main scraping function for Amazon Music"""
    print("\n" + "="*60)
    print("AMAZON MUSIC FOR ARTISTS - COMPREHENSIVE SCRAPER")
    print("="*60)
    
    # Initialize database
    init_database()
    
    # Setup driver
    driver = setup_driver()
    
    try:
        # Check if credentials are available
        if not AMAZON_EMAIL or not AMAZON_PASSWORD:
            print("\n[ERROR] Amazon Music credentials not found in .env file!")
            return
        
        # Navigate to Amazon Music for Artists landing page
        landing_url = "https://artists.amazon.com/reports/overview"
        print(f"\n[NAVIGATE] Navigating to: {landing_url}")
        driver.get(landing_url)
        time.sleep(5)
        
        # Click "Get Started" button if present
        try:
            print("[ACTION] Looking for 'Get Started' button...")
            time.sleep(3)
            
            get_started_btn = None
            try:
                get_started_btn = driver.find_element(By.XPATH, "//button[text()='Get Started']")
            except:
                try:
                    buttons = driver.find_elements(By.TAG_NAME, "button")
                    for btn in buttons:
                        if "Get Started" in btn.text:
                            get_started_btn = btn
                            break
                except:
                    pass
            
            if get_started_btn:
                print("[ACTION] Found 'Get Started' button, clicking...")
                driver.execute_script("arguments[0].scrollIntoView(true);", get_started_btn)
                time.sleep(1)
                get_started_btn.click()
                time.sleep(5)
                print("[SUCCESS] Clicked 'Get Started' button")
        except Exception as e:
            print(f"[INFO] 'Get Started' button not needed or already logged in")
        
        # Perform automated login
        time.sleep(3)
        login_success = login_to_amazon(driver, AMAZON_EMAIL, AMAZON_PASSWORD)
        
        if not login_success:
            print("\n[WARNING] Login may have failed, waiting for manual intervention...")
            time.sleep(60)
        
        # Navigate to Reports/Songs page
        songs_url = "https://artists.amazon.com/reports/songs"
        print(f"\n[NAVIGATE] Navigating to songs page: {songs_url}")
        driver.get(songs_url)
        time.sleep(15)  # Wait longer for React app to load
        
        # Get all songs from the page
        print("\n[SONGS] Extracting song list from table...")
        
        def get_all_song_rows():
            """Helper function to get fresh song rows (avoids stale element references)"""
            song_rows = driver.find_elements(By.XPATH, "//div[contains(@id, 'SongsScreen_SongsRows_')][@role='row' or contains(@style, 'cursor: pointer')]")
            if not song_rows:
                song_rows = driver.find_elements(By.XPATH, "//div[starts-with(@id, 'SongsScreen_SongsRows_') and contains(@id, '-Container')]")
            return song_rows
        
        # Initial scan to count songs and get titles
        initial_rows = get_all_song_rows()
        song_info_list = []
        
        for idx, row in enumerate(initial_rows):
            try:
                # Extract song title
                title_elem = row.find_element(By.CLASS_NAME, "truncatedTwoLinesText")
                song_title = title_elem.text.strip()
                
                # Extract streams (optional, for reference)
                try:
                    streams_elem = row.find_element(By.XPATH, ".//span[contains(@style, 'font-family: AmazonEmber')]")
                    streams = streams_elem.text.strip()
                except:
                    streams = "N/A"
                
                if song_title:
                    song_info_list.append({
                        'index': idx,  # Store index instead of element
                        'title': song_title,
                        'streams': streams
                    })
                    print(f"  Found: {song_title} ({streams} streams)")
            except Exception as e:
                continue
        
        print(f"[SONGS] Found {len(song_info_list)} songs")
        
        if len(song_info_list) == 0:
            print("[WARNING] No songs found. The page structure may have changed.")
            print("[INFO] Saving page source for debugging...")
            with open('amazon_music_songs_page.html', 'w', encoding='utf-8') as f:
                f.write(driver.page_source)
            print("[INFO] Page source saved to: amazon_music_songs_page.html")
        
        # Scrape each song by re-finding elements each time
        all_songs_data = []
        failed_songs = []
        
        for song_num, song_info in enumerate(song_info_list):
            try:
                print(f"\n{'='*60}")
                print(f"SONG {song_num + 1}/{len(song_info_list)}")
                print(f"{'='*60}")
                print(f"Title: {song_info['title']}")
                print(f"Streams (overview): {song_info['streams']}")
                
                # Re-find all song rows (fresh elements)
                current_rows = get_all_song_rows()
                
                if song_info['index'] >= len(current_rows):
                    print(f"[WARNING] Song index {song_info['index']} out of range, skipping...")
                    failed_songs.append(song_info)
                    continue
                
                # Get the fresh element for this song
                target_row = current_rows[song_info['index']]
                
                # Scroll to element and click
                try:
                    driver.execute_script("arguments[0].scrollIntoView({block: 'center'});", target_row)
                    time.sleep(2)
                    
                    # Try clicking with JavaScript if regular click fails
                    try:
                        target_row.click()
                    except:
                        driver.execute_script("arguments[0].click();", target_row)
                    
                    time.sleep(5)  # Wait for page to load
                    
                    # Get the current URL for the song
                    song_url = driver.current_url
                    print(f"[NAVIGATE] Opened song details: {song_url}")
                    
                    # Now scrape the details from this page
                    song_data = scrape_song_details(driver, song_url, song_info['title'])
                    
                    if song_data:
                        # Save to database
                        song_id = save_song_to_database(song_data)
                        if song_id:
                            all_songs_data.append(song_data)
                            print(f"[SUCCESS] Saved song {song_num + 1}/{len(song_info_list)}")
                    else:
                        failed_songs.append(song_info)
                    
                    # Navigate back to songs list
                    print("[NAVIGATE] Going back to songs list...")
                    driver.back()
                    time.sleep(3)
                    
                    # Wait for page to fully reload
                    WebDriverWait(driver, 10).until(
                        EC.presence_of_element_located((By.XPATH, "//div[starts-with(@id, 'SongsScreen_SongsRows_')]"))
                    )
                    time.sleep(2)
                    
                except Exception as e:
                    print(f"[ERROR] Error clicking/processing song: {e}")
                    failed_songs.append(song_info)
                    # Try to navigate back to songs page
                    print("[NAVIGATE] Navigating back to songs page...")
                    driver.get(songs_url)
                    time.sleep(5)
                    
            except Exception as e:
                print(f"[ERROR] Error processing song {song_num + 1}: {e}")
                import traceback
                traceback.print_exc()
                failed_songs.append(song_info)
                continue
        
        print("\n" + "="*60)
        print("SCRAPING COMPLETE!")
        print("="*60)
        print(f"[SUCCESS] Successfully scraped: {len(all_songs_data)} songs")
        print(f"[FAILED] Failed to scrape: {len(failed_songs)} songs")
        print(f"[DATABASE] Data saved to: {DB_PATH}")
        
        if failed_songs:
            print(f"\nFailed songs:")
            for song in failed_songs:
                print(f"  - {song['title']}")
        
    except Exception as e:
        print(f"\n[ERROR] Error during scraping: {e}")
        import traceback
        traceback.print_exc()
        
    finally:
        print("\n[CLOSING] Closing browser in 5 seconds...")
        time.sleep(5)
        driver.quit()

if __name__ == "__main__":
    scrape_amazon_music()
