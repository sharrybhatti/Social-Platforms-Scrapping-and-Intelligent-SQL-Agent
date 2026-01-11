import re
import time
import sqlite3
from datetime import datetime, timedelta
from DrissionPage import ChromiumPage
from bs4 import BeautifulSoup

# --- Database Configuration ---
DB_NAME = "separate_media_db.db"

# --- Database Functions ---
def setup_database():
    """Create tiktok_data table if it doesn't exist"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Create TikTok data table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS tiktok_data (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        account_name TEXT,
        account_url TEXT,
        followers TEXT,
        followings TEXT,
        total_posts TEXT,
        video_url TEXT UNIQUE,
        video_title TEXT,
        thumbnail_img TEXT,
        likes TEXT,
        comments TEXT,
        shares TEXT,
        post_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    conn.commit()
    conn.close()
    print("[SUCCESS] Database setup complete - using separate_media_db.db")

def save_to_database(account_name, account_url, followers, followings, total_posts, posts_data):
    """Save or update scraped TikTok data to database"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    inserted_count = 0
    updated_count = 0
    
    # Process each post
    for post in posts_data:
        # Check if video already exists
        cursor.execute("SELECT id FROM tiktok_data WHERE video_url = ?", (post['post_link'],))
        existing = cursor.fetchone()
        
        if existing:
            # Update existing video
            cursor.execute('''
            UPDATE tiktok_data 
            SET account_name = ?, account_url = ?, followers = ?, followings = ?, 
                total_posts = ?, video_title = ?, thumbnail_img = ?, likes = ?, 
                comments = ?, shares = ?, post_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE video_url = ?
            ''', (
                account_name, account_url, followers, followings, total_posts,
                post['post_caption'], post['thumbnail_img'], post['total_likes'],
                post['total_comments'], post['total_shares'], post.get('post_date', ''),
                post['post_link']
            ))
            updated_count += 1
            print(f"  [UPDATED] Video: {post['post_link'][:50]}...")
        else:
            # Insert new video
            cursor.execute('''
            INSERT INTO tiktok_data 
            (account_name, account_url, followers, followings, total_posts, 
             video_url, video_title, thumbnail_img, likes, comments, shares, post_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                account_name, account_url, followers, followings, total_posts,
                post['post_link'], post['post_caption'], post['thumbnail_img'],
                post['total_likes'], post['total_comments'], post['total_shares'],
                post.get('post_date', '')
            ))
            inserted_count += 1
            print(f"  [INSERTED] Video: {post['post_link'][:50]}...")
    
    conn.commit()
    conn.close()
    
    print(f"\n[SUCCESS] Saved to database: {inserted_count} new videos, {updated_count} updated")
    return inserted_count, updated_count

# --- TikTok Scraper Functions ---
def parse_tiktok_time(time_str):
    """Parse various TikTok time formats and return a datetime object"""
    time_str = time_str.strip().lower()
    
    # Handle "just now" or similar terms
    if time_str in ['just now', 'now', 'recently']:
        return datetime.now()
    
    # Handle "yesterday"
    elif time_str == 'yesterday':
        return datetime.now() - timedelta(days=1)
    
    # Handle "tomorrow"
    elif time_str == 'tomorrow':
        return datetime.now() + timedelta(days=1)
    
    # Handle "today"
    elif time_str == 'today':
        return datetime.now()
    
    # Handle relative time formats (e.g., "5d ago", "3h ago", "10m ago", "2w ago")
    relative_match = re.match(r'(\d+)\s*(d|h|m|w|y)\s*ago', time_str)
    if relative_match:
        value = int(relative_match.group(1))
        unit = relative_match.group(2)
        
        if unit == 'd':  # days
            return datetime.now() - timedelta(days=value)
        elif unit == 'h':  # hours
            return datetime.now() - timedelta(hours=value)
        elif unit == 'm':  # minutes
            return datetime.now() - timedelta(minutes=value)
        elif unit == 'w':  # weeks
            return datetime.now() - timedelta(weeks=value)
        elif unit == 'y':  # years
            return datetime.now() - timedelta(days=value*365)
    
    # Handle formats like "5 days ago", "3 hours ago", "10 minutes ago"
    full_relative_match = re.match(r'(\d+)\s+(days?|hours?|minutes?|weeks?|years?)\s+ago', time_str)
    if full_relative_match:
        value = int(full_relative_match.group(1))
        unit_word = full_relative_match.group(2)
        
        if 'day' in unit_word:
            return datetime.now() - timedelta(days=value)
        elif 'hour' in unit_word:
            return datetime.now() - timedelta(hours=value)
        elif 'minute' in unit_word:
            return datetime.now() - timedelta(minutes=value)
        elif 'week' in unit_word:
            return datetime.now() - timedelta(weeks=value)
        elif 'year' in unit_word:
            return datetime.now() - timedelta(days=value*365)
    
    # Handle date formats like "11-12" (assuming MM-DD or DD-MM)
    date_match = re.match(r'(\d{1,2})-(\d{1,2})$', time_str)
    if date_match:
        first_num = int(date_match.group(1))
        second_num = int(date_match.group(2))
        year = datetime.now().year
        
        # Try MM-DD format first
        try:
            if 1 <= first_num <= 12:  # Valid month
                return datetime(year, first_num, second_num)
        except ValueError:
            pass
        
        # Try DD-MM format
        try:
            if 1 <= second_num <= 12:  # Valid month
                return datetime(year, second_num, first_num)
        except ValueError:
            pass
    
    # Handle month names like "Oct 12", "12 Oct", "October 12"
    month_match = re.match(r'(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*', time_str)
    if not month_match:
        month_match = re.match(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})', time_str)
    
    if month_match:
        month_dict = {
            'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
            'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
        }
        
        if len(month_match.groups()) == 2:
            # Determine which group is month and which is day
            if month_match.group(1).lower() in month_dict:
                month = month_dict[month_match.group(1).lower()]
                day = int(month_match.group(2))
            else:
                month = month_dict[month_match.group(2).lower()]
                day = int(month_match.group(1))
            
            year = datetime.now().year
            try:
                return datetime(year, month, day)
            except ValueError:
                pass
    
    # Handle ISO date format "2023-10-12"
    iso_match = re.match(r'(\d{4})-(\d{1,2})-(\d{1,2})', time_str)
    if iso_match:
        try:
            return datetime(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
        except ValueError:
            pass
    
    # If no format matches, return current date as fallback
    return datetime.now()

def extract_and_convert_time(soup):
    """Extract time from HTML and convert to desired format"""
    # Find the time element
    time_ele = soup.find('span', {'data-e2e': 'browser-nickname'})
    
    if time_ele:
        # Get all spans within the element
        spans = time_ele.find_all('span')
        
        # The time is usually in the last span
        if spans:
            time_span = spans[-1]
            time_text = time_span.get_text(strip=True)
            
            # Parse the time string
            parsed_date = parse_tiktok_time(time_text)
            
            # Format as "27 October 2025" style (using actual parsed date)
            formatted_date = parsed_date.strftime("%d %B %Y")
            
            return formatted_date
    
    return None

def convert_followers_to_number(followers_str):
    """
    Convert a followers string to a numerical value, returning int when possible.
    """
    followers_str = followers_str.strip().upper()
    
    if followers_str.endswith('K'):
        number = float(followers_str[:-1]) * 1000
    elif followers_str.endswith('M'):
        number = float(followers_str[:-1]) * 1000000
    elif followers_str.endswith('B'):
        number = float(followers_str[:-1]) * 1000000000
    else:
        number = float(followers_str)
    
    # Return int if no decimal part, otherwise float
    return int(number) if number.is_integer() else number

def extract_tiktok_post_info(soup, post_link, thumbnail_img, post_caption):
    """Extract post information from TikTok post page"""
    result = {
        'post_link': post_link,
        'thumbnail_img': thumbnail_img,
        'post_caption': post_caption,
        'total_likes': '0',
        'total_comments': '0',
        'total_shares': '0',
        'post_date': ''
    }
    
    # Extract post metrics
    post_likes_ele = soup.find('strong', {'data-e2e': 'like-count'})
    if post_likes_ele:
        result['total_likes'] = post_likes_ele.text
    
    post_comments_ele = soup.find('strong', {'data-e2e': 'comment-count'})
    if post_comments_ele:
        result['total_comments'] = post_comments_ele.text
    
    post_shares_ele = soup.find('strong', {'data-e2e': 'share-count'})
    if post_shares_ele:
        result['total_shares'] = post_shares_ele.text
    
    # Extract post date
    posted_date = extract_and_convert_time(soup)
    if posted_date:
        result['post_date'] = posted_date
    
    return result

# --- Main Execution ---
# Setup database first
setup_database()

# Initialize TikTok scraper
print("Launching browser...")
page = ChromiumPage()
print("Opening TikTok page...")
page.get('https://www.tiktok.com/@rodneyatkinsmusic?lang=en')

# Wait for potential CAPTCHA or initial load
print("Waiting for page load (10 seconds)... PLEASE SOLVE CAPTCHA IF VISIBLE")
time.sleep(10)

# Check if we need to verify human
if "Verify to continue" in page.html:
    print("CAPTCHA detected! Please solve it manually in the browser window.")
    input("Press Enter after solving CAPTCHA...")

num_scrolls = 5
scroll_distance = 800 # Scroll down 800 pixels each time
scroll_pause_time = 3 # Increased wait time

print(f"Starting to scroll {num_scrolls} times...")
for j in range(num_scrolls):
    # Scroll down
    page.scroll.down(scroll_distance)
    
    # Wait for new videos to load
    print(f"Scroll #{j+1}...")
    time.sleep(scroll_pause_time)

print("Scrolling finished.")

soup = BeautifulSoup(page.html, 'html.parser')

# Extract profile data - Try multiple selectors
profile_img_link = ''
profile_img = soup.find('img', {'class': lambda x: x and 'ImgAvatar' in x})
if not profile_img:
    profile_img = soup.find('img', {'alt': lambda x: x and 'avatar' in x.lower()})
if profile_img:
    profile_img_link = profile_img.get('src', '')

profile_name = 'Unknown'
profile_name_ele = soup.find('h2', {'data-e2e':'user-subtitle'})
if not profile_name_ele:
    profile_name_ele = soup.find('h1', {'data-e2e':'user-title'})
if profile_name_ele:
    profile_name = profile_name_ele.text.strip()

# Stats
following = '0'
following_ele = soup.find('strong', {'data-e2e': 'following-count'})
if following_ele:
    following = following_ele.text

followers = '0'
followers_ele = soup.find('strong', {'data-e2e': 'followers-count'})
if followers_ele:
    followers = followers_ele.text

total_likes = '0'
likes_ele = soup.find('strong', {'data-e2e': 'likes-count'})
if likes_ele:
    total_likes = likes_ele.text

print(f"Profile: {profile_name}")
print(f"Followers: {followers}, Following: {following}, Likes: {total_likes}")

# Extract posts data - Try multiple selectors
# 1. Standard data-e2e
total_posts = soup.find_all('div', {'data-e2e':'user-post-item'})

# 2. If not found, try finding links that look like video posts
if not total_posts:
    print("Standard post selector failed. Trying fallback selectors...")
    # Look for anchor tags with video pattern in href
    video_links = soup.find_all('a', href=re.compile(r'/video/\d+'))
    # Deduplicate based on href
    seen_links = set()
    total_posts = []
    for link in video_links:
        if link['href'] not in seen_links:
            seen_links.add(link['href'])
            # Create a mock object structure to match expected format or just use the link
            total_posts.append(link)

print(f"Found {len(total_posts)} posts")

all_posts_data = []

for i in range(0, len(total_posts)):
    try:
        # Handle different element types from selectors
        if hasattr(total_posts[i], 'find'):
            post_link_ele = total_posts[i].find('a')
            # If the element itself is the link (fallback method)
            if not post_link_ele and total_posts[i].name == 'a':
                post_link_ele = total_posts[i]
        else:
            post_link_ele = total_posts[i] if total_posts[i].name == 'a' else None

        if not post_link_ele:
            continue
            
        post_link = post_link_ele.get('href')
        if not post_link.startswith('http'):
            post_link = 'https://www.tiktok.com' + post_link
            
        print(f"[{i+1}/{len(total_posts)}] Processing post: {post_link}")
        
        # Try to get image/caption from listing page
        img_ele = total_posts[i].find('img') if hasattr(total_posts[i], 'find') else None
        post_img_link = img_ele.get('src', '') if img_ele else ''
        post_caption = img_ele.get('alt', '') if img_ele else ''
        
        # Navigate to post page
        page.get(post_link)
        time.sleep(3) # Wait for load
        
        # Handle login popup if it appears
        try:
            close_btn = page.ele('css:div[data-e2e="modal-close-inner-button"]', timeout=2)
            if close_btn:
                close_btn.click()
                print("Closed login popup")
        except:
            pass
            
        # Verify human check
        if "Verify to continue" in page.html:
            print("CAPTCHA on video page! Pausing for manual fix...")
            time.sleep(10) # Give user time to see
        
        soup2 = BeautifulSoup(page.html, 'html.parser')
        
        # Extract post information
        post_info = extract_tiktok_post_info(soup2, post_link, post_img_link, post_caption)
        
        # Only add if we got a valid post link
        if post_info['post_link']:
            # If caption was missing from list page, try to find it on detail page
            if not post_info['post_caption']:
                desc_ele = soup2.find('div', {'data-e2e': 'video-desc'})
                if desc_ele:
                    post_info['post_caption'] = desc_ele.text.strip()
            
            all_posts_data.append(post_info)
            print(f"  > Scraped: {post_info.get('post_caption', '')[:30]}... ({post_info.get('total_likes')} likes)")
        else:
            print(f"Skipping post {i+1} - validation failed")
            
    except Exception as e:
        print(f"Error processing post {i}: {e}")
        continue

# Save data to database
account_url = "https://www.tiktok.com/@rodneyatkinsmusic?lang=en"
inserted, updated = save_to_database(
    account_name=profile_name,
    account_url=account_url,
    followers=followers,
    followings=following,
    total_posts=str(len(all_posts_data)),
    posts_data=all_posts_data
)

# Verify saved data
conn = sqlite3.connect(DB_NAME)
cursor = conn.cursor()

cursor.execute("SELECT COUNT(*) FROM tiktok_data")
saved_count = cursor.fetchone()[0]
print(f"\n[VERIFICATION] Total TikTok videos in database: {saved_count}")

conn.close()
page.close()

# Print summary
print(f"\n{'='*70}")
print(f"TIKTOK SCRAPING COMPLETE")
print(f"{'='*70}")
print(f"Account: {profile_name} (@rodneyatkinsmusic)")
print(f"Followers: {followers}")
print(f"Following: {following}")
print(f"Videos Scraped: {len(all_posts_data)}")
print(f"Database: {DB_NAME}")
print(f"{'='*70}")