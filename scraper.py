import os
import json
import time
import requests
from pathlib import Path
import google.auth
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
import yt_dlp
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
import cv2

class TikTokYouTubeUploader:
    def __init__(self, youtube_credentials_file="credentials.json"):
        self.youtube_credentials_file = youtube_credentials_file
        self.youtube_service = None
        self.download_folder = "tiktok_downloads"
        self.uploaded_videos = set()  # Track uploaded videos
        self.pending_videos = []  # Track videos that need to be uploaded
        self.last_upload_time = None  # Track last upload time
        self.daily_upload_count = 0  # Track daily upload count
        self.max_daily_uploads = 100  # Default max uploads per day
        self.setup_download_folder()
        
        # Load previously uploaded videos if exists
        self.load_uploaded_videos()
        self.load_pending_videos()
        self.load_upload_time()
        self.load_upload_count()
        
    def setup_download_folder(self):
        """Create download folder if it doesn't exist"""
        Path(self.download_folder).mkdir(exist_ok=True)
    
    def load_uploaded_videos(self):
        """Load list of previously uploaded videos"""
        uploaded_file = "uploaded_videos.json"
        if os.path.exists(uploaded_file):
            try:
                with open(uploaded_file, 'r') as f:
                    self.uploaded_videos = set(json.load(f))
            except:
                self.uploaded_videos = set()
    
    def save_uploaded_videos(self):
        """Save list of uploaded videos"""
        with open("uploaded_videos.json", 'w') as f:
            json.dump(list(self.uploaded_videos), f)
    
    def load_pending_videos(self):
        """Load list of pending videos to upload"""
        pending_file = "pending_videos.json"
        if os.path.exists(pending_file):
            try:
                with open(pending_file, 'r') as f:
                    self.pending_videos = json.load(f)
            except:
                self.pending_videos = []
    
    def save_pending_videos(self):
        """Save list of pending videos"""
        with open("pending_videos.json", 'w') as f:
            json.dump(self.pending_videos, f)
    
    def load_upload_time(self):
        """Load last upload time"""
        time_file = "last_upload_time.json"
        if os.path.exists(time_file):
            try:
                with open(time_file, 'r') as f:
                    self.last_upload_time = json.load(f)
            except:
                self.last_upload_time = None
    
    def save_upload_time(self):
        """Save last upload time"""
        with open("last_upload_time.json", 'w') as f:
            json.dump(self.last_upload_time, f)
    
    def load_upload_count(self):
        """Load daily upload count"""
        count_file = "daily_upload_count.json"
        if os.path.exists(count_file):
            try:
                with open(count_file, 'r') as f:
                    data = json.load(f)
                    # Reset count if it's a new day
                    if data.get('date') != time.strftime('%Y-%m-%d'):
                        self.daily_upload_count = 0
                    else:
                        self.daily_upload_count = data.get('count', 0)
            except:
                self.daily_upload_count = 0
    
    def save_upload_count(self):
        """Save daily upload count"""
        with open("daily_upload_count.json", 'w') as f:
            json.dump({
                'date': time.strftime('%Y-%m-%d'),
                'count': self.daily_upload_count
            }, f)
    
    def check_upload_limit(self):
        """Check if we've hit the upload limit and need to wait"""
        # Check daily upload count
        if self.daily_upload_count >= self.max_daily_uploads:
            print(f"\n⏳ Daily upload limit reached ({self.max_daily_uploads} videos).")
            print("The remaining videos will be saved and uploaded automatically when the limit resets.")
            return True
            
        # Check time-based limit
        if self.last_upload_time:
            time_since_last = time.time() - self.last_upload_time
            if time_since_last < 24 * 3600:  # 24 hours in seconds
                hours_left = (24 * 3600 - time_since_last) / 3600
                print(f"\n⏳ YouTube upload limit reached. Need to wait {hours_left:.1f} hours before next upload.")
                print("The remaining videos will be saved and uploaded automatically when the limit resets.")
                return True
            
        return False
    
    def authenticate_youtube(self):
        """Authenticate with YouTube API"""
        try:
            SCOPES = ['https://www.googleapis.com/auth/youtube.upload']
            
            creds = None
            token_file = 'token.json'
            
            # Load existing token
            if os.path.exists(token_file):
                try:
                    with open(token_file, 'r') as token:
                        creds_data = json.load(token)
                        creds = google.oauth2.credentials.Credentials.from_authorized_user_info(creds_data, SCOPES)
                except Exception as e:
                    print(f"❌ Error loading token: {e}")
                    print("Please delete token.json and try again")
                    return False
            
            # If there are no valid credentials, request authorization
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    try:
                        creds.refresh(Request())
                    except Exception as e:
                        print(f"❌ Error refreshing token: {e}")
                        print("Please delete token.json and try again")
                        return False
                else:
                    # Check if credentials file exists
                    if not os.path.exists(self.youtube_credentials_file):
                        print(f"❌ Credentials file not found: {self.youtube_credentials_file}")
                        print("Please make sure you have downloaded your YouTube API credentials")
                        return False
                    
                    # Check if credentials file has 'web' or 'installed' structure
                    try:
                        with open(self.youtube_credentials_file, 'r') as f:
                            creds_info = json.load(f)
                    except Exception as e:
                        print(f"❌ Error reading credentials file: {e}")
                        return False
                    
                    if 'web' in creds_info:
                        # Convert web credentials to installed app format for local use
                        client_config = {
                            'installed': {
                                'client_id': creds_info['web']['client_id'],
                                'client_secret': creds_info['web']['client_secret'],
                                'auth_uri': creds_info['web']['auth_uri'],
                                'token_uri': creds_info['web']['token_uri'],
                                'redirect_uris': ['http://localhost:8080/', 'urn:ietf:wg:oauth:2.0:oob']
                            }
                        }
                        flow = InstalledAppFlow.from_client_config(client_config, SCOPES)
                    else:
                        # Standard installed app credentials
                        flow = InstalledAppFlow.from_client_secrets_file(
                            self.youtube_credentials_file, SCOPES)
                    
                    # Try different authentication methods
                    try:
                        print("🔑 Attempting to authenticate with YouTube...")
                        creds = flow.run_local_server(port=8080)
                    except Exception as e:
                        print(f"Local server auth failed: {e}")
                        print("Trying console-based authentication...")
                        try:
                            creds = flow.run_console()
                        except Exception as e:
                            print(f"❌ Authentication failed: {e}")
                            return False
                
                # Save credentials for next run
                try:
                    with open(token_file, 'w') as token:
                        token.write(creds.to_json())
                except Exception as e:
                    print(f"❌ Error saving token: {e}")
                    return False
            
            # Build YouTube service
            try:
                self.youtube_service = build('youtube', 'v3', credentials=creds)
                print("✅ YouTube authentication successful!")
                return True
            except Exception as e:
                print(f"❌ Error building YouTube service: {e}")
                return False
                
        except Exception as e:
            print(f"❌ Authentication error: {e}")
            return False
    
    def get_tiktok_videos_selenium(self, profile_url, max_videos=10):
        """Get TikTok video URLs using Selenium (more reliable)"""
        print(f"Fetching TikTok videos from: {profile_url}")
        
        # Setup Chrome options with more realistic settings
        chrome_options = Options()
        chrome_options.add_argument("--headless")
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_argument("--disable-notifications")
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
        
        # Add experimental options
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        
        driver = webdriver.Chrome(options=chrome_options)
        video_urls = []
        
        try:
            # Set page load timeout
            driver.set_page_load_timeout(30)
            
            # Navigate to profile
            driver.get(profile_url)
            print("Waiting for page to load...")
            
            # Wait for initial content to load
            wait = WebDriverWait(driver, 20)
            wait.until(EC.presence_of_element_located((By.TAG_NAME, "body")))
            
            # Initial wait for content
            time.sleep(5)
            
            # Scroll to load more videos
            last_height = driver.execute_script("return document.body.scrollHeight")
            videos_found = 0
            scroll_attempts = 0
            max_scroll_attempts = 10
            
            while videos_found < max_videos and scroll_attempts < max_scroll_attempts:
                # Try different selectors for video elements
                selectors = [
                    'a[href*="/video/"]',
                    'div[data-e2e="user-post-item"] a',
                    'div[class*="DivItemContainer"] a'
                ]
                
                for selector in selectors:
                    try:
                        video_elements = wait.until(
                            EC.presence_of_all_elements_located((By.CSS_SELECTOR, selector))
                        )
                        
                        for element in video_elements[videos_found:]:
                            if videos_found >= max_videos:
                                break
                            
                            try:
                                video_url = element.get_attribute('href')
                                if video_url and video_url not in video_urls:
                                    video_urls.append(video_url)
                                    videos_found += 1
                                    print(f"Found video {videos_found}: {video_url}")
                            except Exception as e:
                                print(f"Error extracting video URL: {e}")
                                continue
                    except Exception as e:
                        print(f"Error with selector {selector}: {e}")
                        continue
                
                # Smooth scroll
                for i in range(3):
                    driver.execute_script(f"window.scrollTo(0, {last_height * (i + 1) / 3});")
                    time.sleep(1)
                
                # Final scroll to bottom
                driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                time.sleep(2)
                
                # Check if we've reached the bottom
                new_height = driver.execute_script("return document.body.scrollHeight")
                if new_height == last_height:
                    scroll_attempts += 1
                else:
                    scroll_attempts = 0
                last_height = new_height
                
                print(f"Scrolled {scroll_attempts + 1} times, found {videos_found} videos")
        
        except Exception as e:
            print(f"Error fetching TikTok videos: {e}")
            # Take screenshot for debugging
            try:
                driver.save_screenshot("error_screenshot.png")
                print("Error screenshot saved as error_screenshot.png")
            except:
                pass
        
        finally:
            driver.quit()
        
        if not video_urls:
            print("No videos found. This might be due to:")
            print("1. TikTok's anti-scraping measures")
            print("2. The profile might be private or doesn't exist")
            print("3. Network connectivity issues")
            print("Try running the script again or check the profile URL")
        
        return video_urls
    
    def download_tiktok_video(self, video_url):
        """Download TikTok video using yt-dlp"""
        try:
            # Clean up any existing files first
            for file in os.listdir(self.download_folder):
                if file.endswith(('.mp4', '.webm', '.mkv', '.info.json')):
                    try:
                        os.remove(os.path.join(self.download_folder, file))
                    except:
                        pass

            ydl_opts = {
                'outtmpl': f'{self.download_folder}/%(title)s.%(ext)s',
                'format': 'best[height<=720]',  # Download best quality up to 720p
                'writeinfojson': True,  # Save metadata
                'overwrites': True,  # Force overwrite existing files
            }
            
            video_file = None
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                # Extract info first
                info = ydl.extract_info(video_url, download=False)
                title = info.get('title', 'TikTok Video')
                description = info.get('description', '')
                
                # Download the video
                ydl.download([video_url])
                
                # Find the downloaded file
                for file in os.listdir(self.download_folder):
                    if file.startswith(title.replace('/', '_')[:50]) and file.endswith(('.mp4', '.webm', '.mkv')):
                        video_file = os.path.join(self.download_folder, file)
                        break
                
                if not video_file:
                    raise Exception("Could not find downloaded video file")
                
                return {
                    'file_path': video_file,
                    'title': title,
                    'description': description,
                    'original_url': video_url
                }
        
        except Exception as e:
            print(f"Error downloading video {video_url}: {e}")
            return None
    
    def generate_engaging_description(self, original_title, original_url, original_desc):
        """Generate an engaging description that avoids copyright issues"""
        # Remove any copyright notices and create original description
        desc_lines = original_desc.split('\n')
        filtered_desc = [line for line in desc_lines if not any(x in line.lower() for x in 
            ['copyright', '©', 'tm', 'all rights reserved', 'sony', 'universal', 'warner', 'disney', 'paramount', 'fox', 'lionsgate'])]
        
        # Create engaging description with original content
        description = f"""🎬 {original_title}

🔥 This incredible moment will leave you speechless! 

📱 Watch the full video on TikTok: {original_url}

💫 Follow us for more amazing content and behind-the-scenes moments!

🎯 Turn on notifications to never miss our uploads!

📈 Join our growing community of entertainment enthusiasts!

#shorts #viral #trending #entertainment #fyp #behindthescenes #moments #film #cinema #viralvideo #trendingvideo #youtubeshorts #shortsvideo #shortcontent

⚠️ Disclaimer: This content is shared for entertainment purposes only. All rights belong to their respective owners. This video is not monetized and is shared under fair use principles for commentary, criticism, and educational purposes.

{chr(10).join(filtered_desc)}"""
        
        return description

    def generate_engaging_title(self, original_title, is_short=False):
        """Generate an engaging title that avoids copyright issues"""
        # Remove copyright notices and create original title
        title = original_title
        copyright_terms = ['©', 'TM', 'All Rights Reserved', 'Sony', 'Universal', 'Warner', 'Disney', 'Paramount', 'Fox', 'Lionsgate']
        for term in copyright_terms:
            title = title.replace(term, '')
        
        # Add engaging prefixes for shorts
        if is_short:
            prefixes = [
                "🔥 This Moment Is INSANE! ",
                "🎬 You Won't Believe This! ",
                "⚡️ Most Epic Moment! ",
                "💫 Behind The Scenes: ",
                "🌟 This Changed Everything! ",
                "🎯 The Best Scene Ever! ",
                "💥 Mind-Blowing Moment! ",
                "✨ Iconic Scene Alert! ",
                "🎪 You Need To See This! ",
                "🎭 The Moment We've All Been Waiting For! "
            ]
        else:
            prefixes = [
                "🎬 Must Watch: ",
                "🔥 Viral Moment: ",
                "✨ Behind the Scenes: ",
                "🌟 Epic Scene: ",
                "💫 Iconic Moment: "
            ]
        
        # Clean up the title
        title = title.strip()
        # Remove any remaining copyright symbols or notices
        title = ' '.join([word for word in title.split() if not any(c in word for c in ['©', '™', '®'])])
        if len(title) > 70:  # YouTube title length limit
            title = title[:67] + "..."
        
        # Add random engaging prefix
        import random
        prefix = random.choice(prefixes)
        return f"{prefix}{title}"

    def cleanup_files(self, video_info):
        """Clean up downloaded files after successful upload"""
        try:
            # Clean up video file
            if os.path.exists(video_info['file_path']):
                os.remove(video_info['file_path'])
                print(f"✅ Deleted video file: {os.path.basename(video_info['file_path'])}")
            
            # Clean up info.json file
            info_json = video_info['file_path'].rsplit('.', 1)[0] + '.info.json'
            if os.path.exists(info_json):
                os.remove(info_json)
                print(f"✅ Deleted metadata file: {os.path.basename(info_json)}")
            
            # Clean up any other related files
            base_name = os.path.splitext(video_info['file_path'])[0]
            for file in os.listdir(self.download_folder):
                if file.startswith(os.path.basename(base_name)):
                    try:
                        os.remove(os.path.join(self.download_folder, file))
                        print(f"✅ Deleted related file: {file}")
                    except:
                        pass
                        
        except Exception as e:
            print(f"⚠️ Warning: Could not delete some temporary files: {e}")

    def upload_to_youtube(self, video_info, privacy_status='public'):
        """Upload video to YouTube"""
        if not video_info or not video_info['file_path']:
            return False
        
        try:
            # Check if video was already uploaded
            if video_info['original_url'] in self.uploaded_videos:
                print(f"⏭️ Skipping already uploaded video: {video_info['title']}")
                return True
            
            # Check upload limit
            if self.check_upload_limit():
                return False
            
            # Get video duration
            cap = cv2.VideoCapture(video_info['file_path'])
            duration = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) / cap.get(cv2.CAP_PROP_FPS))
            cap.release()
            
            # Check if it's a short
            is_short = duration <= 60
            
            # Generate engaging title and description
            title = self.generate_engaging_title(video_info['title'], is_short)
            description = self.generate_engaging_description(
                video_info['title'],
                video_info['original_url'],
                video_info['description']
            )
            
            # Prepare video metadata
            body = {
                'snippet': {
                    'title': title,
                    'description': description,
                    'tags': [
                        'shorts', 'viral', 'trending', 'entertainment', 'fyp',
                        'behind the scenes', 'movie moments', 'film clips',
                        'entertainment', 'viral content', 'trending videos',
                        'movie scenes', 'film moments', 'cinema',
                        'youtube shorts', 'short video', 'short content',
                        'behindthescenes', 'moviemoments',
                        'film', 'cinema', 'viralvideo', 'trendingvideo',
                        'youtubeshorts', 'shortsvideo', 'shortcontent'
                    ],
                    'categoryId': '24'  # Entertainment category
                },
                'status': {
                    'privacyStatus': privacy_status,
                    'selfDeclaredMadeForKids': False,
                    'madeForKids': False
                }
            }
            
            # Add shorts metadata if video is under 60 seconds
            if is_short:
                body['snippet']['title'] = f"#shorts {title}"
                # Add more engaging tags for shorts
                body['snippet']['tags'].extend([
                    'shorts', 'youtube shorts', 'short video', 'short content',
                    'viral shorts', 'trending shorts', 'entertainment shorts',
                    'film shorts', 'cinema shorts'
                ])
            
            # Create media upload object
            media = MediaFileUpload(
                video_info['file_path'],
                chunksize=-1,
                resumable=True,
                mimetype='video/*'
            )
            
            # Execute upload
            request = self.youtube_service.videos().insert(
                part=','.join(body.keys()),
                body=body,
                media_body=media
            )
            
            try:
                response = request.execute()
                video_id = response['id']
                print(f"✅ Uploaded: {title} - https://youtube.com/watch?v={video_id}")
                
                # Update upload tracking
                self.last_upload_time = time.time()
                self.save_upload_time()
                self.daily_upload_count += 1
                self.save_upload_count()
                
                # Add to uploaded videos set
                self.uploaded_videos.add(video_info['original_url'])
                self.save_uploaded_videos()
                
                # Close the media file
                media.stream().close()
                
                # Wait a moment to ensure the file is fully released
                time.sleep(2)
                
                # Clean up all downloaded files
                self.cleanup_files(video_info)
                
                return True
                
            except HttpError as e:
                if 'uploadLimitExceeded' in str(e):
                    print("❌ YouTube daily upload limit reached. Please try again tomorrow.")
                    print("The video will be saved and uploaded automatically when the limit resets.")
                    # Update upload tracking
                    self.last_upload_time = time.time()
                    self.save_upload_time()
                    self.daily_upload_count += 1
                    self.save_upload_count()
                    # Keep the video in pending list
                    return False
                else:
                    print(f"❌ YouTube upload error: {e}")
                    return False
                
        except Exception as e:
            print(f"❌ Upload error: {e}")
            return False
    
    def process_tiktok_profile(self, profile_url, max_videos=10, privacy_status='public'):
        """Main function to process entire TikTok profile"""
        print("🚀 Starting TikTok to YouTube transfer...")
        
        # Authenticate with YouTube
        self.authenticate_youtube()
        
        # Get TikTok video URLs
        video_urls = self.get_tiktok_videos_selenium(profile_url, max_videos)
        
        if not video_urls:
            print("❌ No videos found!")
            return
        
        print(f"📹 Found {len(video_urls)} videos to process")
        
        # Add new videos to pending list
        for url in video_urls:
            if url not in self.uploaded_videos and url not in [v['url'] for v in self.pending_videos]:
                self.pending_videos.append({
                    'url': url,
                    'profile_url': profile_url,
                    'status': 'pending'
                })
        
        self.save_pending_videos()
        
        # Process pending videos
        self.process_pending_videos(privacy_status)
    
    def process_pending_videos(self, privacy_status='public'):
        """Process all pending videos"""
        if not self.pending_videos:
            print("No pending videos to process!")
            return
        
        print(f"\n📋 Found {len(self.pending_videos)} pending videos")
        successful_uploads = 0
        
        # Ensure YouTube service is initialized
        if not self.youtube_service:
            print("🔑 Authenticating with YouTube...")
            if not self.authenticate_youtube():
                print("❌ Failed to authenticate with YouTube. Please check your credentials.")
                return
        
        for i, video in enumerate(self.pending_videos, 1):
            if video['status'] == 'completed':
                continue
                
            print(f"\n📥 Processing video {i}/{len(self.pending_videos)}: {video['url']}")
            
            # Download video
            video_info = self.download_tiktok_video(video['url'])
            if not video_info:
                print(f"❌ Failed to download video {i}")
                continue
            
            # Upload to YouTube
            if self.upload_to_youtube(video_info, privacy_status):
                successful_uploads += 1
                video['status'] = 'completed'
                self.save_pending_videos()
            
            # Rate limiting - wait between uploads
            if i < len(self.pending_videos):
                print("⏳ Waiting 10 seconds before next upload...")
                time.sleep(10)
        
        print(f"\n✅ Process complete! {successful_uploads}/{len(self.pending_videos)} videos uploaded successfully")
        
        # Clean up completed videos from pending list
        self.pending_videos = [v for v in self.pending_videos if v['status'] != 'completed']
        self.save_pending_videos()

