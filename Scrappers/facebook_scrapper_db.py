import re
import time
import sqlite3
import os

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.chrome.options import Options
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from selenium.webdriver.firefox.service import Service

# --- Database Configuration ---
DB_NAME = "social_media_data.db"

# --- Database Functions ---
def setup_database():
    """Create database and tables if they don't exist and update schema if needed"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Create authors table (general author information)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS authors (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_name TEXT UNIQUE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # Create platforms table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS platforms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        platform_name TEXT UNIQUE,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )
    ''')
    
    # Create author_platforms table (links authors to platforms)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS author_platforms (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_id INTEGER,
        platform_id INTEGER,
        platform_handle TEXT,
        followers TEXT,
        followings TEXT,
        total_posts TEXT,
        platform_url TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (author_id) REFERENCES authors (id),
        FOREIGN KEY (platform_id) REFERENCES platforms (id),
        UNIQUE(author_id, platform_id)
    )
    ''')
    
    # Create posts table (posts from all platforms)
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS posts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_platform_id INTEGER,
        post_link TEXT UNIQUE,
        thumbnail_img TEXT,
        post_caption TEXT,
        total_likes TEXT,
        total_comments TEXT,
        total_shares TEXT,
        post_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (author_platform_id) REFERENCES author_platforms (id)
    )
    ''')
    
    # --- Schema Update Section ---
    # This section adds new columns to existing tables if they don't exist
    
    # Check and add 'total_comments' to posts table
    cursor.execute("PRAGMA table_info(posts)")
    columns = [column[1] for column in cursor.fetchall()]
    if 'total_comments' not in columns:
        cursor.execute("ALTER TABLE posts ADD COLUMN total_comments TEXT")
        print("Schema updated: Added 'total_comments' to posts table.")

    # Check and add 'total_shares' to posts table
    if 'total_shares' not in columns:
        cursor.execute("ALTER TABLE posts ADD COLUMN total_shares TEXT")
        print("Schema updated: Added 'total_shares' to posts table.")
    
    # Check and add 'post_date' to posts table
    if 'post_date' not in columns:
        cursor.execute("ALTER TABLE posts ADD COLUMN post_date TEXT")
        print("Schema updated: Added 'post_date' to posts table.")
    
    # Initialize platforms if they don't exist
    platforms = ['Instagram', 'Facebook', 'TikTok', 'YouTube']
    for platform in platforms:
        cursor.execute("INSERT OR IGNORE INTO platforms (platform_name) VALUES (?)", (platform,))
    
    conn.commit()
    conn.close()

def get_author_id(author_name):
    """Get author ID by name, or create if not exists"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM authors WHERE author_name = ?", (author_name,))
    result = cursor.fetchone()
    
    if result:
        author_id = result[0]
    else:
        cursor.execute("INSERT INTO authors (author_name) VALUES (?)", (author_name,))
        author_id = cursor.lastrowid
        print(f"Created new author: {author_name} (ID: {author_id})")
    
    conn.commit()
    conn.close()
    return author_id

def get_platform_id(platform_name):
    """Get platform ID by name"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM platforms WHERE platform_name = ?", (platform_name,))
    result = cursor.fetchone()
    
    conn.close()
    return result[0] if result else None

def get_author_platform_id(author_id, platform_id):
    """Get author_platform ID, or None if not exists"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM author_platforms WHERE author_id = ? AND platform_id = ?", 
                  (author_id, platform_id))
    result = cursor.fetchone()
    
    conn.close()
    return result[0] if result else None

