import re
import datetime
import yt_dlp
from typing import Optional
from .models import YouTubeVideo

def format_duration(seconds: Optional[float]) -> str:
    if not seconds:
        return "00:00"
    
    seconds = int(seconds)
    hours = seconds // 3600
    minutes = (seconds % 3600) // 60
    secs = seconds % 60
    
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    else:
        return f"{minutes:02d}:{secs:02d}"

def parse_upload_date(date_str: Optional[str]) -> str:
    # yt-dlp date format is YYYYMMDD
    if not date_str or not re.match(r'^\d{8}$', date_str):
        return "Unknown"
    try:
        dt = datetime.datetime.strptime(date_str, "%Y%m%d")
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return date_str

def extract_video_id(url: str) -> str:
    # Extract YouTube video ID using simple regex
    patterns = [
        r'(?:v=|\/)([0-9A-Za-z_-]{11}).*',
        r'(?:embed\/|v\/|vi\/|ytscreeningroom\?v=)([0-9A-Za-z_-]{11})',
        r'youtu\.be\/([0-9A-Za-z_-]{11})',
        r'(?:shorts\/)([0-9A-Za-z_-]{11})'
    ]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    return ""

class LibExtractor:
    """
    Extracts YouTube video metadata using the yt-dlp library.
    No API keys required.
    """
    
    def __init__(self):
        self.ydl_opts = {
            'skip_download': True,
            'extract_flat': False,
            'quiet': True,
            'no_warnings': True,
            'nocheckcertificate': True,
            'ignoreerrors': True,
            'format': 'best',
            # Add a realistic user-agent to avoid request throttling
            'http_headers': {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0.0.0 Safari/537.36'
            }
        }
        
    def get_video_info(self, url: str) -> YouTubeVideo:
        extracted_id = extract_video_id(url)
        
        with yt_dlp.YoutubeDL(self.ydl_opts) as ydl:
            info = ydl.extract_info(url, download=False)
            
        if not info:
            raise ValueError(f"Could not extract metadata from URL: {url}")
            
        # Parse fields with defaults
        video_id = info.get('id') or extracted_id or "Unknown"
        title = info.get('title') or "Unknown Title"
        channel_title = info.get('uploader') or info.get('channel') or "Unknown Channel"
        channel_id = info.get('channel_id') or "Unknown"
        
        # Parse dates and durations
        raw_date = info.get('upload_date')
        published_at = parse_upload_date(raw_date)
        
        raw_duration = info.get('duration')
        duration = format_duration(raw_duration)
        
        # Numbers
        view_count = info.get('view_count')
        like_count = info.get('like_count')
        comment_count = info.get('comment_count')
        
        description = info.get('description') or ""
        tags = info.get('tags') or []
        thumbnail_url = info.get('thumbnail') or ""
        
        # If thumbnail URL is not present, construct standard high resolution thumbnail URL (only for YouTube)
        if not thumbnail_url and video_id != "Unknown":
            if "youtube.com" in url or "youtu.be" in url:
                thumbnail_url = f"https://img.youtube.com/vi/{video_id}/maxresdefault.jpg"
            else:
                thumbnail_url = "https://via.placeholder.com/640x360?text=No+Thumbnail"
            
        # Collect available resolutions
        formats = info.get('formats', []) or []
        standard_heights = {2160, 1440, 1080, 720, 540, 480, 360, 240, 144}
        resolutions = set()
        for f in formats:
            w = f.get('width')
            h = f.get('height')
            if w and h:
                res_val = min(w, h)
            elif h:
                res_val = h
            else:
                continue
                
            if res_val in standard_heights and f.get('vcodec') != 'none':
                resolutions.add(f"{res_val}p")
                
        def res_key(r):
            try:
                return int(r.replace('p', ''))
            except ValueError:
                return 0
        sorted_resolutions = sorted(list(resolutions), key=res_key, reverse=True)

        return YouTubeVideo(
            url=url,
            video_id=video_id,
            title=title,
            channel_title=channel_title,
            channel_id=channel_id,
            published_at=published_at,
            duration=duration,
            view_count=view_count,
            like_count=like_count,
            comment_count=comment_count,
            description=description,
            tags=tags,
            thumbnail_url=thumbnail_url,
            extraction_source='lib',
            available_resolutions=sorted_resolutions
        )