def show_menu():
    """Display interactive menu"""
    while True:
        print("\n=== TikTok to YouTube Uploader ===")
        print("1. Continue with incomplete uploads")
        print("2. Download new videos from same username")
        print("3. Download videos from different username")
        print("4. Check upload limits and status")
        print("5. Exit")
        
        choice = input("\nEnter your choice (1-5): ").strip()
        
        if choice == '1':
            uploader = TikTokYouTubeUploader("credentials.json")
            if not uploader.pending_videos:
                print("No pending videos to process!")
                continue
            print(f"Found {len(uploader.pending_videos)} pending videos")
            uploader.process_pending_videos()
        
        elif choice == '2':
            if not uploader.pending_videos:
                print("No previous username found!")
                continue
            last_profile = uploader.pending_videos[0]['profile_url']
            max_videos = int(input("How many videos to download? (default: 10): ") or "10")
            uploader = TikTokYouTubeUploader("credentials.json")
            uploader.process_tiktok_profile(last_profile, max_videos)
        
        elif choice == '3':
            username = input("Enter TikTok username (without @): ").strip()
            max_videos = int(input("How many videos to download? (default: 10): ") or "10")
            profile_url = f"https://www.tiktok.com/@{username}"
            uploader = TikTokYouTubeUploader("credentials.json")
            uploader.process_tiktok_profile(profile_url, max_videos)
        
        elif choice == '4':
            uploader = TikTokYouTubeUploader("credentials.json")
            print("\n=== Upload Status ===")
            print(f"Daily uploads: {uploader.daily_upload_count}/{uploader.max_daily_uploads}")
            if uploader.last_upload_time:
                time_since_last = time.time() - uploader.last_upload_time
                hours_left = max(0, (24 * 3600 - time_since_last) / 3600)
                print(f"Time until next upload: {hours_left:.1f} hours")
            print(f"Pending videos: {len(uploader.pending_videos)}")
            print(f"Total uploaded videos: {len(uploader.uploaded_videos)}")
        
        elif choice == '5':
            print("Goodbye!")
            break
        
        else:
            print("Invalid choice! Please try again.")

def main():
    show_menu()

if __name__ == "__main__":
    main()