def get_post_id(post_link):
    """Get post ID by link, or None if not exists"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("SELECT id FROM posts WHERE post_link = ?", (post_link,))
    result = cursor.fetchone()
    
    conn.close()
    return result[0] if result else None

def save_to_database(author_name, platform_name, platform_handle, platform_url, 
                     author_data, posts_data):
    """Save or update scraped data to database"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Get or create author
    author_id = get_author_id(author_name)
    
    # Get platform ID
    platform_id = get_platform_id(platform_name)
    
    # Check if author_platform relationship exists
    author_platform_id = get_author_platform_id(author_id, platform_id)
    
    if author_platform_id:
        # Update existing author_platform
        cursor.execute('''
        UPDATE author_platforms 
        SET platform_handle = ?, followers = ?, followings = ?, total_posts = ?, 
            platform_url = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        ''', (
            platform_handle,
            author_data['followers'],
            author_data['followings'],
            author_data['post'],
            platform_url,
            author_platform_id
        ))
        print(f"Updated {platform_name} account for {author_name} (ID: {author_platform_id})")
    else:
        # Insert new author_platform
        cursor.execute('''
        INSERT INTO author_platforms (author_id, platform_id, platform_handle, followers, 
                                     followings, total_posts, platform_url)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            author_id,
            platform_id,
            platform_handle,
            author_data['followers'],
            author_data['followings'],
            author_data['post'],
            platform_url
        ))
        author_platform_id = cursor.lastrowid
        print(f"Added new {platform_name} account for {author_name} (ID: {author_platform_id})")
    
    # Process posts
    for post in posts_data:
        post_id = get_post_id(post['post_link'])
        
        if post_id:
            # Update existing post
            cursor.execute('''
            UPDATE posts 
            SET thumbnail_img = ?, post_caption = ?, total_likes = ?, total_comments = ?, 
                total_shares = ?, post_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            ''', (
                post['thumbnail_img'],
                post['post_caption'],
                post['total_likes'],
                post['total_comments'],
                post['total_shares'],
                post.get('posted_on', ''),  # Use .get() with default value
                post_id
            ))
            print(f"Updated post {post['post_link']} (ID: {post_id})")
        else:
            # Insert new post
            cursor.execute('''
            INSERT INTO posts (author_platform_id, post_link, thumbnail_img, post_caption, 
                              total_likes, total_comments, total_shares, post_date)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                author_platform_id,
                post['post_link'],
                post['thumbnail_img'],
                post['post_caption'],
                post['total_likes'],
                post['total_comments'],
                post['total_shares'],
                post.get('posted_on', '')  # Use .get() with default value
            ))
            print(f"Added new post {post['post_link']}")
    
    conn.commit()
    conn.close()
    print(f"Data saved to database. Author-Platform ID: {author_platform_id}")

# --- Scraper Functions ---
def extract_facebook_post_info(html):
    soup = html

    result = {
        'post_link': '',  # Added this field
        'thumbnail_img': '',  # Added this field
        'post_caption': '',  # Changed from 'caption'
        'total_likes': '0',  # Changed from 'likes'
        'total_comments': '0',  # Changed from 'comments'
        'total_shares': '0',  # Changed from 'shares'
        'media_links': []  # Kept this field
    }
    
    # Extract post link
    post_link_elem = soup.find('a', href=True)
    if post_link_elem and post_link_elem['href'].startswith('https://www.facebook.com'):
        result['post_link'] = post_link_elem['href']
    
    # Extract thumbnail image (first image found)
    img_elem = soup.find('img', src=True)
    if img_elem and 'scontent' in img_elem['src']:
        result['thumbnail_img'] = img_elem['src']
    
    # Extract caption
    caption_div = soup.find('div', {'data-ad-rendering-role': 'story_message'})
    if caption_div:
        caption_span = caption_div.find('span', class_=re.compile(r'x193iq5w'))
        if caption_span:
            result['post_caption'] = caption_span.get_text(strip=True)
    
    # Extract stats (likes, comments, shares)
    stats_container = soup.find('div', class_=re.compile(r'xabvvm4'))
    if stats_container:
        stat_divs = stats_container.find_all('div', class_=re.compile(r'x9f619.*x1n2onr6'))
        
        for div in stat_divs:
            text = div.get_text(strip=True)
            if 'All reactions:' in text:
                match = re.search(r'All reactions:\s*([\d.,]+[KkMm]?)', text)
                if match:
                    likes_str = match.group(1)
                    result['total_likes'] = likes_str
            elif 'comments' in text:
                match = re.search(r'(\d+)\s*comments', text)
                if match:
                    result['total_comments'] = match.group(1)
            elif 'shares' in text:
                match = re.search(r'(\d+)\s*shares', text)
                if match:
                    result['total_shares'] = match.group(1)
    
    # Extract media links
    for img in soup.find_all('img', src=True):
        src = img['src']
        if src.startswith('http') and 'scontent' in src:
            result['media_links'].append(src)
    
    for video in soup.find_all('video', src=True):
        src = video['src']
        if src.startswith('http'):
            result['media_links'].append(src)
    
    # If we don't have a post_link but have media links, use the first media link as post_link
    if not result['post_link'] and result['media_links']:
        result['post_link'] = result['media_links'][0]
    
    # If we don't have a thumbnail_img but have media links, use the first media link as thumbnail_img
    if not result['thumbnail_img'] and result['media_links']:
        result['thumbnail_img'] = result['media_links'][0]
    
    return result

