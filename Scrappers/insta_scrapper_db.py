import time
import sqlite3
import os
from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from bs4 import BeautifulSoup
from datetime import datetime
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Instagram credentials
EMAIL = os.getenv("Insta_user")
PASSWORD = os.getenv("Insta_password")

PAGE_URL = "https://www.instagram.com/rodneyatkins/"

# Database setup
DB_NAME = "social_media_data.db"

def setup_database():
    """Create database and tables if they don't exist"""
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
        post_date TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (author_platform_id) REFERENCES author_platforms (id)
    )
    ''')
    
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

# def save_to_database(author_name, platform_name, platform_handle, platform_url, 
#                      author_data, posts_data):
#     """Save or update scraped data to database"""
#     conn = sqlite3.connect(DB_NAME)
#     cursor = conn.cursor()
    
#     # Get or create author
#     author_id = get_author_id(author_name)
    
#     # Get platform ID
#     platform_id = get_platform_id(platform_name)
    
#     # Check if author_platform relationship exists
#     author_platform_id = get_author_platform_id(author_id, platform_id)
    
#     if author_platform_id:
#         # Update existing author_platform
#         cursor.execute('''
#         UPDATE author_platforms 
#         SET platform_handle = ?, followers = ?, followings = ?, total_posts = ?, 
#             platform_url = ?, updated_at = CURRENT_TIMESTAMP
#         WHERE id = ?
#         ''', (
#             platform_handle,
#             author_data['followers'],
#             author_data['followings'],
#             author_data['post'],
#             platform_url,
#             author_platform_id
#         ))
#         print(f"Updated {platform_name} account for {author_name} (ID: {author_platform_id})")
#     else:
#         # Insert new author_platform
#         cursor.execute('''
#         INSERT INTO author_platforms (author_id, platform_id, platform_handle, followers, 
#                                      followings, total_posts, platform_url)
#         VALUES (?, ?, ?, ?, ?, ?, ?)
#         ''', (
#             author_id,
#             platform_id,
#             platform_handle,
#             author_data['followers'],
#             author_data['followings'],
#             author_data['post'],
#             platform_url
#         ))
#         author_platform_id = cursor.lastrowid
#         print(f"Added new {platform_name} account for {author_name} (ID: {author_platform_id})")
    
#     # Process posts
#     for post in posts_data:
#         post_id = get_post_id(post['Post_Link'])
        
#         if post_id:
#             # Update existing post
#             cursor.execute('''
#             UPDATE posts 
#             SET thumbnail_img = ?, post_caption = ?, total_likes = ?, updated_at = CURRENT_TIMESTAMP
#             WHERE id = ?
#             ''', (
#                 post['thumbnail_img'],
#                 post['post_caption'],
#                 post['total_likes'],
#                 post_id
#             ))
#             print(f"Updated post {post['Post_Link']} (ID: {post_id})")
#         else:
#             # Insert new post
#             cursor.execute('''
#             INSERT INTO posts (author_platform_id, post_link, thumbnail_img, post_caption, total_likes)
#             VALUES (?, ?, ?, ?, ?)
#             ''', (
#                 author_platform_id,
#                 post['Post_Link'],
#                 post['thumbnail_img'],
#                 post['post_caption'],
#                 post['total_likes']
#             ))
#             print(f"Added new post {post['Post_Link']}")
    
