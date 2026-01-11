import json
import re
import time
import sqlite3
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.firefox.service import Service
from webdriver_manager.firefox import GeckoDriverManager
from selenium.common.exceptions import NoSuchElementException
from datetime import datetime, timedelta

# ==============================================================================
# --- DATABASE CONFIGURATION AND FUNCTIONS (Separate Media DB) ---
# ==============================================================================

DB_NAME = "separate_media_db.db"

def setup_database():
    """Create youtube_data table if it doesn't exist"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Create YouTube data table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS youtube_data (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_name TEXT,
        channel_url TEXT,
        subscribers TEXT,
        total_videos TEXT,
        video_url TEXT UNIQUE,
        video_title TEXT,
        thumbnail_img TEXT,
        views TEXT,
        likes TEXT,
        comments TEXT,
        post_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    conn.commit()
    conn.close()
    print("[SUCCESS] Database setup complete - using separate_media_db.db")

def save_to_database(author_name, channel_url, subscribers, total_videos, posts_data):
    """Save or update scraped YouTube data to database"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    inserted_count = 0
    updated_count = 0
    
    # Process each video
    for post in posts_data:
        # Check if video already exists
        cursor.execute("SELECT id FROM youtube_data WHERE video_url = ?", (post['post_link'],))
        existing = cursor.fetchone()
        
        if existing:
            # Update existing video
            cursor.execute('''
            UPDATE youtube_data 
            SET author_name = ?, channel_url = ?, subscribers = ?, total_videos = ?, 
                video_title = ?, thumbnail_img = ?, views = ?, likes = ?, 
                comments = ?, post_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE video_url = ?
            ''', (
                author_name, channel_url, subscribers, total_videos,
                post['post_caption'], post['thumbnail_img'], post['total_views'], post['total_likes'],
                post['total_comments'], post.get('post_date', ''),
                post['post_link']
            ))
            updated_count += 1
            print(f"  [UPDATED] Video: {post['post_caption'][:30]}...")
        else:
            # Insert new video
            cursor.execute('''
            INSERT INTO youtube_data 
            (author_name, channel_url, subscribers, total_videos, 
             video_url, video_title, thumbnail_img, views, likes, comments, post_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                author_name, channel_url, subscribers, total_videos,
                post['post_link'], post['post_caption'], post['thumbnail_img'],
                post['total_views'], post['total_likes'], post['total_comments'], 
                post.get('post_date', '')
            ))
            inserted_count += 1
            print(f"  [INSERTED] Video: {post['post_caption'][:30]}...")
    
    conn.commit()
    conn.close()
    
    print(f"\n[SUCCESS] Saved to database: {inserted_count} new videos, {updated_count} updated")
    return inserted_count, updated_count

# ==============================================================================
# --- HELPER FUNCTIONS FOR DATA CONVERSION ---
# ==============================================================================

def convert_to_number(num_str):
    """Convert strings like '1.4K' to actual numbers"""
    if not num_str:
        return 0
    
    num_str = num_str.upper()
    if 'K' in num_str:
        return int(float(num_str.replace('K', '')) * 1000)
    elif 'M' in num_str:
        return int(float(num_str.replace('M', '')) * 1000000)
    else:
        # Remove commas and convert to int
        return int(num_str.replace(',', '')) if num_str.replace(',', '').isdigit() else 0

def parse_youtube_date(date_str):
    """Convert YouTube date string to datetime object"""
    if not date_str:
        return datetime.now() # Return current date if no date string

    date_str = date_str.strip().lower()
    now = datetime.now()
    
    # Handle relative dates like "2 days ago"
    if "ago" in date_str:
        # Extract number and unit from strings like "2 days ago"
        match = re.match(r'(\d+)\s+(second|minute|hour|day|week|month|year)s?\s+ago', date_str)
        if match:
            num = int(match.group(1))
            unit = match.group(2)
            
            if unit == 'second':
                return now - timedelta(seconds=num)
            elif unit == 'minute':
                return now - timedelta(minutes=num)
            elif unit == 'hour':
                return now - timedelta(hours=num)
            elif unit == 'day':
                return now - timedelta(days=num)
            elif unit == 'week':
                return now - timedelta(weeks=num)
            elif unit == 'month':
                return now - timedelta(days=30*num)  # Approximation
            elif unit == 'year':
                return now - timedelta(days=365*num)  # Approximation
        
        # Handle "a day ago", "an hour ago", etc.
        match = re.match(r'(a|an)\s+(second|minute|hour|day|week|month|year)s?\s+ago', date_str)
        if match:
            unit = match.group(2)
            if unit == 'second':
                return now - timedelta(seconds=1)
            elif unit == 'minute':
                return now - timedelta(minutes=1)
            elif unit == 'hour':
                return now - timedelta(hours=1)
            elif unit == 'day':
                return now - timedelta(days=1)
            elif unit == 'week':
                return now - timedelta(weeks=1)
            elif unit == 'month':
                return now - timedelta(days=30)  # Approximation
            elif unit == 'year':
                return now - timedelta(days=365)  # Approximation
    
    # Handle "Premiered X time ago"
    if "premiered" in date_str:
        # Remove "premiered" and process the rest
        return parse_youtube_date(date_str.replace("premiered", "").strip())

    # Handle absolute dates (e.g., "Nov 14, 2023")
    try:
        dt = datetime.strptime(date_str, "%b %d, %Y")
        return dt
    except ValueError:
        pass

    # Fallback to current date if parsing fails
    return now

# ==============================================================================
# --- YOUTUBE SCRAPER FUNCTIONS (Unchanged) ---
# ==============================================================================

def find_key_in_dict(data, target_key):
    """Recursively searches for a key in a nested dictionary/list structure."""
    if isinstance(data, dict):
        for key, value in data.items():
            if key == target_key:
                yield value
            yield from find_key_in_dict(value, target_key)
    elif isinstance(data, list):
        for item in data:
            yield from find_key_in_dict(item, target_key)

def extract_video_data(soup, driver=None):
    """
    Extracts video views, likes, comments, posted date, title and thumbnail from YouTube HTML
    using multiple strategies: direct HTML selectors, ytInitialData JSON, and Selenium WebDriver.
    """
    data = {
        "views": "N/A",
        "likes": "N/A",
        "comments": "N/A",
        "posted_date": "N/A",
        "title": "N/A",
        "thumbnail": "N/A"
    }

    # --- Strategy 1: Extract Title and Thumbnail from HTML (Most Reliable) ---
    try:
        title_elem = soup.find('h1', class_='ytd-watch-metadata')
        if title_elem:
            data['title'] = title_elem.get_text(strip=True)
    except Exception:
        pass
    
    # --- Strategy 2: Extract from ytInitialData JSON ---
    script_tag = soup.find("script", string=re.compile(r"var ytInitialData ="))
    yt_data = None
    
    if script_tag:
        try:
            json_str = script_tag.string.strip()
            # Extract JSON from script
            match = re.search(r'var ytInitialData = ({.*?});', json_str, re.DOTALL)
            if match:
                yt_data = json.loads(match.group(1))
        except (json.JSONDecodeError, AttributeError) as e:
            print(f"  ! Error parsing ytInitialData: {e}")

    if yt_data:
        # Extract videoDetails (usually most reliable)
        try:
            video_details = yt_data.get('videoDetails', {})
            if data['title'] == "N/A" and 'title' in video_details:
                data['title'] = video_details['title']
            if 'thumbnail' in video_details and 'thumbnails' in video_details['thumbnail']:
                data['thumbnail'] = video_details['thumbnail']['thumbnails'][-1]['url']  # Get highest quality
        except (KeyError, IndexError, TypeError):
            pass

        # Extract engagement data
        try:
            contents = yt_data['contents']['twoColumnWatchNextResults']['results']['results']['contents']
            
            # Find videoPrimaryInfoRenderer
            primary_info = None
            for content in contents:
                if 'videoPrimaryInfoRenderer' in content:
                    primary_info = content['videoPrimaryInfoRenderer']
                    break
            
            if primary_info:
                # Extract views and date
                try:
                    view_count = primary_info.get('viewCount', {})
                    if 'videoViewCountRenderer' in view_count:
                        views_text = view_count['videoViewCountRenderer']['viewCount'].get('simpleText', 'N/A')
                        data['views'] = views_text
                    elif 'simpleText' in view_count:
                        data['views'] = view_count['simpleText']
                except (KeyError, TypeError):
                    pass
                
                try:
                    date_text = primary_info.get('dateText', {}).get('simpleText', 'N/A')
                    data['posted_date'] = date_text
                except (KeyError, TypeError):
                    pass
                
                # Extract likes (complex nested structure, search recursively)
                try:
                    for like_data in find_key_in_dict(primary_info, 'accessibilityText'):
                        if isinstance(like_data, str) and 'like' in like_data.lower():
                            # Extract number from text like "12K likes"
                            match = re.search(r'([\d,]+(?:\.\d+)?[KMB]?)\s*like', like_data, re.IGNORECASE)
                            if match:
                                data['likes'] = match.group(1)
                                break
                except Exception:
                    pass
        except (KeyError, IndexError, TypeError):
            pass
        
        # Extract comments count
        try:
            for comment_data in find_key_in_dict(yt_data, 'commentCount'):
                if isinstance(comment_data, dict) and 'simpleText' in comment_data:
                    data['comments'] = comment_data['simpleText']
                    break
        except Exception:
            pass

    # --- Strategy 3: Fallback to Direct HTML Selectors ---
    if data['views'] == "N/A" or data['likes'] == "N/A":
        try:
            # Try to find view count in HTML
            view_elem = soup.find('span', class_='view-count')
            if view_elem and data['views'] == "N/A":
                data['views'] = view_elem.get_text(strip=True)
        except Exception:
            pass
    
    if data['comments'] == "N/A":
        try:
            comments_elem = soup.find('yt-formatted-string', class_='count-text')
            if comments_elem:
                data['comments'] = comments_elem.get_text(strip=True)
        except Exception:
            pass
    
    # --- Strategy 4: Use Selenium to get visible text (last resort) ---
    if driver and data['title'] == "N/A":
        try:
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            
            title_elem = WebDriverWait(driver, 5).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "h1.ytd-watch-metadata yt-formatted-string"))
            )
            data['title'] = title_elem.text
        except Exception:
            pass

    return data

# ==============================================================================
# --- MAIN SCRAPER LOGIC ---
# ==============================================================================

def get_driver():
    """Initialize and return a Firefox driver with improved error handling"""
    try:
        print("  > Installing/updating GeckoDriver...")
        service = Service(GeckoDriverManager().install())
        
        print("  > Configuring Firefox options...")
        options = webdriver.FirefoxOptions()
        # options.add_argument("--headless") # Optional: uncomment for headless
        
        # Add preferences to avoid detection and improve stability
        options.set_preference("dom.webdriver.enabled", False)
        options.set_preference("useAutomationExtension", False)
        
        print("  > Starting Firefox browser...")
        driver = webdriver.Firefox(service=service, options=options)
        
        print("  > Setting page load timeout (60 seconds)...")
        driver.set_page_load_timeout(60)
        
        print("  > Firefox driver ready!")
        return driver
    except Exception as e:
        print(f"\n[ERROR] Failed to initialize Firefox driver: {e}")
        print("\nTroubleshooting tips:")
        print("1. Ensure Firefox browser is installed")
        print("2. Check if any antivirus is blocking the driver")
        print("3. Try running as administrator")
        return None

# 1. SETUP
print("\n" + "="*70)
print("YOUTUBE SCRAPER INITIALIZATION")
print("="*70)

channel_url = "https://www.youtube.com/@RodneyAtkinsOfficial"
print(f"\nTarget Channel: {channel_url}")

# 2. INITIALIZE THE MAIN DATA STRUCTURE
channel_data = {
    "author_name": "N/A",
    "total_subscribers": "N/A",
    "total_videos": "N/A",
    "videos": []
}

# Setup database first
print("\n[1/3] Setting up database...")
setup_database()
print("[OK] Database setup complete")

# Initialize driver
print("\n[2/3] Initializing Firefox WebDriver...")
print("(This may take a moment while downloading/updating GeckoDriver)")
driver = get_driver()

if not driver:
    print("\n[CRITICAL ERROR] Failed to initialize Firefox driver!")
    print("Please ensure Firefox is installed on your system.")
    exit(1)

print("[OK] Firefox driver initialized successfully")
print("\n[3/3] Starting scraping process...")


def scroll_to_load_posts(driver, max_scrolls=200):
    """Scroll down to load more posts until no new content or limit reached."""
    try:
        last_height = driver.execute_script("return document.documentElement.scrollHeight")
        consecutive_no_change = 0
        
        for i in range(max_scrolls):
            # Try multiple scrolling techniques
            driver.execute_script("window.scrollTo(0, document.documentElement.scrollHeight);")
            time.sleep(1)
            driver.execute_script("window.scrollBy(0, 1000);") # Small nudge
            
            print(f"Scroll {i+1}/{max_scrolls} — waiting for content...")
            time.sleep(3) # Wait for load
            
            new_height = driver.execute_script("return document.documentElement.scrollHeight")
            
            # Check if we've reached the bottom
            if new_height == last_height:
                consecutive_no_change += 1
                print(f"  > No height change ({consecutive_no_change}/3)...")
                
                # Try more aggressive wait/scroll if stuck
                if consecutive_no_change >= 3:
                    print("Reached end of page (no new content loaded after 3 attempts).")
                    break
                
                # Wait longer before next retry
                time.sleep(5)
            else:
                consecutive_no_change = 0
            
            last_height = new_height
            
    except Exception as e:
        print(f"Error during scrolling: {e}")


try:
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.support import expected_conditions as EC
    
    # 3. SCRAPE CHANNEL-LEVEL INFORMATION
    print(f"\n{'='*70}")
    print(f"STEP 1: SCRAPING CHANNEL INFORMATION")
    print(f"{'='*70}\n")
    print(f"Navigating to: {channel_url}")
    
    try:
        driver.get(channel_url)
        print("[OK] Page requested")
    except Exception as e:
        print(f"[ERROR] Failed to load page: {e}")
        raise
    
    # Wait for channel page to load
    print("Waiting for channel page to load...")
    try:
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.TAG_NAME, "ytd-page-header-renderer"))
        )
        print("[OK] Channel page loaded successfully")
    except Exception as e:
        print(f"[WARNING] Timeout waiting for channel header: {e}")
        print("[INFO] Attempting to continue anyway...")
    
    print("Parsing channel page HTML...")
    soup = BeautifulSoup(driver.page_source, 'html.parser')
    yt_initial_data = None
    
    # Find and parse ytInitialData from the channel page
    for script in soup.find_all('script'):
        if script.string and 'ytInitialData' in script.string:
            match = re.search(r'var ytInitialData = ({.*?});', script.string, re.DOTALL)
            if match:
                json_string = match.group(1)
                try:
                    yt_initial_data = json.loads(json_string)
                    break
                except json.JSONDecodeError as e:
                    print(f"Error decoding JSON for channel: {e}")

    if yt_initial_data:
        # Extract data using the known JSON paths
        try:
            metadata_parts = yt_initial_data['header']['pageHeaderRenderer']['content']['pageHeaderViewModel']['metadata']['contentMetadataViewModel']['metadataRows'][1]['metadataParts']
            channel_data['total_subscribers'] = metadata_parts[0]['text']['content']
            channel_data['total_videos'] = metadata_parts[1]['text']['content']
            
            author_name = yt_initial_data['header']['pageHeaderRenderer']['content']['pageHeaderViewModel']['title']['dynamicTextViewModel']['text']['content']
            channel_data['author_name'] = author_name
        except (KeyError, IndexError):
            print("Could not find channel metadata in JSON. Check the JSON path.")

    # 4. SCRAPE VIDEO-LEVEL INFORMATION
    print(f"\nNavigating to channel videos page: {channel_url}/videos")
    driver.get(f"{channel_url}/videos")
    
    # Wait for videos tab to load
    try:
        WebDriverWait(driver, 15).until(
            EC.presence_of_element_located((By.TAG_NAME, "ytd-rich-item-renderer"))
        )
        print("[OK] Videos page loaded")
    except Exception as e:
        print(f"[WARNING] Timeout waiting for videos page: {e}")
    
    # Scroll sufficiently to get all videos
    print("\nScrolling to load all videos...")
    scroll_to_load_posts(driver, max_scrolls=200) # Increased scrolls to ensure all videos
    print("[OK] Finished scrolling")

    soup_videos = BeautifulSoup(driver.page_source, 'html.parser')
    all_videos_renderers = soup_videos.find_all('ytd-rich-item-renderer')

    if not all_videos_renderers:
        print("No video renderers found. YouTube may have changed its page structure.")
    print(f"Found renderers: {len(all_videos_renderers)}")
    
    # Collect video links first to avoid stale elements if we restart driver
    video_links = []
    seen_links = set()
    for renderer in all_videos_renderers:
        try:
            link_ele = renderer.find('a', id='video-title-link')
            if not link_ele:
                link_ele = renderer.find('a', href=True)
                
            if link_ele and '/watch' in link_ele['href']:
                video_path = link_ele['href']
                full_link = f"https://www.youtube.com{video_path}"
                if full_link not in seen_links:
                    video_links.append(full_link)
                    seen_links.add(full_link)
        except:
            pass

    max_videos_to_scrape = 5000 # Set high limit to get everything
    print(f"Found {len(video_links)} unique video links. Will scrape all.")
    
    # Loop through videos
    scraped_count = 0
    skipped_count = 0
    
    for i, video_link in enumerate(video_links[:max_videos_to_scrape]):
        print(f"\n{'='*70}")
        print(f"[{i+1}/{len(video_links)}] Processing video...")
        print(f"URL: {video_link}")
        
        # Ensure driver is alive
        if driver is None:
            print("  > Restarting driver...")
            driver = get_driver()
            if not driver:
                print("  [ERROR] Could not restart driver. Skipping video.")
                skipped_count += 1
                continue

        try:
            driver.get(video_link)
            
            # Wait for video page to load with multiple indicators
            page_loaded = False
            try:
                # Wait for title to appear
                WebDriverWait(driver, 20).until(
                    EC.presence_of_element_located((By.CSS_SELECTOR, "h1.ytd-watch-metadata"))
                )
                # Additional wait for engagement metrics to load
                WebDriverWait(driver, 5).until(
                    EC.presence_of_element_located((By.ID, "info-contents"))
                )
                page_loaded = True
                print("  [OK] Page loaded successfully")
            except Exception as e:
                print(f"  [WARNING] Timeout waiting for page elements: {e}")
                print("  [INFO] Attempting extraction anyway...")
            
            # Get page source and extract data
            soup_video = BeautifulSoup(driver.page_source, 'html.parser')
            
            # Extract data for the current video (pass driver for fallback)
            video_details = extract_video_data(soup_video, driver)
            
            # Add the URL to the video details
            video_details['video_url'] = video_link
            
            # Append the video's dictionary to our main list
            channel_data['videos'].append(video_details)
            
            # Log extracted data
            title = video_details.get('title', 'N/A')
            views = video_details.get('views', 'N/A')
            likes = video_details.get('likes', 'N/A')
            comments = video_details.get('comments', 'N/A')
            date = video_details.get('posted_date', 'N/A')
            
            scraped_count += 1
            print(f"  [SUCCESS] Scraped video #{scraped_count}")
            print(f"    Title: {title[:50]}{'...' if len(title) > 50 else ''}")
            print(f"    Views: {views} | Likes: {likes} | Comments: {comments}")
            print(f"    Date: {date}")

        except Exception as e:
            print(f"  [ERROR] Failed to process video: {e}")
            skipped_count += 1
            
            # Check if session died
            if "session" in str(e).lower() or "connection" in str(e).lower():
                print("  > Driver session crashed. Will restart on next iteration.")
                try:
                    driver.quit()
                except:
                    pass
                driver = None # Force restart next loop
            continue
    
    print(f"\n{'='*70}")
    print(f"[SUMMARY] Total scraped: {scraped_count}, Skipped: {skipped_count}")
    print(f"{'='*70}\n")



finally:
    # 5. CLEAN UP
    if driver:
        driver.quit()

# 6. PREPARE DATA FOR DATABASE
# Convert YouTube data to match database schema
author_name = channel_data['author_name']
channel_url = channel_url
subscribers = channel_data['total_subscribers']
total_videos = channel_data['total_videos']

# Process videos data for database
posts_data = []
for video in channel_data['videos']:
    # Format numbers (remove K/M/B if needed, or keep as string)
    # The database schema expects TEXT, so we can store the raw strings or formatted ones
    # For consistency with previous data, let's keep them as is or clean them slightly
    
    # Parse and format the post date
    post_date_str = video['posted_date']
    if post_date_str.lower() != 'n/a':
        parsed_date = parse_youtube_date(post_date_str)
        formatted_date = parsed_date.strftime("%d %B %Y")
    else:
        formatted_date = ''
    
    # Create post data dictionary
    post_data = {
        'post_link': video['video_url'],
        'thumbnail_img': video['thumbnail'],
        'post_caption': video['title'],
        'total_likes': video['likes'],
        'total_comments': video['comments'],
        'total_shares': 'N/A',  # YouTube doesn't have shares count
        'total_views': video['views'],
        'post_date': formatted_date
    }
    
    posts_data.append(post_data)

# 7. SAVE DATA TO DATABASE
save_to_database(
    author_name=author_name,
    channel_url=channel_url,
    subscribers=subscribers,
    total_videos=total_videos,
    posts_data=posts_data
)

# Print summary
print(f"Scraped {len(posts_data)} videos from {author_name} ({subscribers} subscribers)")