def scroll_to_load_posts(driver, scrolls=2):
    """Scroll down to load more posts."""
    for i in range(scrolls):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        print(f"Scroll {i+1}/{scrolls} — waiting for content...")
        time.sleep(30)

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
        return int(num_str.replace(',', ''))

def parse_facebook_date(date_str):
    """Convert Facebook date string to datetime object"""
    date_str = date_str.strip().lower()
    now = datetime.now()
    
    # Handle relative dates
    if "just now" in date_str:
        return now
    elif "yesterday" in date_str:
        return now - timedelta(days=1)
    elif "today" in date_str:
        return now
    elif "ago" in date_str:
        # Extract number and unit from strings like "2 days ago"
        match = re.match(r'(\d+)\s+(minute|hour|day|week|month|year)s?\s+ago', date_str)
        if match:
            num = int(match.group(1))
            unit = match.group(2)
            
            if unit == 'minute':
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
        match = re.match(r'(a|an)\s+(minute|hour|day|week|month|year)s?\s+ago', date_str)
        if match:
            unit = match.group(2)
            if unit == 'minute':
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
    
    # Handle absolute dates (e.g., "14 November at 01:01")
    try:
        # Try parsing with time first
        dt = datetime.strptime(date_str, "%d %B at %H:%M")
        # Adjust year if needed
        if dt > now:
            dt = dt.replace(year=now.year - 1)
        return dt
    except ValueError:
        try:
            # Try parsing without time
            dt = datetime.strptime(date_str, "%d %B")
            # Adjust year if needed
            if dt > now:
                dt = dt.replace(year=now.year - 1)
            return dt
        except ValueError:
            # Fallback to current date if parsing fails
            return now


# Load environment variables from .env file
load_dotenv()

# Instagram credentials
EMAIL = os.getenv("facebook_email")
PASSWORD = os.getenv("facebook_password")

PAGE_URL = "https://www.facebook.com/rodneyatkins/" # The target page URL

# --- Main Execution ---
# Setup database first
setup_database()

# --- Selenium Setup ---
gecko_driver_path = r'geckodriver.exe' 

time.sleep(4)

service = Service(gecko_driver_path)
driver = webdriver.Firefox(service=service)

# Set window size to 2000x2000 pixels
driver.set_window_size(2000, 2000)

# 1. Log In to Facebook
driver.get(PAGE_URL)
time.sleep(8)

email_field = driver.find_elements(By.CLASS_NAME, "x1i10hfl.xggy1nq.xtpw4lu.x1tutvks.x1s3xk63.x1s07b3s.x1kdt53j.x1a2a7pz.xjbqb8w.x1ejq31n.x18oe1m7.x1sy0etr.xstzfhl.x9f619.xzsf02u.x1uxerd5.x1fcty0u.x132q4wb.x1a8lsjc.xv54qhq.xf7dkkf.x9desvi.xh8yej3")
email_field[0].send_keys(EMAIL)
time.sleep(3)

email_field[1].send_keys(PASSWORD)
time.sleep(3)
email_field[1].send_keys(Keys.RETURN)

time.sleep(10) # Wait for login and potential redirects

