import re
from googleapiclient.discovery import build
from typing import List, Dict, Any, Optional
from .models import YouTubeVideo
from .lib_extractor import extract_video_id

def parse_iso_duration(duration_str: str) -> str:
    # Parses YouTube ISO 8601 duration e.g., 'PT1H2M10S', 'PT15M', 'PT45S'
    pattern = re.compile(
        r'P?(?:(?P<days>\d+)D)?T?(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?'
    )
    match = pattern.match(duration_str)
    if not match:
        return "00:00"
        
    parts = match.groupdict()
    days = int(parts.get('days') or 0)
    hours = int(parts.get('hours') or 0) + (days * 24)
    minutes = int(parts.get('minutes') or 0)
    seconds = int(parts.get('seconds') or 0)
    
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}" if 'secs' in locals() else f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    else:
        return f"{minutes:02d}:{seconds:02d}"

def clean_published_date(date_str: str) -> str:
    # date_str is typically ISO format: "2023-10-24T18:30:00Z"
    if not date_str:
        return "Unknown"
    if "T" in date_str:
        return date_str.split("T")[0]
    return date_str

class ApiExtractor:
    """
    Extracts YouTube video metadata using the official YouTube Data API v3.
    Requires an API key.
    """
    
    def __init__(self, api_key: str):
        if not api_key:
            raise ValueError("YouTube API key is required for ApiExtractor.")
        self.youtube = build("youtube", "v3", developerKey=api_key)

    def get_videos_info(self, urls_or_ids: List[str]) -> List[YouTubeVideo]:
        video_ids = []
        url_map = {} # Map video ID to original URL
        
        for item in urls_or_ids:
            if "youtube.com" in item or "youtu.be" in item or "shorts/" in item:
                vid = extract_video_id(item)
                if vid:
                    video_ids.append(vid)
                    url_map[vid] = item
            else:
                # Treat as pure video ID
                video_ids.append(item)
                url_map[item] = f"https://www.youtube.com/watch?v={item}"
                
        if not video_ids:
            return []
            
        results = []
        # YouTube allows batching up to 50 video IDs per request
        chunk_size = 50
        for i in range(0, len(video_ids), chunk_size):
            chunk = video_ids[i:i + chunk_size]
            ids_str = ",".join(chunk)
            
            response = self.youtube.videos().list(
                part="snippet,contentDetails,statistics",
                id=ids_str
            ).execute()
            
            items = response.get("items", [])
            # Map response items back to preserving the chunk order
            item_map = {item["id"]: item for item in items}
            
            for vid in chunk:
                if vid not in item_map:
                    continue
                item = item_map[vid]
                snippet = item.get("snippet", {})
                content_details = item.get("contentDetails", {})
                statistics = item.get("statistics", {})
                
                # Fetch statistics
                view_count = int(statistics.get("viewCount")) if "viewCount" in statistics else None
                like_count = int(statistics.get("likeCount")) if "likeCount" in statistics else None
                comment_count = int(statistics.get("commentCount")) if "commentCount" in statistics else None
                
                # Thumbnails: try maxres, fallback to high, then medium, then default
                thumbnails = snippet.get("thumbnails", {})
                thumbnail_url = ""
                for resolution in ["maxres", "standard", "high", "medium", "default"]:
                    if resolution in thumbnails:
                        thumbnail_url = thumbnails[resolution].get("url", "")
                        break
                
                duration = parse_iso_duration(content_details.get("duration", "PT0S"))
                published_at = clean_published_date(snippet.get("publishedAt", ""))
                
                video = YouTubeVideo(
                    url=url_map[vid],
                    video_id=vid,
                    title=snippet.get("title", "Unknown Title"),
                    channel_title=snippet.get("channelTitle", "Unknown Channel"),
                    channel_id=snippet.get("channelId", "Unknown"),
                    published_at=published_at,
                    duration=duration,
                    view_count=view_count,
                    like_count=like_count,
                    comment_count=comment_count,
                    description=snippet.get("description", ""),
                    tags=snippet.get("tags") or [],
                    extraction_source="api",
                    available_resolutions=["1080p", "720p", "480p", "360p", "240p", "144p"]
                )
                results.append(video)
                
        return results

    def search_videos(self, query: str, max_results: int = 10) -> List[YouTubeVideo]:
        """
        Search for videos by keyword and return their full metadata.
        """
        response = self.youtube.search().list(
            q=query,
            part="id",
            type="video",
            maxResults=max_results
        ).execute()
        
        items = response.get("items", [])
        video_ids = [item["id"]["videoId"] for item in items if "videoId" in item.get("id", {})]
        
        if not video_ids:
            return []
            
        return self.get_videos_info(video_ids)
