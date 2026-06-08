import os
import sys
import argparse
from dotenv import load_dotenv
from extractor.models import YouTubeVideo
from extractor.api_extractor import ApiExtractor
from extractor.lib_extractor import LibExtractor
from extractor.exporter import VideoExporter

# Load environment variables from .env if present
load_dotenv()

def parse_args():
    parser = argparse.ArgumentParser(description="YouTube Video Metadata Extractor")
    
    # Inputs
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--urls", type=str, help="Comma-separated YouTube video URLs or path to a text file containing URLs")
    input_group.add_argument("--search", type=str, help="Search query string to search for videos")
    
    # Settings
    parser.add_argument("--max-results", type=int, default=10, help="Maximum search results to return (default: 10)")
    parser.add_argument("--mode", type=str, choices=["api", "lib", "hybrid"], default="hybrid",
                        help="Extraction mode: 'api' (requires API key), 'lib' (yt-dlp, no key), or 'hybrid' (uses API if key exists, else lib)")
    parser.add_argument("--api-key", type=str, default=os.getenv("YOUTUBE_API_KEY"),
                        help="YouTube Data API v3 Key (defaults to YOUTUBE_API_KEY environment variable)")
    
    # Outputs
    parser.add_argument("--output-name", type=str, default="youtube_results", help="Base name of export files (default: youtube_results)")
    parser.add_argument("--output-dir", type=str, default="exports", help="Directory for exported files (default: exports)")
    
    return parser.parse_args()

def read_urls(url_input: str) -> list:
    if not url_input:
        return []
        
    # Check if input is a file path
    if os.path.exists(url_input):
        try:
            with open(url_input, "r", encoding="utf-8") as f:
                return [line.strip() for line in f if line.strip() and not line.strip().startswith("#")]
        except Exception as e:
            print(f"Error reading URL file: {e}")
            sys.exit(1)
            
    # Treat as comma-separated list
    return [u.strip() for u in url_input.split(",") if u.strip()]

def main():
    args = parse_args()
    
    # 1. Gather URLs
    urls = []
    if args.urls:
        urls = read_urls(args.urls)
        print(f"Loaded {len(urls)} URLs to process.")
        if not urls:
            print("No valid URLs provided.")
            return
            
    # 2. Determine mode
    api_key = args.api_key
    mode = args.mode
    
    if mode == "api" and not api_key:
        print("Error: API mode selected but no YouTube API key was provided. Set YOUTUBE_API_KEY in .env or pass it via --api-key.")
        sys.exit(1)
        
    if mode == "hybrid":
        if api_key:
            print("YouTube API Key found. Running in API mode.")
            mode = "api"
        else:
            print("No YouTube API Key found. Running in library-based (yt-dlp) mode.")
            mode = "lib"
            
    # 3. Perform extraction
    results = []
    
    if mode == "api":
        try:
            extractor = ApiExtractor(api_key)
            if args.search:
                print(f"Searching for videos with query: '{args.search}' (max {args.max_results} results)...")
                results = extractor.search_videos(args.search, max_results=args.max_results)
            else:
                print(f"Extracting metadata for {len(urls)} videos using YouTube Data API...")
                results = extractor.get_videos_info(urls)
        except Exception as e:
            print(f"API extraction encountered an error: {e}")
            if args.mode == "hybrid" or args.mode == "lib":
                print("Attempting fallback to yt-dlp library mode...")
                mode = "lib"
            else:
                sys.exit(1)
                
    if mode == "lib":
        extractor = LibExtractor()
        if args.search:
            # yt-dlp search query syntax: "ytsearch10:query"
            query_url = f"ytsearch{args.max_results}:{args.search}"
            print(f"Searching and extracting videos using yt-dlp with query: '{args.search}'...")
            try:
                import yt_dlp
                with yt_dlp.YoutubeDL({'extract_flat': True, 'quiet': True}) as ydl:
                    info = ydl.extract_info(query_url, download=False)
                    entries = info.get('entries', [])
                    urls = [f"https://www.youtube.com/watch?v={entry['id']}" for entry in entries if entry.get('id')]
                print(f"Found {len(urls)} videos. Extracting metadata for each...")
            except Exception as e:
                print(f"Search failed via yt-dlp: {e}")
                sys.exit(1)
        
        # Now extract for URLs list
        for idx, url in enumerate(urls, 1):
            print(f"[{idx}/{len(urls)}] Scraping: {url}")
            try:
                video = extractor.get_video_info(url)
                print(f"    -> Extracted: {video.title} (by {video.channel_title})")
                results.append(video)
            except Exception as e:
                print(f"    -> Error scraping {url}: {e}")
                
    # 4. Export results
    if results:
        print(f"\nSuccessfully extracted metadata for {len(results)} videos.")
        exporter = VideoExporter(args.output_dir)
        paths = exporter.export(results, args.output_name)
        
        print("\nExported files:")
        for fmt, path in paths.items():
            print(f"  - {fmt.upper()}: {path}")
    else:
        print("\nNo metadata extracted. No files generated.")

if __name__ == "__main__":
    main()
