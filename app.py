import sqlite3
from flask import Flask, render_template, jsonify, request, session
from datetime import datetime, timedelta
import re
import time
import os
from dotenv import load_dotenv

# Load environment variables at the very beginning
load_dotenv()

# Import the INTELLIGENT SQL Agent (NO hardcoded rules)
try:
    from agents.intelligent_sql_agent import run_query, run_query_with_context, get_agent
    AGENT_AVAILABLE = True
    # Initialize database agent on startup
    print("Initializing Intelligent SQL Agent (Pure LLM Logic)...")
    if not os.getenv("OPENAI_API_KEY"):
        print("CRITICAL: OPENAI_API_KEY not found in environment!")
        raise ValueError("OPENAI_API_KEY is not set in environment variables")
    
    _db_agent = get_agent()
    print("Intelligent SQL Agent ready!")
except Exception as e:
    AGENT_AVAILABLE = False
    AGENT_ERROR = str(e)
    print(f"Database Agent initialization failed: {AGENT_ERROR}")
    def run_query(question):
        return f"Database Agent not available: {AGENT_ERROR}"
    def run_query_with_context(question, context=None):
        msg = f"Database Agent not available: {AGENT_ERROR}"
        if "api_key" in AGENT_ERROR.lower() or "api key" in AGENT_ERROR.lower():
            msg = "Database Agent error: OPENAI_API_KEY is missing or invalid. Please check your .env file."
        return {"answer": msg, "success": False}

# Create the Flask application instance
app = Flask(__name__)
app.secret_key = 'social-media-dashboard-secret-key-2024'

# In-memory storage for conversation history (per session simulation)
conversation_memory = {
    'messages': [],  # List of {'role': 'user'/'assistant', 'content': '...'}
    'last_activity': time.time()
}
MAX_MEMORY_MESSAGES = 20  # Keep last 20 messages (increased from 10)
MEMORY_TIMEOUT = 900  # 15 minutes in seconds (increased from 5 minutes)

# Database configuration
import os
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_NAME = os.path.join(BASE_DIR, "social_media_data.db")

def normalize_platform_name(platform):
    """Normalize platform names to match database entries"""
    platform_mapping = {
        'tiktok': 'TikTok',
        'facebook': 'Facebook',
        'instagram': 'Instagram',
        'youtube': 'YouTube'
    }
    return platform_mapping.get(platform.lower(), platform.title())