# 2. Navigate to Target Page
driver.execute_script("document.body.style.zoom = '5%'")
time.sleep(180) # Wait for page to load

scroll_to_load_posts(driver, scrolls=2)

# 3. Parse page and extract information
soup1 = BeautifulSoup(driver.page_source, 'html.parser')

# Extract author information
followers_ele = soup1.find_all('a',{'class':'x1i10hfl xjbqb8w x1ejq31n x18oe1m7 x1sy0etr xstzfhl x972fbf x10w94by x1qhh985 x14e42zd x9f619 x1ypdohk xt0psk2 x3ct3a4 xdj266r x14z9mp xat24cr x1lziwak xexx8yu xyri2b x18d9i69 x1c1uobl x16tdsg8 x1hl2dhg xggy1nq x1a2a7pz xkrqix3 x1sur9pj xzsf02u x1s688f'})

if len(followers_ele) >= 2:
    followers = followers_ele[0].text
    time.sleep(5)
    followings = followers_ele[1].text
else:
    followers = "N/A"
    followings = "N/A"

author_name_ele = soup1.find('div',{'class':'x1i10hfl xjbqb8w x1ejq31n x18oe1m7 x1sy0etr xstzfhl x972fbf x10w94by x1qhh985 x14e42zd x9f619 x1ypdohk xt0psk2 x3ct3a4 xdj266r x14z9mp xat24cr x1lziwak xexx8yu xyri2b x18d9i69 x1c1uobl x16tdsg8 x1hl2dhg xggy1nq x1a2a7pz x1heor9g xkrqix3 x1sur9pj x1pd3egz'})
author_name = author_name_ele.text if author_name_ele else "Unknown"

# Extract posts
all_posts_data = []
soup1 = BeautifulSoup(driver.page_source, 'html.parser')
time.sleep(10)
main_post_containers = soup1.find_all('div', {'class':'x1yztbdb x1n2onr6 xh8yej3 x1ja2u2z'})
print(f"Found {len(main_post_containers)} post containers")

for i in range(0,len(main_post_containers)):  # Limit to first 10 posts
    post_info = extract_facebook_post_info(main_post_containers[i])
    time.sleep(5)
    
    # Extract post date
    posted_date_ele_main = main_post_containers[i].find('span', {'class': 'x193iq5w xeuugli x13faqbe x1vvkbs x1xmvt09 x1lliihq x1s928wv xhkezso x1gmr53x x1cpjm7i x1fgarty x1943h6x x4zkp8e x676frb x1nxh6w3 x1sibtaa xo1l8bm xi81zsa x1yc453h'})
    if posted_date_ele_main:
        posted_date_ele = posted_date_ele_main.find('span', {'class': 'x1rg5ohu x6ikm8r x10wlt62 x16dsc37 xt0b8zv'})
        if posted_date_ele:
            posted_date_id = posted_date_ele.get('aria-labelledby')
            if posted_date_id:
                posted_date_elem = soup1.find('span', {'id': posted_date_id})
                if posted_date_elem:
                    posted_date = posted_date_elem.text
                    parsed_date = parse_facebook_date(posted_date)
                    formatted_date = parsed_date.strftime("%d %B %Y")
                    post_info['posted_on'] = formatted_date
    
    # Only add if we got a valid post link
    if post_info['post_link']:
        all_posts_data.append(post_info)
    else:
        print(f"Skipping post {i+1} - no valid post link found")

# Create author data dictionary
author_data = {
    'followers': followers,
    'followings': followings,
    'post': str(all_posts_data)
}
print(author_data)

# Extract platform handle from URL
platform_handle = PAGE_URL.strip('/').split('/')[-1]

# Save data to database
save_to_database(
    author_name=author_name,
    platform_name="Facebook",
    platform_handle=platform_handle,
    platform_url=PAGE_URL,
    author_data=author_data,
    posts_data=all_posts_data
)

# Close the browser
driver.quit()

# Print summary
print(f"Scraped {len(all_posts_data)} posts from {author_name} ({followers} followers)")