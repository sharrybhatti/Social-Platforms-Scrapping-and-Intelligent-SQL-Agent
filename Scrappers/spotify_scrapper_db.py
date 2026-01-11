import time
import sqlite3
import json
import os
from selenium import webdriver
from selenium.webdriver.firefox.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from bs4 import BeautifulSoup
from datetime import datetime, timedelta
from dateutil.relativedelta import relativedelta
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Spotify credentials (from notebook - add these to .env file for security)
EMAIL = os.getenv("spotify_email")
PASSWORD = os.getenv("spotify_password" )
ARTIST_ID = os.getenv("spotify_artist_id")  # Default artist ID
ARTIST_URL = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/home"

# Database setup
DB_NAME = "social_media_data.db"

def setup_database():
    """Create database and tables if they don't exist"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # Create authors table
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
    
    # Create author_platforms table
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
    
    # Create spotify_songs table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS spotify_songs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        author_platform_id INTEGER,
        song_title TEXT,
        song_id TEXT UNIQUE,
        all_time_streams TEXT,
        release_date TEXT,
        song_url TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (author_platform_id) REFERENCES author_platforms (id)
    )
    ''')
    
    # Create spotify_song_stats table
    cursor.execute('''
    CREATE TABLE IF NOT EXISTS spotify_song_stats (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        song_id INTEGER,
        date_range TEXT,
        start_date TEXT,
        end_date TEXT,
        location_type TEXT,
        stats_json TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (song_id) REFERENCES spotify_songs (id)
    )
    ''')
    
    # Initialize platforms
    platforms = ['Instagram', 'Facebook', 'TikTok', 'YouTube', 'Spotify']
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

def convert_to_iso_date(date_string):
    """Converts a date string from 'Month Day, Year' format to 'YYYY-MM-DD' format."""
    try:
        date_obj = datetime.strptime(date_string, "%b %d, %Y")
        iso_date_string = date_obj.strftime("%Y-%m-%d")
        return iso_date_string
    except ValueError:
        print(f"Error: Could not convert '{date_string}'.")
        return None

def extract_countries_data(soup):
    """Extract top countries data from Spotify location page"""
    extracted_data = []
    
    title_element = soup.find('h2', string=lambda text: text and "Top countries" in text)
    if title_element:
        extracted_data.append({"key": "Chart Title", "value": title_element.get_text(strip=True)})
    
    data_rows = soup.find_all('tr', {'data-testid': 'top-countries-row'})
    
    for row in data_rows:
        cells = row.find_all('td')
        if len(cells) >= 2:
            country_name = cells[1].get_text(strip=True)
            stream_count = cells[2].get_text(strip=True)
            
            if country_name and stream_count:
                extracted_data.append({"key": country_name, "value": stream_count})
    
    return extracted_data

def extract_cities_data(soup):
    """Extract top cities data from Spotify location page"""
    extracted_data = []
    
    title_element = soup.find('h2', string=lambda text: text and "Top cities" in text)
    if title_element:
        extracted_data.append({"key": "Chart Title", "value": title_element.get_text(strip=True)})
    
    city_tables = soup.find_all('table', {'data-testid': 'top-cities'})
    for table in city_tables:
        tbody = table.find('tbody')
        if tbody:
            data_rows = tbody.find_all('tr')
            for row in data_rows:
                cells = row.find_all('td')
                if len(cells) >= 2:
                    city_cell = cells[1]
                    stream_count = cells[2].get_text(strip=True)
                    
                    location_div = city_cell.find('div', class_='e-9935-text encore-text-body-small encore-internal-color-text-subdued')
                    location_text = location_div.get_text(strip=True) if location_div else ""
                    
                    all_text = city_cell.get_text()
                    city_name = all_text.replace(location_text, "").strip()
                    
                    if city_name and location_text:
                        final_key = f"{city_name}, {location_text}"
                    elif city_name:
                        final_key = city_name
                    else:
                        final_key = ""
                    
                    if final_key and stream_count:
                        extracted_data.append({"key": final_key, "value": stream_count})
    
    return extracted_data

# Setup database
setup_database()

# Initialize Firefox WebDriver
gecko_driver_path = r'geckodriver.exe'
service = Service(gecko_driver_path)
driver = webdriver.Firefox(service=service)

try:
    # Login to Spotify for Artists
    print("Logging into Spotify for Artists...")
    driver.get(ARTIST_URL)
    time.sleep(5)
    
    # Enter email
    email_field = driver.find_element(By.ID, "username")
    email_field.send_keys(EMAIL)
    time.sleep(3)
    
    # Click continue button
    try:
        email_continue = driver.find_element(By.CLASS_NAME, "e-91132-baseline.e-91132-overflow-wrap-anywhere.e-91132-button-primary__inner.encore-bright-accent-set.e-91132-button--medium")
        email_continue.click()
        time.sleep(3)
    except:
        print("Email continue button not found, trying alternative method...")
    
    # Handle email verification fallback if needed
    try:
        fallback = driver.find_element(By.CLASS_NAME, "EmailVerificationChallenge__FallbackFooter-sc-55dvy9-3.KStxp")
        fallback.click()
        time.sleep(3)
    except:
        pass
    
    # Enter password
    password_field = driver.find_element(By.ID, "password")
    password_field.send_keys(PASSWORD)
    time.sleep(3)
    
    # Click login button
    password_continue = driver.find_element(By.CLASS_NAME, "e-91132-baseline.e-91132-overflow-wrap-anywhere.e-91132-button-primary__inner.encore-bright-accent-set.e-91132-button--medium")
    password_continue.click()
    time.sleep(10)
    
    print("Login successful!")
    
    # Extract overview data
    soup = BeautifulSoup(driver.page_source, 'html.parser')
    
    # Get last 7 days data
    overview_data = {}
    try:
        table = driver.find_element(By.CSS_SELECTOR, '[data-testid="overview-table"]')
        rows = table.find_elements(By.TAG_NAME, 'tr')
        
        for row in rows:
            cells = row.find_elements(By.TAG_NAME, 'td')
            if len(cells) >= 2:
                key = cells[0].text
                value = cells[1].text
                overview_data[key] = value
        
        print("Overview Data:")
        print(json.dumps(overview_data, indent=2))
    except Exception as e:
        print(f"Error extracting overview data: {e}")
    
    # Navigate to songs page
    print("\nNavigating to songs page...")
    filter_url = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/music/songs"
    driver.get(filter_url)
    time.sleep(5)
    
    # Extract all songs
    soup2 = BeautifulSoup(driver.page_source, 'html.parser')
    
    # Try multiple selectors to find songs
    all_songs = soup2.find_all('a', href=lambda href: href and '/song/' in href)
    
    # If that doesn't work, try the original selector
    if not all_songs:
        all_songs = soup2.find_all('a', {'class': lambda x: x and 'button-tertiary' in x and 'icon-only' in x})
    
    # Filter to only get unique song links
    seen_songs = set()
    unique_songs = []
    for song in all_songs:
        href = song.get('href', '')
        if '/song/' in href and href not in seen_songs:
            seen_songs.add(href)
            unique_songs.append(song)
    
    all_songs = unique_songs
    print(f"Found {len(all_songs)} songs")
    
    all_songs_data = []
    failed_songs = []
    
    # Process all songs
    print(f"\n{'='*50}")
    print(f"STARTING TO SCRAPE {len(all_songs)} SONGS")
    print(f"This will take approximately {len(all_songs) * 0.5} minutes")
    print(f"{'='*50}\n")
    
    for idx, song in enumerate(all_songs):  # Process all songs
        try:
            href = song['href']
            # Extract song ID from href (format: /song/SONG_ID/... or just /song/SONG_ID)
            song_id_match = href.split('/song/')[-1].split('/')[0]
            song_id = song_id_match
            
            # Build proper song URL (without stats)
            song_url = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/song/{song_id}"
            print(f"\n{'='*50}")
            print(f"SONG {idx + 1}/{len(all_songs)}")
            print(f"{'='*50}")
            print(f"URL: {song_url}")
            driver.get(song_url)
            time.sleep(5)
            
            # Extract song details directly from the full page
            details_soup1 = BeautifulSoup(driver.page_source, 'html.parser')
            extracted_data = {}
            
            # Try to extract song title from h1
            song_title_element = details_soup1.find('h1', {'data-encore-id': 'text'})
            song_title = song_title_element.text if song_title_element else "Unknown Song"
            extracted_data['Song'] = song_title
            print(f"Song title: {song_title}")
            
            # Try to extract all-time streams
            streams_value = "N/A"
            streams_div = details_soup1.find('div', {'data-testid': 'all-time-streams'})
            if streams_div:
                streams_p = streams_div.find('p', {'data-testid': 'entity-header-info-all-time-streams-value'})
                if streams_p:
                    streams_value = streams_p.text
            extracted_data['All-time streams'] = streams_value
            print(f"All-time streams: {streams_value}")
            
            # Try to extract release date
            release_value = "N/A"
            release_div = details_soup1.find('div', {'aria-label': lambda x: x and 'Release date' in x})
            if release_div:
                release_ps = release_div.find_all('p')
                if len(release_ps) >= 2:
                    release_value = release_ps[1].text
            extracted_data['Release date'] = release_value
            print(f"Release date: {release_value}")
            
            print("Song Details:")
            print(json.dumps(extracted_data, indent=2))
            
            # Continue with the rest only if we have basic song info
            if song_title and song_title != "Unknown Song":
                # Extract date range info
                song_date_details = details_soup1.find("p", {'class': 'e-9935-text encore-text-body-medium-bold encore-internal-color-text-base'})
                if song_date_details:
                    song_date_details_text = song_date_details.text
                    
                    # Parse date range and location
                    parts = song_date_details_text.split('\t· ')
                    if len(parts) == 2:
                        date_range, location = parts
                        start_date_str, end_date_str = date_range.split(' - ')
                        
                        start_date_str = start_date_str.strip()
                        end_date_str = end_date_str.strip()
                        
                        end_date_obj = datetime.strptime(end_date_str, "%b %d, %Y")
                        
                        # Calculate date ranges
                        start_date_7_days_obj = end_date_obj - timedelta(days=6)
                        start_date_27_days_obj = end_date_obj - timedelta(days=28)
                        start_date_12_months_obj = end_date_obj - relativedelta(months=12)
                        
                        start_date_7_days_str = start_date_7_days_obj.strftime("%b %d, %Y")
                        start_date_27_days_str = start_date_27_days_obj.strftime("%b %d, %Y")
                        start_date_12_months_str = start_date_12_months_obj.strftime("%b %d, %Y")
                        
                        # Create date ranges array
                        date_ranges_array = [
                            {
                                'start_date': convert_to_iso_date(start_date_7_days_str),
                                'end_date': convert_to_iso_date(end_date_str),
                                'total_days': "7 days",
                                'location_type': location
                            },
                            {
                                'start_date': convert_to_iso_date(start_date_27_days_str),
                                'end_date': convert_to_iso_date(end_date_str),
                                'total_days': "28 days",
                                'location_type': location
                            },
                            {
                                'start_date': convert_to_iso_date(start_date_12_months_str),
                                'end_date': convert_to_iso_date(end_date_str),
                                'total_days': "12 months",
                                'location_type': location
                            }
                        ]
                        
                        # Extract stats for first date range (7 days)
                        date_range_data = date_ranges_array[0]
                        stats_url = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/song/{song_id}/stats?artistId={ARTIST_ID}&songId={song_id}&fromDate={date_range_data['start_date']}&toDate={date_range_data['end_date']}&metric=streams"
                        
                        print(f"\nFetching stats for {date_range_data['total_days']}...")
                        driver.get(stats_url)
                        time.sleep(5)
                        
                        # Extract hero stats and table stats
                        worldwide_soup = BeautifulSoup(driver.page_source, 'html.parser')
                        hero_soup = worldwide_soup.find('div', {'data-slo-id': 'hero-stats-section'})
                        
                        hero_stats = []
                        if hero_soup:
                            stats_buttons = hero_soup.find_all('button', {'data-slo-id': True})
                            for button in stats_buttons:
                                key_elem = button.find('span')
                                value_elem = button.find('p', {'data-slo-id': 'hero-stats-section-metric'})
                                if key_elem and value_elem:
                                    key = key_elem.get_text(strip=True)
                                    value = value_elem.get_text(strip=True)
                                    hero_stats.append({"key": key, "value": value})
                        
                        # Extract table stats
                        table_stats = []
                        tbody = worldwide_soup.find('tbody')
                        if tbody:
                            data_rows = tbody.find_all('tr')
                            for row in data_rows:
                                cells = row.find_all('td')
                                if len(cells) >= 4:
                                    location = cells[0].get_text(strip=True)
                                    prev_period = cells[1].get_text(strip=True)
                                    this_period = cells[2].get_text(strip=True)
                                    
                                    change_cell = cells[3]
                                    percentage_value = change_cell.get_text(strip=True)
                                    change_description = percentage_value
                                    
                                    change_div = change_cell.find('div')
                                    if change_div and change_div.has_attr('aria-label'):
                                        aria_label = change_div['aria-label'].lower()
                                        if 'decreased' in aria_label:
                                            change_description = f"dropped by {percentage_value}"
                                        elif 'increased' in aria_label:
                                            change_description = f"increased by {percentage_value}"
                                    
                                    row_dict = {
                                        "Location": location,
                                        "Previous Period": prev_period,
                                        "This Period": this_period,
                                        "Change": change_description
                                    }
                                    table_stats.append(row_dict)
                        
                        stats_data = {
                            "hero_stats": hero_stats,
                            "table_stats": table_stats
                        }
                        
                        print("\nStats Data:")
                        print(json.dumps(stats_data, indent=2))
                        
                        # Extract sources of streams
                        sources_url = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/song/{song_id}/source-of-stream"
                        print("\nFetching sources of streams...")
                        driver.get(sources_url)
                        time.sleep(5)
                        
                        sources_soup = BeautifulSoup(driver.page_source, 'html.parser')
                        sources_section = sources_soup.find('section', {'id': 'sources-of-streams'})
                        
                        sources_data = []
                        if sources_section:
                            chart_bars = sources_section.find_all('rect', {'data-testid': 'col-chart-rect'})
                            for bar in chart_bars:
                                label = bar.get('aria-label')
                                if label:
                                    parts = label.split(',')
                                    if len(parts) == 2:
                                        key = parts[0].strip()
                                        value = parts[1].strip()
                                        sources_data.append({"key": key, "value": value})
                        
                        print("\nSources of Streams:")
                        print(json.dumps(sources_data, indent=2))
                        
                        # Extract location data
                        locations_url = f"https://artists.spotify.com/c/artist/{ARTIST_ID}/song/{song_id}/location"
                        print("\nFetching location data...")
                        driver.get(locations_url)
                        time.sleep(5)
                        
                        locations_soup = BeautifulSoup(driver.page_source, 'html.parser')
                        countries_html = locations_soup.find('section', {'id': 'where-they-listen'})
                        cities_html = locations_soup.find('section', {'id': 'top-cities'})
                        
                        countries_list = extract_countries_data(countries_html) if countries_html else []
                        cities_list = extract_cities_data(cities_html) if cities_html else []
                        
                        print("\nTop Countries:")
                        print(json.dumps(countries_list, indent=2))
                        print("\nTop Cities:")
                        print(json.dumps(cities_list, indent=2))
                        
                        # Compile all song data
                        song_data = {
                            'song_title': extracted_data.get('Song', 'Unknown'),
                            'song_id': song_id,
                            'all_time_streams': extracted_data.get('All-time streams', 'N/A'),
                            'release_date': extracted_data.get('Release date', 'N/A'),
                            'song_url': song_url,
                            'stats': stats_data,
                            'sources': sources_data,
                            'countries': countries_list,
                            'cities': cities_list
                        }
                        
                        all_songs_data.append(song_data)
                        print(f"\n[SUCCESS] Scraped song {idx + 1}/{len(all_songs)}: {song_title}")
            
        except Exception as e:
            print(f"\n[ERROR] Failed processing song {idx + 1}: {e}")
            import traceback
            traceback.print_exc()
            failed_songs.append({
                'index': idx + 1,
                'url': song.get('href', 'Unknown'),
                'error': str(e)
            })
            continue
    
    # Save to database
    print("\n" + "="*50)
    print("SAVING DATA TO DATABASE")
    print("="*50)
    
    # Create author (using artist name from overview or default)
    author_name = "Spotify Artist"  # You can extract this from the page if available
    author_id = get_author_id(author_name)
    
    # Get platform ID
    platform_id = get_platform_id("Spotify")
    
    # Check if author_platform relationship exists
    author_platform_id = get_author_platform_id(author_id, platform_id)
    
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    if author_platform_id:
        # Update existing author_platform
        cursor.execute('''
        UPDATE author_platforms 
        SET platform_handle = ?, platform_url = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        ''', (ARTIST_ID, ARTIST_URL, author_platform_id))
        print(f"Updated Spotify account for {author_name} (ID: {author_platform_id})")
    else:
        # Insert new author_platform
        cursor.execute('''
        INSERT INTO author_platforms (author_id, platform_id, platform_handle, followers, 
                                     followings, total_posts, platform_url)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (author_id, platform_id, ARTIST_ID, 'N/A', 'N/A', str(len(all_songs)), ARTIST_URL))
        author_platform_id = cursor.lastrowid
        print(f"Added new Spotify account for {author_name} (ID: {author_platform_id})")
    
    # Save songs data
    for song_data in all_songs_data:
        # Check if song exists
        cursor.execute("SELECT id FROM spotify_songs WHERE song_id = ?", (song_data['song_id'],))
        result = cursor.fetchone()
        
        if result:
            song_db_id = result[0]
            # Update existing song
            cursor.execute('''
            UPDATE spotify_songs 
            SET song_title = ?, all_time_streams = ?, release_date = ?, song_url = ?, 
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            ''', (song_data['song_title'], song_data['all_time_streams'], 
                  song_data['release_date'], song_data['song_url'], song_db_id))
            print(f"Updated song: {song_data['song_title']}")
        else:
            # Insert new song
            cursor.execute('''
            INSERT INTO spotify_songs (author_platform_id, song_title, song_id, all_time_streams, 
                                      release_date, song_url)
            VALUES (?, ?, ?, ?, ?, ?)
            ''', (author_platform_id, song_data['song_title'], song_data['song_id'],
                  song_data['all_time_streams'], song_data['release_date'], song_data['song_url']))
            song_db_id = cursor.lastrowid
            print(f"Added new song: {song_data['song_title']}")
        
        # Save song stats
        stats_json = json.dumps({
            'stats': song_data.get('stats', {}),
            'sources': song_data.get('sources', []),
            'countries': song_data.get('countries', []),
            'cities': song_data.get('cities', [])
        })
        
        cursor.execute('''
        INSERT INTO spotify_song_stats (song_id, date_range, start_date, end_date, 
                                       location_type, stats_json)
        VALUES (?, ?, ?, ?, ?, ?)
        ''', (song_db_id, "7 days", "", "", "Worldwide", stats_json))
    
    conn.commit()
    conn.close()
    
    print(f"\n{'='*50}")
    print(f"SCRAPING COMPLETE!")
    print(f"{'='*50}")
    print(f"[SUCCESS] Successfully scraped: {len(all_songs_data)} songs")
    print(f"[FAILED] Failed to scrape: {len(failed_songs)} songs")
    print(f"[TOTAL] Processed: {len(all_songs_data) + len(failed_songs)}/{len(all_songs)} songs")
    print(f"[DATABASE] Data saved to: {DB_NAME}")
    
    if failed_songs:
        print(f"\n{'='*50}")
        print(f"FAILED SONGS:")
        print(f"{'='*50}")
        for failed in failed_songs:
            print(f"  Song #{failed['index']}: {failed['url']}")
            print(f"    Error: {failed['error']}\n")
    
    print(f"{'='*50}")

except Exception as e:
    print(f"\nError during scraping: {e}")
    import traceback
    traceback.print_exc()

finally:
    # Close the browser
    print("\nClosing browser...")
    driver.quit()