def get_platform_id(platform_name):
    """Get platform ID by name"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM platforms WHERE platform_name = ?", (platform_name,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

def load_author_data(platform_name):
    """Load author data for a specific platform from the database"""
    platform_id = get_platform_id(platform_name)
    if not platform_id:
        print(f"Platform ID not found for {platform_name}")
        return None
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Get author information for the platform
    cursor.execute('''
    SELECT a.author_name, ap.platform_handle, ap.followers, ap.followings, ap.total_posts
    FROM authors a
    JOIN author_platforms ap ON a.id = ap.author_id
    WHERE ap.platform_id = ?
    LIMIT 1
    ''', (platform_id,))
    
    author_data = cursor.fetchone()
    
    conn.close()
    
    if author_data:
        return {
            'author_name': author_data[0],
            'platform_handle': author_data[1],
            'followers': author_data[2],
            'followings': author_data[3],
            'total_posts': author_data[4],
            'profile_image_url': f"https://placehold.co/150x150/E4E6EB/000000?text={platform_name[0]}"
        }
    return None

def load_posts_data(platform_name):
    """Load posts data for a specific platform from the database"""
    platform_id = get_platform_id(platform_name)
    if not platform_id:
        print(f"Platform ID not found for {platform_name}")
        return []
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Get posts information for the platform
    cursor.execute('''
    SELECT p.post_link, p.thumbnail_img, p.post_caption, p.total_likes, p.total_comments, p.total_shares, p.total_views, p.post_date
    FROM posts p
    JOIN author_platforms ap ON p.author_platform_id = ap.id
    WHERE ap.platform_id = ?
    ORDER BY p.created_at DESC
    ''', (platform_id,))
    
    posts_data = cursor.fetchall()
    
    conn.close()
    
    # Convert to list of dictionaries
    posts = []
    for post in posts_data:
        posts.append({
            'post_link': post[0],
            'thumbnail_img': post[1],
            'post_caption': post[2],
            'total_likes': post[3],
            'total_comments': post[4],
            'total_shares': post[5],
            'total_views': post[6],
            'post_date': post[7]
        })
    
    return posts

def parse_date_string(date_str):
    """Convert a date string like '25 November 2025' to a datetime object."""
    if not date_str:
        return None
    try:
        date_str = date_str.strip()
        if "just now" in date_str.lower() or "today" in date_str.lower():
            return datetime.now()
        if "yesterday" in date_str.lower():
            return datetime.now() - timedelta(days=1)
        
        parsed_date = None
        current_year = datetime.now().year
        
        # Try to parse with year first - handle case-insensitive month names
        try:
            # Make a copy of the date string to avoid modifying the original
            temp_str = date_str
            # Capitalize the first letter of each word to match the format
            temp_str = ' '.join(word.capitalize() for word in temp_str.split())
            parsed_date = datetime.strptime(temp_str, "%d %B %Y")
        except ValueError:
            pass
        
        # If that fails, try without year and use current year
        if not parsed_date:
            try:
                # Make a copy of the date string to avoid modifying the original
                temp_str = date_str
                # Capitalize the first letter of each word to match the format
                temp_str = ' '.join(word.capitalize() for word in temp_str.split())
                date_without_year = datetime.strptime(temp_str, "%d %B")
                parsed_date = datetime(current_year, date_without_year.month, date_without_year.day)
            except ValueError:
                pass
        
        # Try other formats
        if not parsed_date:
            date_match = re.match(r'(\d{1,2})-(\d{1,2})$', date_str)
            if date_match:
                first_num = int(date_match.group(1))
                second_num = int(date_match.group(2))
                
                try:
                    if 1 <= first_num <= 12:
                        parsed_date = datetime(current_year, first_num, second_num)
                except ValueError:
                    pass
                
                if not parsed_date:
                    try:
                        if 1 <= second_num <= 12:
                            parsed_date = datetime(current_year, second_num, first_num)
                    except ValueError:
                        pass
        
        if not parsed_date:
            month_match = re.match(r'(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*', date_str.lower())
            if not month_match:
                month_match = re.match(r'(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\s+(\d{1,2})', date_str.lower())
            
            if month_match:
                month_dict = {
                    'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6,
                    'jul': 7, 'aug': 8, 'sep': 9, 'oct': 10, 'nov': 11, 'dec': 12
                }
                
                if len(month_match.groups()) == 2:
                    if month_match.group(1).lower() in month_dict:
                        month = month_dict[month_match.group(1).lower()]
                        day = int(month_match.group(2))
                    else:
                        month = month_dict[month_match.group(2).lower()]
                        day = int(month_match.group(1))
                    
                    try:
                        parsed_date = datetime(current_year, month, day)
                    except ValueError:
                        pass
        
        if not parsed_date:
            iso_match = re.match(r'(\d{4})-(\d{1,2})-(\d{1,2})', date_str)
            if iso_match:
                try:
                    parsed_date = datetime(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
                except ValueError:
                    pass
        
        # CRITICAL FIX: Replace unreasonable years with current year
        # This handles cases where dates were stored without year (defaulting to 1900)
        # or any clearly incorrect historical year
        if parsed_date and parsed_date.year < 2000:
            parsed_date = parsed_date.replace(year=current_year)
        
        # Return parsed date or current date as fallback
        return parsed_date if parsed_date else datetime.now()
    except Exception:
        return None

def extract_numeric_value(text):
    """Extract numeric value from likes text (e.g., "1.2K likes" -> 1200)"""
    if not text or text == "N/A":
        return 0
    try:
        if "Liked by" in text: 
            return 2
        
        clean_text = re.sub(r'[^0-9.KMB]', '', text)
        
        if 'K' in clean_text:
            return int(float(clean_text.replace('K', '')) * 1000)
        elif 'M' in clean_text:
            return int(float(clean_text.replace('M', '')) * 1000000)
        elif 'B' in clean_text:
            return int(float(clean_text.replace('B', '')) * 1000000000)
        else:
            return int(clean_text.replace(',', ''))
    except (ValueError, AttributeError, IndexError):
        return 0

def load_aggregated_engagement(platform_name, days):
    """Load and aggregate engagement data for a platform over a number of days."""
    platform_id = get_platform_id(platform_name)
    if not platform_id:
        print(f"Platform ID not found for {platform_name}")
        return {"labels": [], "likes": [], "comments": [], "shares": [], "views": []}

    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)

    cursor.execute('''
    SELECT p.post_date, p.total_likes, p.total_comments, p.total_shares, p.total_views, p.created_at
    FROM posts p
    JOIN author_platforms ap ON p.author_platform_id = ap.id
    WHERE ap.platform_id = ?
    ORDER BY p.created_at DESC
    ''', (platform_id,))
    
    posts_data = cursor.fetchall()
    conn.close()
    
    print(f"Found {len(posts_data)} posts for {platform_name}")
    print(f"Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    
    # Debug for YouTube specifically
    if platform_name.lower() == 'youtube':
        print("YouTube post dates sample:")
        for i, post in enumerate(posts_data[:3]):
            print(f"  Post {i+1}: {post[0]} -> {parse_date_string(post[0])}")

    # Initialize daily totals for each day in range
    daily_totals = {}
    for i in range(days):
        current_day = start_date + timedelta(days=i)
        day_key = current_day.strftime('%Y-%m-%d')
        daily_totals[day_key] = {'likes': 0, 'comments': 0, 'shares': 0, 'views': 0}

    # Process each post and add to appropriate day
    for post in posts_data:
        post_date_str = post[0]
        post_dt = parse_date_string(post_date_str)
        
        # If parsing fails, try using created_at
        if not post_dt and post[5]:
            try:
                post_dt = datetime.strptime(post[5], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                # If created_at also fails, skip this post
                continue
        
        if post_dt:
            # Handle specific year issues - replace years that are clearly wrong
            # Check for year 1900 or any year before 2000 (except current year if it's before 2000)
            current_year = datetime.now().year
            if post_dt.year == 1900 or post_dt.year < 2000:
                print(f"Replacing unreasonable year {post_dt.year} with {current_year}")
                post_dt = post_dt.replace(year=current_year)
            
            # Check if this post falls within our date range
            if start_date.date() <= post_dt.date() <= end_date.date():
                day_key = post_dt.strftime('%Y-%m-%d')
                if day_key in daily_totals:
                    daily_totals[day_key]['likes'] += extract_numeric_value(post[1])
                    daily_totals[day_key]['comments'] += extract_numeric_value(post[2])
                    daily_totals[day_key]['shares'] += extract_numeric_value(post[3])
                    daily_totals[day_key]['views'] += extract_numeric_value(post[4])

    # Build response data
    labels = []
    likes_data = []
    comments_data = []
    shares_data = []
    views_data = []

    for i in range(days):
        current_day = start_date + timedelta(days=i)
        day_key = current_day.strftime('%Y-%m-%d')
        labels.append(current_day.strftime('%d %b'))  # Format without year
        
        if day_key in daily_totals:
            likes_data.append(daily_totals[day_key]['likes'])
            comments_data.append(daily_totals[day_key]['comments'])
            shares_data.append(daily_totals[day_key]['shares'])
            views_data.append(daily_totals[day_key]['views'])
        else:
            likes_data.append(0)
            comments_data.append(0)
            shares_data.append(0)
            views_data.append(0)
    
    # Debug output
    non_zero_days = sum(1 for x in likes_data if x > 0)
    print(f"--- Final aggregated data for {platform_name} ({days} days) ---")
    print(f"Labels: {labels}")
    print(f"Likes: {likes_data}")
    print(f"Non-zero days: {non_zero_days}")
    print(f"Daily totals keys: {list(daily_totals.keys())}")
    print("-----------------------------------------")
            
    return {"labels": labels, "likes": likes_data, "comments": comments_data, "shares": shares_data, "views": views_data}

def format_number(num):
    """Format large numbers with K, M, B suffixes."""
    if num >= 1000000000:
        return f"{num / 1000000000:.1f}B"
    elif num >= 1000000:
        return f"{num / 1000000:.1f}M"
    elif num >= 1000:
        return f"{num / 1000:.1f}K"
    else:
        return str(int(num))

def detect_anomalies(posts_data, avg_likes, avg_comments, avg_shares, avg_views, days=30):
    """Detect posts with abnormal spikes or drops in engagement within specified days."""
    anomalies = []
    
    # Define threshold: 1.5x average for spike, 0.5x average for drop
    spike_threshold = 1.5
    drop_threshold = 0.5
    
    # IMPORTANT: Only detect anomalies if we have meaningful averages
    # Avoid false positives when average is very low
    min_avg_threshold = 5  # Reduced threshold to catch more anomalies
    
    # Calculate cutoff date (only look at posts from last N days)
    cutoff_date = datetime.now() - timedelta(days=days)
    current_year = datetime.now().year
    
    for post in posts_data:
        try:
            post_dt = parse_date_string(post[0])
            
            # If parsing fails, try using created_at
            if not post_dt and len(post) > 5:
                try:
                    post_dt = datetime.strptime(post[5], "%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
            
            # Skip posts older than our cutoff date
            if not post_dt:
                continue
                
            # Handle specific year issues - replace years that are clearly wrong
            if post_dt.year == 1900 or post_dt.year < 2000:
                print(f"Anomaly detection: Replacing unreasonable year {post_dt.year} with {current_year}")
                post_dt = post_dt.replace(year=current_year)
            
            # Only consider posts within the specified time range
            if post_dt.date() < cutoff_date.date():
                continue
            
            post_likes = extract_numeric_value(post[1])
            post_comments = extract_numeric_value(post[2])
            post_shares = extract_numeric_value(post[3])
            post_views = extract_numeric_value(post[4])
            post_date = post[0]
            
            anomaly_types = []
            
            # Check for spikes - only if average is above threshold
            if avg_likes > min_avg_threshold and post_likes > avg_likes * spike_threshold:
                anomaly_types.append(f"Likes spike: {format_number(post_likes)} (avg: {format_number(avg_likes)})")
            
            if avg_comments > min_avg_threshold and post_comments > avg_comments * spike_threshold:
                anomaly_types.append(f"Comments spike: {format_number(post_comments)} (avg: {format_number(avg_comments)})")
            
            if avg_shares > min_avg_threshold and post_shares > avg_shares * spike_threshold:
                anomaly_types.append(f"Shares spike: {format_number(post_shares)} (avg: {format_number(avg_shares)})")
            
            if avg_views > min_avg_threshold and post_views > avg_views * spike_threshold:
                anomaly_types.append(f"Views spike: {format_number(post_views)} (avg: {format_number(avg_views)})")
            
            # Check for drops (only if post has engagement and average is meaningful)
            if avg_likes > min_avg_threshold and post_likes > 0 and post_likes < avg_likes * drop_threshold:
                anomaly_types.append(f"Likes drop: {format_number(post_likes)} (avg: {format_number(avg_likes)})")
            
            if avg_comments > min_avg_threshold and post_comments > 0 and post_comments < avg_comments * drop_threshold:
                anomaly_types.append(f"Comments drop: {format_number(post_comments)} (avg: {format_number(avg_comments)})")
            
            if avg_shares > min_avg_threshold and post_shares > 0 and post_shares < avg_shares * drop_threshold:
                anomaly_types.append(f"Shares drop: {format_number(post_shares)} (avg: {format_number(avg_shares)})")
            
            if avg_views > min_avg_threshold and post_views > 0 and post_views < avg_views * drop_threshold:
                anomaly_types.append(f"Views drop: {format_number(post_views)} (avg: {format_number(avg_views)})")
            
            if anomaly_types:
                anomalies.append({
                    'date': post_date,
                    'types': anomaly_types,
                    'likes': post_likes,
                    'comments': post_comments,
                    'shares': post_shares,
                    'views': post_views
                })
        except (IndexError, TypeError, ValueError) as e:
            # Skip posts that can't be processed
            print(f"Warning: Could not process post data: {e}")
            continue
    
    return anomalies

def calculate_platform_analytics(platform_name, days):
    """Calculate analytics for a platform over a number of days."""
    platform_id = get_platform_id(platform_name)
    if not platform_id:
        return None
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Get follower count for engagement rate calculation
    cursor.execute('''
    SELECT ap.followers
    FROM author_platforms ap
    WHERE ap.platform_id = ?
    LIMIT 1
    ''', (platform_id,))
    
    follower_result = cursor.fetchone()
    followers = extract_numeric_value(follower_result[0]) if follower_result else 0
    
    # Get ALL posts first (don't filter by date in SQL)
    cursor.execute('''
    SELECT p.post_date, p.total_likes, p.total_comments, p.total_shares, p.total_views, p.created_at
    FROM posts p
    JOIN author_platforms ap ON p.author_platform_id = ap.id
    WHERE ap.platform_id = ?
    ORDER BY p.created_at DESC
    ''', (platform_id,))
    
    posts_data = cursor.fetchall()
    conn.close()
    
    if not posts_data:
        return {
            'avg_likes': 0,
            'avg_comments': 0,
            'avg_shares': 0,
            'avg_views': 0,
            'engagement_rate': 0,
            'total_posts': 0,
            'anomalies': []
        }
    
    # Calculate date range for filtering averages
    end_date = datetime.now()
    start_date = end_date - timedelta(days=days)
    current_year = datetime.now().year
    
    # Filter posts by date range
    filtered_posts = []
    for post in posts_data:
        post_dt = parse_date_string(post[0])
        
        # If parsing fails, try using created_at
        if not post_dt and len(post) > 5:
            try:
                post_dt = datetime.strptime(post[5], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
        
        if post_dt:
            # Handle specific year issues - replace years that are clearly wrong
            if post_dt.year == 1900 or post_dt.year < 2000:
                print(f"Analytics: Replacing unreasonable year {post_dt.year} with {current_year}")
                post_dt = post_dt.replace(year=current_year)
            
            # Check if this post falls within our date range
            if start_date.date() <= post_dt.date() <= end_date.date():
                filtered_posts.append(post)
    
    # If no posts in time range, use all posts for calculation
    if not filtered_posts:
        filtered_posts = posts_data
    
    # Calculate averages based on filtered posts
    total_likes = sum(extract_numeric_value(post[1]) for post in filtered_posts)
    total_comments = sum(extract_numeric_value(post[2]) for post in filtered_posts)
    total_shares = sum(extract_numeric_value(post[3]) for post in filtered_posts)
    total_views = sum(extract_numeric_value(post[4]) for post in filtered_posts)
    total_posts = len(filtered_posts)
    
    avg_likes = total_likes / total_posts if total_posts > 0 else 0
    avg_comments = total_comments / total_posts if total_posts > 0 else 0
    avg_shares = total_shares / total_posts if total_posts > 0 else 0
    avg_views = total_views / total_posts if total_posts > 0 else 0
    
    # Calculate engagement rate: (total_likes + total_comments + total_shares) / followers * 100
    total_engagement = total_likes + total_comments + total_shares
    engagement_rate = (total_engagement / followers * 100) if followers > 0 else 0
    
    # CRITICAL FIX: Pass ALL posts_data and days to anomaly detection
    # This ensures we catch anomalies only within the specified time range
    anomalies = detect_anomalies(posts_data, avg_likes, avg_comments, avg_shares, avg_views, days)
    
    print(f"Platform: {platform_name}, Total posts: {len(posts_data)}, Filtered: {len(filtered_posts)}")
    print(f"Date range: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    print(f"Averages - Likes: {avg_likes:.2f}, Comments: {avg_comments:.2f}, Views: {avg_views:.2f}")
    print(f"Anomalies detected: {len(anomalies)}")
    
    return {
        'avg_likes': round(avg_likes, 2),
        'avg_comments': round(avg_comments, 2),
        'avg_shares': round(avg_shares, 2),
        'avg_views': round(avg_views, 2),
        'engagement_rate': round(engagement_rate, 2),
        'total_posts': total_posts,
        'anomalies': anomalies
    }


def get_large_account_engagements(platform_name, days):
    """
    Get engagements from large accounts (this is a placeholder).
    Note: This requires data about who commented/shared, which may not be in your DB.
    You would need to scrape or store commenter/sharer information to implement this fully.
    """
    # This is a placeholder implementation
    # In a real scenario, you would need a table tracking commenters/sharers with their follower counts
    return {
        'message': 'Feature requires additional data about commenters and sharers',
        'large_accounts': []
    }

def load_social_data():
    """Loads data from the database for all platforms."""
    platforms = ['facebook', 'instagram', 'tiktok','youtube']
    social_data = {}
    
    for platform in platforms:
        platform_name = normalize_platform_name(platform)
        author_data = load_author_data(platform_name)
        posts_data = load_posts_data(platform_name)
        
        if author_data:
            social_data[platform] = {
                'author_data': author_data,
                'posts_data': posts_data
            }
        else:
            social_data[platform] = {
                'author_data': {
                    'author_name': 'Unknown',
                    'platform_handle': '',
                    'followers': '0',
                    'followings': '0',
                    'total_posts': '0',
                    'profile_image_url': f"https://placehold.co/150x150/E4E6EB/000000?text={platform_name[0]}"
                },
                'posts_data': []
            }
    
    return social_data

@app.route('/')
def dashboard():
    """The main route for the dashboard."""
    social_data = load_social_data()
    return render_template('index.html', data=social_data)

@app.route('/api/posts/<platform>')
def api_posts(platform):
    """API endpoint to get posts data for a specific platform"""
    platform_name = normalize_platform_name(platform)
    posts_data = load_posts_data(platform_name)
    return jsonify(posts_data)

@app.route('/api/engagement/<platform>')
def api_engagement(platform):
    """API endpoint to get aggregated engagement data for a platform over N days"""
    platform_name = normalize_platform_name(platform)
    days = request.args.get('days', 30, type=int)
    engagement_data = load_aggregated_engagement(platform_name, days)
    return jsonify(engagement_data)

@app.route('/api/analytics/<platform>')
def api_analytics(platform):
    """API endpoint to get analytics data for a platform"""
    platform_name = normalize_platform_name(platform)
    days = request.args.get('days', 30, type=int)
    analytics = calculate_platform_analytics(platform_name, days)
    return jsonify(analytics)

@app.route('/api/large-accounts/<platform>')
def api_large_accounts(platform):
    """API endpoint to get large account engagements"""
    platform_name = normalize_platform_name(platform)
    days = request.args.get('days', 30, type=int)
    large_accounts = get_large_account_engagements(platform_name, days)
    return jsonify(large_accounts)

@app.route('/debug/<platform>')
def debug_platform(platform):
    """Debug endpoint to check what data is available for a platform"""
    platform_name = normalize_platform_name(platform)
    platform_id = get_platform_id(platform_name)
    
    if not platform_id:
        return jsonify({"error": f"Platform ID not found for {platform_name}"})
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute('''
    SELECT a.author_name, ap.platform_handle, ap.followers, ap.followings, ap.total_posts
    FROM authors a
    JOIN author_platforms ap ON a.id = ap.author_id
    WHERE ap.platform_id = ?
    ''', (platform_id,))
    
    author_data = cursor.fetchone()
    
    cursor.execute('''
    SELECT p.post_link, p.thumbnail_img, p.post_caption, p.total_likes, p.total_comments, p.total_shares, p.total_views, p.post_date
    FROM posts p
    JOIN author_platforms ap ON p.author_platform_id = ap.id
    WHERE ap.platform_id = ?
    ORDER BY p.created_at DESC
    ''', (platform_id,))
    
    posts_data = cursor.fetchall()
    conn.close()
    
    return jsonify({
        "platform": platform_name,
        "platform_id": platform_id,
        "author_data": author_data,
        "posts_count": len(posts_data),
        "posts_sample": posts_data[:3]
    })

# ============= AGENT MEMORY FUNCTIONS =============

def get_memory_summary():
    """Get a summary of recent conversation for context"""
    global conversation_memory
    
    # Check if memory should be reset (5 min timeout)
    if time.time() - conversation_memory['last_activity'] > MEMORY_TIMEOUT:
        conversation_memory = {'messages': [], 'last_activity': time.time()}
        return []
    
    return conversation_memory['messages'][-MAX_MEMORY_MESSAGES:]

def add_to_memory(role, content):
    """Add a message to conversation memory"""
    global conversation_memory
    conversation_memory['messages'].append({
        'role': role,
        'content': content[:500]  # Truncate long messages
    })
    # Keep only last N messages
    if len(conversation_memory['messages']) > MAX_MEMORY_MESSAGES:
        conversation_memory['messages'] = conversation_memory['messages'][-MAX_MEMORY_MESSAGES:]
    conversation_memory['last_activity'] = time.time()

@app.route('/api/agent', methods=['POST'])
def api_agent():
    """API endpoint to handle agent queries using NEW Database Agent"""
    global conversation_memory
    
    # Redirect stdout/stderr to prevent console encoding issues
    import io
    import sys
    old_stdout = sys.stdout
    old_stderr = sys.stderr
    sys.stdout = io.StringIO()
    sys.stderr = io.StringIO()
    
    try:
        data = request.get_json()
        user_question = data.get('question', '')
        
        if not user_question.strip():
            sys.stdout = old_stdout
            sys.stderr = old_stderr
            return jsonify({"error": "Please provide a question", "success": False})
        
        # Add user question to memory
        add_to_memory('user', user_question)
        
        # Get conversation context
        context = get_memory_summary()
        
        # Use NEW Database Agent with context
        result = run_query_with_context(user_question, context)
        response = result.get('answer', 'No response generated')
        success = result.get('success', True)
        
        # Add assistant response to memory
        add_to_memory('assistant', response)
        
        # Restore stdout/stderr
        captured_output = sys.stdout.getvalue()
        captured_errors = sys.stderr.getvalue()
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        
        # Log captured output if any
        if captured_output:
            print(f"[Agent Output]: {captured_output[:500]}")
        if captured_errors:
            print(f"[Agent Errors]: {captured_errors[:500]}")
        
        return jsonify({
            "success": success,
            "question": user_question,
            "answer": response,
            "memory_count": len(conversation_memory['messages'])
        })
    except Exception as e:
        import traceback
        error_msg = str(e)
        stack_trace = traceback.format_exc()
        
        # Restore stdout/stderr
        sys.stdout = old_stdout
        sys.stderr = old_stderr
        
        print(f"[Flask] Agent API error: {error_msg}")
        print(f"[Flask] Stack trace:\n{stack_trace}")
        
        # Return user-friendly error message
        return jsonify({
            "success": False,
            "error": "Failed to process your question. Please try rephrasing or ask about a specific platform.",
            "technical_error": error_msg,
            "traceback": stack_trace
        }), 500

@app.route('/api/agent/clear', methods=['POST'])
def clear_agent_memory():
    """Clear the agent's conversation memory"""
    global conversation_memory
    conversation_memory = {'messages': [], 'last_activity': time.time()}
    return jsonify({"success": True, "message": "Memory cleared"})

@app.route('/api/agent/memory', methods=['GET'])
def get_agent_memory():
    """Get current memory status"""
    global conversation_memory
    time_since_last = time.time() - conversation_memory['last_activity']
    return jsonify({
        "message_count": len(conversation_memory['messages']),
        "seconds_since_last": int(time_since_last),
        "will_reset_in": max(0, MEMORY_TIMEOUT - int(time_since_last))
    })

@app.route('/api/agent/rebuild', methods=['POST'])
def rebuild_agent():
    """Reload database agent (call after scraping new data)"""
    try:
        if not AGENT_AVAILABLE:
            return jsonify({"success": False, "error": "Database agent not available"})
        
        # Reinitialize the agent to pick up new data
        global _db_agent
        _db_agent = get_agent()
        
        return jsonify({
            "success": True,
            "message": "Database agent reloaded successfully. New data is now available."
        })
    except Exception as e:
        return jsonify({"success": False, "error": str(e)})

# This allows you to run the app directly using `python latest.py`
if __name__ == '__main__':
    # Use Heroku's PORT environment variable or default to 8001 for local development
    port = int(os.environ.get('PORT', 8001))
    app.run(debug=True, port=port, host='0.0.0.0')