#     conn.commit()
#     conn.close()
#     print(f"Data saved to database. Author-Platform ID: {author_platform_id}")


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
        post_id = get_post_id(post['Post_Link'])
        
        if post_id:
            # Update existing post - FIXED: Added post_date to the update
            cursor.execute('''
            UPDATE posts 
            SET thumbnail_img = ?, post_caption = ?, total_likes = ?, post_date = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            ''', (
                post['thumbnail_img'],
                post['post_caption'],
                post['total_likes'],
                post['post_date'],  # Added this line
                post_id
            ))
            print(f"Updated post {post['Post_Link']} (ID: {post_id})")
        else:
            # Insert new post - FIXED: Added post_date to the insert
            cursor.execute('''
            INSERT INTO posts (author_platform_id, post_link, thumbnail_img, post_caption, total_likes, post_date)
            VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                author_platform_id,
                post['Post_Link'],
                post['thumbnail_img'],
                post['post_caption'],
                post['total_likes'],
                post['post_date']  # Added this line
            ))
            print(f"Added new post {post['Post_Link']}")
    
    conn.commit()
    conn.close()
    print(f"Data saved to database. Author-Platform ID: {author_platform_id}")
# Setup database
setup_database()


def scroll_to_load_posts(driver, scrolls=2):
    
    for i in range(scrolls):
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        print(f"Scroll {i+1}/{scrolls} — waiting for content...")
        time.sleep(30)
# Initialize WebDriver
driver = webdriver.Chrome()
# driver = webdriver.Chrome(service=ChromeService(ChromeDriverManager().install()))
url = "https://www.instagram.com/accounts/login/?source=logged_out_megaphone_signup"

# Login to Instagram
driver.get(url)
time.sleep(10)
email_field = driver.find_elements(By.CLASS_NAME, "_aa4b._add6._ac4d._ap35")
email_field[0].send_keys(EMAIL)
email_field[1].send_keys(PASSWORD)
email_field[1].send_keys(Keys.RETURN)

time.sleep(10)
driver.get(PAGE_URL)
# driver.maximize_window()
time.sleep(10)

scroll_to_load_posts(driver, scrolls=2)
time.sleep(5)
driver.execute_script("document.body.style.zoom = '5%'")
time.sleep(5)
# Scrape author information
soup1 = BeautifulSoup(driver.page_source, 'html.parser')
general_info_sec = soup1.find('div', {'class': 'html-div xdj266r x14z9mp xat24cr x1lziwak xexx8yu xyri2b x18d9i69 x1c1uobl x9f619 xjbqb8w x40hh3e x78zum5 x15mokao x1ga7v0g x16uus16 xbiv7yw x1uhb9sk x1plvlek xryxfnj x1c4vz4f x2lah0s x1q0g3np xqjyukv x6s0dn4 x1oa3qoh x1nhvcw1'})
followers_ele = general_info_sec.find_all('span', {'class': 'x1lliihq x1plvlek xryxfnj x1n2onr6 xyejjpt x15dsfln x193iq5w xeuugli x1fj9vlw x13faqbe x1vvkbs x1s928wv xhkezso x1gmr53x x1cpjm7i x1fgarty x1943h6x x1i0vuye xvs91rp xo1l8bm x5n08af x1yc453h x10wh9bi xpm28yp x8viiok x1o7cslx'})
posts = followers_ele[0].text
followers = followers_ele[1].text
followings = followers_ele[2].text
author_name_ele = soup1.find('span', {'class': 'x1lliihq x1plvlek xryxfnj x1n2onr6 xyejjpt x15dsfln x193iq5w xeuugli x1fj9vlw x13faqbe x1vvkbs x1s928wv xhkezso x1gmr53x x1cpjm7i x1fgarty x1943h6x x1i0vuye xvs91rp xo1l8bm x5n08af x10wh9bi xpm28yp x8viiok x1o7cslx'})
author_name = author_name_ele.text

# Extract platform handle from URL
platform_handle = PAGE_URL.strip('/').split('/')[-1]

# Create author data dictionary
author_data = {
    'followers': followers,
    'followings': followings,
    'post': posts
}

# Scrape posts data
total_posts = soup1.find_all('div', {'class': 'x1lliihq x1n2onr6 xh8yej3 x4gyw5p x14z9mp xhe4ym4 xaudc5v x1j53mea'})
scraped_data = []
print(len(total_posts))
for i in range(3, len(total_posts)):
    try:
        post_link_ele = total_posts[i].find('a')
        post_link = f"https://www.instagram.com{post_link_ele['href']}"
        img_link = total_posts[i].find('img')
        post_img_link = img_link['src']
        post_caption = img_link['alt']
        
        driver.get(post_link)
        time.sleep(5)
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        total_likes = soup.find('div', {'class': 'html-div xexx8yu xyri2b x18d9i69 x1c1uobl x9f619 xjbqb8w x78zum5 x15mokao x1ga7v0g x16uus16 xbiv7yw xr1yuqi x11t971q x4ii5y1 xvc5jky x1n2onr6 x1plvlek xryxfnj x1iyjqo2 x2lwn1j xeuugli xdt5ytf x1a02dak xqjyukv x1cy8zhl x1oa3qoh x1nhvcw1'})
        post_like = total_likes.text if total_likes else "N/A"
        print(total_likes.text)
        if "Liked by" in total_likes.text:
            post_like = "2"
        posted_date_ele=soup.find('time',{'class':'x1p4m5qa'})
        posted_date=posted_date_ele['datetime']
        dt = datetime.strptime(posted_date, "%Y-%m-%dT%H:%M:%S.%fZ")
        
        # Format the datetime object as "DD Month YYYY"
        formatted_date = dt.strftime("%d %B %Y")
        
        # Remove leading zero from the day (e.g., "28" -> "28", "01" -> "1")
        formatted_date = formatted_date.lstrip("0").replace(" 0", " ")
        
        print(formatted_date)
        scraped_data.append({
            'Post_Link': post_link,
            'thumbnail_img': post_img_link,
            'post_caption': post_caption,
            'total_likes': post_like,
            'post_date': formatted_date
        })
    except Exception as e:
        print(f"Error processing post {i}: {e}")
        continue

# Save data to database
save_to_database(
    author_name=author_name,
    platform_name="Instagram",
    platform_handle=platform_handle,
    platform_url=PAGE_URL,
    author_data=author_data,
    posts_data=scraped_data
)

# Close the browser
driver.quit()

# Print summary
print(f"Scraped {len(scraped_data)} posts from {author_name} ({followers} followers)")