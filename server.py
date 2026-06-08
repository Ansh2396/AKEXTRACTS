import os
import uuid
import threading
import sys
import re
import shutil
import logging
from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
from dotenv import load_dotenv
import yt_dlp

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] (%(filename)s:%(lineno)d) %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger("youtube_downloader")

from extractor.models import YouTubeVideo
from extractor.api_extractor import ApiExtractor
from extractor.lib_extractor import LibExtractor

def is_youtube_url(url: str) -> bool:
    return any(domain in url.lower() for domain in ["youtube.com", "youtu.be", "youtube-nocookie.com"])

load_dotenv()

# Augment PATH to ensure ffmpeg is found on macOS (Homebrew paths)
for p in ["/usr/local/bin", "/opt/homebrew/bin"]:
    if p not in os.environ["PATH"]:
        os.environ["PATH"] += os.pathsep + p

app = Flask(__name__, static_folder='web', static_url_path='')
CORS(app)

# In-memory database of metadata extraction jobs
jobs = {}
jobs_lock = threading.Lock()

# Define downloads directory
DOWNLOADS_DIR = os.path.join(os.path.dirname(__file__), "downloads")
os.makedirs(DOWNLOADS_DIR, exist_ok=True)

# In-memory database of download jobs
download_jobs = {}
download_jobs_lock = threading.Lock()

class DownloadCancelled(Exception):
    """Custom exception thrown to abort yt-dlp download process."""
    pass

class ExtractionJob:
    def __init__(self, job_id: str, urls: list, search: str, mode: str, api_key: str, max_results: int):
        self.job_id = job_id
        self.urls = urls
        self.search = search
        self.mode = mode
        self.api_key = api_key
        self.max_results = max_results
        
        self.status = "queued" # queued, running, completed, failed
        self.progress = {
            "current": 0,
            "total": 0,
            "message": "Initializing extraction job..."
        }
        self.results = []
        self.error_message = None

    def run(self):
        try:
            self.status = "running"
            
            # Determine API vs Lib
            run_mode = self.mode
            if run_mode == "hybrid":
                if self.api_key:
                    run_mode = "api"
                else:
                    run_mode = "lib"
                    
            if run_mode == "api" and not self.api_key:
                raise ValueError("YouTube API Key is required for API mode. Please provide a valid key.")

            results_list = []
            
            # 1. API Mode
            if run_mode == "api":
                self.progress["message"] = "Initializing YouTube API v3 Client..."
                extractor = ApiExtractor(self.api_key)
                
                if self.search:
                    self.progress["message"] = f"Searching YouTube for '{self.search}'..."
                    results_list = extractor.search_videos(self.search, max_results=self.max_results)
                else:
                    # Separate YouTube and non-YouTube URLs
                    yt_urls = []
                    non_yt_urls = []
                    for url in self.urls:
                        if is_youtube_url(url):
                            yt_urls.append(url)
                        else:
                            non_yt_urls.append(url)

                    self.progress["total"] = len(self.urls)
                    
                    if yt_urls:
                        self.progress["message"] = f"Extracting {len(yt_urls)} video(s) via YouTube API..."
                        results_list = extractor.get_videos_info(yt_urls)
                        self.progress["current"] = len(results_list)

                    if non_yt_urls:
                        lib_extractor = LibExtractor()
                        for idx, url in enumerate(non_yt_urls, len(results_list) + 1):
                            self.progress["current"] = idx
                            self.progress["message"] = f"Extracting metadata for video {idx} of {len(self.urls)} (non-YouTube URL)..."
                            try:
                                video = lib_extractor.get_video_info(url)
                                results_list.append(video)
                            except Exception as e:
                                print(f"Error extracting {url}: {e}", file=sys.stderr)
                    
            # 2. Lib Mode (yt-dlp)
            elif run_mode == "lib":
                extractor = LibExtractor()
                target_urls = []
                
                if self.search:
                    self.progress["message"] = f"Searching YouTube via yt-dlp for '{self.search}'..."
                    query_url = f"ytsearch{self.max_results}:{self.search}"
                    with yt_dlp.YoutubeDL({'extract_flat': True, 'quiet': True}) as ydl:
                        info = ydl.extract_info(query_url, download=False)
                        entries = info.get('entries', [])
                        target_urls = [f"https://www.youtube.com/watch?v={entry['id']}" for entry in entries if entry.get('id')]
                else:
                    target_urls = self.urls
                    
                self.progress["total"] = len(target_urls)
                
                for idx, url in enumerate(target_urls, 1):
                    self.progress["current"] = idx
                    self.progress["message"] = f"Extracting metadata for video {idx} of {len(target_urls)}..."
                    try:
                        video = extractor.get_video_info(url)
                        results_list.append(video)
                    except Exception as e:
                        print(f"Error extracting {url}: {e}", file=sys.stderr)
            
            # Store results
            self.results = results_list
            self.status = "completed"
            self.progress["message"] = f"Successfully completed. Extracted {len(results_list)} video(s)."
            
        except Exception as e:
            self.status = "failed"
            self.error_message = str(e)
            self.progress["message"] = f"Failed: {self.error_message}"

def clean_filename(name: str) -> str:
    # Remove characters unsafe for file names
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()

def cleanup_partial_files(video_id, suffix):
    try:
        for file in os.listdir(DOWNLOADS_DIR):
            if file.startswith(f"{video_id}{suffix}."):
                os.remove(os.path.join(DOWNLOADS_DIR, file))
    except Exception as e:
        print(f"Error cleaning up partial files: {e}", file=sys.stderr)

def make_progress_hook(job_id):
    def hook(d):
        # Check if download job was cancelled
        with download_jobs_lock:
            if job_id in download_jobs and download_jobs[job_id].get('cancelled', False):
                raise DownloadCancelled("Download cancelled by user.")

        if d['status'] == 'downloading':
            total = d.get('total_bytes') or d.get('total_bytes_estimate') or 0
            downloaded = d.get('downloaded_bytes', 0)
            percent_str = "0%"
            if total > 0:
                percent = int((downloaded / total) * 100)
                percent_str = f"{percent}%"
                
            # Format speed
            speed = d.get('speed')
            speed_str = "0 KB/s"
            if speed:
                if speed >= 1024 * 1024:
                    speed_str = f"{speed / (1024 * 1024):.1f} MB/s"
                elif speed >= 1024:
                    speed_str = f"{speed / 1024:.0f} KB/s"
                else:
                    speed_str = f"{speed} B/s"
                    
            # Format ETA
            eta = d.get('eta')
            eta_str = "Unknown"
            if eta is not None:
                mins = eta // 60
                secs = eta % 60
                if mins > 0:
                    eta_str = f"{mins}m {secs}s"
                else:
                    eta_str = f"{secs}s"
                    
            # Format Size
            size_str = "Unknown size"
            if total > 0:
                size_str = f"{total / (1024 * 1024):.1f} MB"
            elif downloaded > 0:
                size_str = f"{downloaded / (1024 * 1024):.1f} MB (estimate)"
                
            # Update progress status
            with download_jobs_lock:
                if job_id in download_jobs:
                    download_jobs[job_id]['progress'] = percent_str
                    download_jobs[job_id]['speed'] = speed_str
                    download_jobs[job_id]['eta'] = eta_str
                    download_jobs[job_id]['size'] = size_str
                    download_jobs[job_id]['message'] = f"Downloading: {percent_str} @ {speed_str} (ETA: {eta_str})"
                    
        elif d['status'] == 'finished':
            with download_jobs_lock:
                if job_id in download_jobs:
                    download_jobs[job_id]['status'] = "merging"
                    download_jobs[job_id]['progress'] = "99%"
                    download_jobs[job_id]['message'] = "Merging audio and video streams using FFmpeg..."
    return hook

def run_media_download_job(job_id, video_id, media_type, quality, url=None):
    if not url:
        url = f"https://www.youtube.com/watch?v={video_id}"
    suffix = f"_audio_{quality}" if media_type == 'mp3' else f"_video_{quality}"
    
    try:
        # Get video title first for descriptive download filename
        try:
            with yt_dlp.YoutubeDL({'quiet': True, 'nocheckcertificate': True}) as ydl:
                info = ydl.extract_info(url, download=False)
                video_title = info.get('title', video_id)
        except Exception:
            video_title = video_id
            
        safe_title = clean_filename(video_title)
        has_ffmpeg = shutil.which('ffmpeg') is not None
        
        # Speed optimized base options
        base_opts = {
            'quiet': True,
            'nocheckcertificate': True,
            'concurrent_fragment_downloads': 10, # Download 10 fragments in parallel (maximum speed)
            'buffersize': 1024 * 256, # 256KB buffer size for network chunk retrieval
            'progress_hooks': [make_progress_hook(job_id)],
        }
        
        # Update job status to running
        with download_jobs_lock:
            if job_id in download_jobs:
                download_jobs[job_id]["status"] = "downloading"
        
        if media_type == 'mp3':
            if has_ffmpeg:
                # Transcode quality mapped standard high quality MP3 conversion
                pref_quality = '320' if quality == 'best' else ('192' if quality == '192k' else ('128' if quality == '128k' else '64'))
                ydl_opts = {
                    **base_opts,
                    'format': 'bestaudio/best',
                    'postprocessors': [{
                        'key': 'FFmpegExtractAudio',
                        'preferredcodec': 'mp3',
                        'preferredquality': pref_quality,
                    }],
                    'outtmpl': os.path.join(DOWNLOADS_DIR, f"{video_id}_audio_{quality}.%(ext)s"),
                }
            else:
                # Fallback to direct raw audio stream download with capped bitrate
                if quality == '192k':
                    audio_fmt = "bestaudio[abr<=192]/bestaudio/best"
                elif quality == '128k':
                    audio_fmt = "bestaudio[abr<=128]/bestaudio/best"
                elif quality == '64k':
                    audio_fmt = "bestaudio[abr<=64]/bestaudio/best"
                else: # best
                    audio_fmt = "bestaudio/best"
                    
                ydl_opts = {
                    **base_opts,
                    'format': audio_fmt,
                    'outtmpl': os.path.join(DOWNLOADS_DIR, f"{video_id}_audio_{quality}.%(ext)s"),
                }
        else: # mp4 video
            if quality != 'best' and quality.endswith('p'):
                try:
                    height = int(quality.replace('p', ''))
                    video_fmt = (
                        f"bestvideo[height<={height}][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
                        f"bestvideo[width<={height}][ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/"
                        f"bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                        f"bestvideo[width<={height}][ext=mp4]+bestaudio[ext=m4a]/"
                        f"bestvideo[height<={height}]+bestaudio/"
                        f"bestvideo[width<={height}]+bestaudio/"
                        f"best[height<={height}]/best[width<={height}]/best"
                    )
                except ValueError:
                    video_fmt = "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
            else: # best
                video_fmt = "bestvideo[ext=mp4][vcodec^=avc1]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best"
                
            ydl_opts = {
                **base_opts,
                'format': video_fmt,
                'outtmpl': os.path.join(DOWNLOADS_DIR, f"{video_id}_video_{quality}.%(ext)s"),
            }
            if has_ffmpeg:
                ydl_opts['merge_output_format'] = 'mp4'
                
        # Run download
        logger.info(f"Triggering yt-dlp download for job {job_id} on video {video_id} using formats: {ydl_opts.get('format')}")
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])
            
        # Locate the final file
        downloaded_file = None
        downloaded_ext = None
        for file in os.listdir(DOWNLOADS_DIR):
            if file.startswith(f"{video_id}{suffix}."):
                downloaded_file = os.path.join(DOWNLOADS_DIR, file)
                downloaded_ext = file.split('.')[-1]
                break
                
        if not downloaded_file or not os.path.exists(downloaded_file):
            raise Exception("Downloaded media file could not be resolved on disk.")
            
        quality_label = "Best" if quality == "best" else (quality.upper() if media_type == "mp4" else f"{quality}")
        download_filename = f"{safe_title} ({quality_label}).{downloaded_ext}"
        
        with download_jobs_lock:
            if job_id in download_jobs:
                download_jobs[job_id]["status"] = "completed"
                download_jobs[job_id]["progress"] = "100%"
                download_jobs[job_id]["message"] = "Download complete."
                download_jobs[job_id]["file_path"] = downloaded_file
                download_jobs[job_id]["download_name"] = download_filename
                
    except DownloadCancelled:
        logger.info(f"Download job {job_id} cancelled by user.")
        with download_jobs_lock:
            if job_id in download_jobs:
                download_jobs[job_id]["status"] = "cancelled"
                download_jobs[job_id]["message"] = "Cancelled by user."
        cleanup_partial_files(video_id, suffix)
        
    except Exception as e:
        error_msg = str(e)
        logger.error(f"Background download failed: {error_msg}")
        
        # User-friendly error mapping
        friendly_msg = "Download failed."
        if "confirm age" in error_msg or "Sign in" in error_msg or "confirm your age" in error_msg:
            friendly_msg = "This video is age-restricted and requires authorization to download."
        elif "Private video" in error_msg:
            friendly_msg = "This video is private and cannot be downloaded."
        elif "not available in your country" in error_msg or "region-locked" in error_msg:
            friendly_msg = "This video is region-locked / unavailable in this region."
        elif "Connection" in error_msg or "HTTP Error 403" in error_msg or "Unable to download" in error_msg:
            friendly_msg = "Network or block error. Please try again or check connection."
        else:
            friendly_msg = f"Failed: {error_msg}"
            
        with download_jobs_lock:
            if job_id in download_jobs:
                download_jobs[job_id]["status"] = "failed"
                download_jobs[job_id]["message"] = friendly_msg
        cleanup_partial_files(video_id, suffix)

@app.route('/')
def index():
    return app.send_static_file('index.html')

@app.route('/api/extract', methods=['POST'])
def start_extraction():
    data = request.json or {}
    
    urls_input = data.get("urls", [])
    search_query = data.get("search", "").strip()
    mode = data.get("mode", "hybrid")
    api_key = data.get("api_key", "").strip() or os.getenv("YOUTUBE_API_KEY", "")
    max_results = int(data.get("max_results", 10))
    
    # Validation
    if not urls_input and not search_query:
        return jsonify({"error": "Either 'urls' or 'search' must be provided."}), 400
        
    # Standardize urls
    urls = []
    if isinstance(urls_input, str):
        urls = [u.strip() for u in urls_input.split(",") if u.strip()]
    elif isinstance(urls_input, list):
        urls = [str(u).strip() for u in urls_input if str(u).strip()]
        
    job_id = str(uuid.uuid4())
    job = ExtractionJob(job_id, urls, search_query, mode, api_key, max_results)
    
    with jobs_lock:
        jobs[job_id] = job
        
    # Start thread
    thread = threading.Thread(target=job.run)
    thread.daemon = True
    thread.start()
    
    return jsonify({
        "job_id": job_id,
        "status": "queued",
        "message": "Extraction job started."
    })

@app.route('/api/status/<job_id>', methods=['GET'])
def get_job_status(job_id):
    with jobs_lock:
        job = jobs.get(job_id)
        
    if not job:
        return jsonify({"error": "Job not found."}), 404
        
    return jsonify({
        "job_id": job.job_id,
        "status": job.status,
        "progress": job.progress,
        "error_message": job.error_message,
        "results": [r.to_dict() for r in job.results]
    })

@app.route('/api/download_media/start', methods=['POST'])
def start_media_download_job():
    data = request.json or {}
    video_id = data.get("video_id", "").strip()
    media_type = data.get("media_type", "mp4").strip().lower()
    quality = data.get("quality", "best").strip().lower()
    url = data.get("url", "").strip()
    
    if not video_id or media_type not in ["mp4", "mp3"]:
        return jsonify({"error": "Invalid request parameters."}), 400
        
    job_id = str(uuid.uuid4())
    
    if not url:
        url = f"https://www.youtube.com/watch?v={video_id}"

    # Check if cached file exists
    cached_file = None
    cached_ext = None
    suffix = f"_audio_{quality}" if media_type == 'mp3' else f"_video_{quality}"
    
    for file in os.listdir(DOWNLOADS_DIR):
        if file.startswith(f"{video_id}{suffix}.") and not file.endswith(('.part', '.ytdl', '.temp')):
            cached_file = os.path.join(DOWNLOADS_DIR, file)
            cached_ext = file.split('.')[-1]
            break
            
    if cached_file:
        try:
            with yt_dlp.YoutubeDL({'quiet': True, 'nocheckcertificate': True}) as ydl:
                info = ydl.extract_info(url, download=False)
                video_title = info.get('title', video_id)
        except Exception:
            video_title = video_id
            
        safe_title = clean_filename(video_title)
        quality_label = "Best" if quality == "best" else (quality.upper() if media_type == "mp4" else f"{quality}")
        download_filename = f"{safe_title} ({quality_label}).{cached_ext}"
        
        with download_jobs_lock:
            download_jobs[job_id] = {
                "status": "completed",
                "progress": "100%",
                "message": "Loaded from cache.",
                "file_path": cached_file,
                "download_name": download_filename,
                "cancelled": False
            }
        return jsonify({"download_job_id": job_id, "cached": True})
        
    # Start thread
    with download_jobs_lock:
        download_jobs[job_id] = {
            "status": "queued",
            "progress": "0%",
            "message": "Queueing download...",
            "file_path": None,
            "download_name": None,
            "cancelled": False,
            "speed": "",
            "eta": "",
            "size": ""
        }
        
    thread = threading.Thread(target=run_media_download_job, args=(job_id, video_id, media_type, quality, url))
    thread.daemon = True
    thread.start()
    
    return jsonify({"download_job_id": job_id, "cached": False})

@app.route('/api/download_media/status/<job_id>', methods=['GET'])
def get_media_download_status(job_id):
    with download_jobs_lock:
        job = download_jobs.get(job_id)
        
    if not job:
        return jsonify({"error": "Download job not found."}), 404
        
    return jsonify({
        "job_id": job_id,
        "status": job["status"],
        "progress": job["progress"],
        "message": job["message"],
        "speed": job.get("speed", ""),
        "eta": job.get("eta", ""),
        "size": job.get("size", "")
    })

@app.route('/api/ffmpeg/check', methods=['GET'])
def check_ffmpeg():
    ffmpeg_path = shutil.which('ffmpeg')
    installed = ffmpeg_path is not None
    return jsonify({
        "installed": installed,
        "path": ffmpeg_path
    })

@app.route('/api/download_media/cancel/<job_id>', methods=['POST'])
def cancel_media_download_job(job_id):
    with download_jobs_lock:
        job = download_jobs.get(job_id)
        if not job:
            return jsonify({"error": "Download job not found."}), 404
            
        if job["status"] in ["queued", "downloading", "merging"]:
            job["cancelled"] = True
            job["status"] = "cancelled"
            job["message"] = "Cancelled by user."
            return jsonify({"message": "Download job cancelled successfully."})
        else:
            return jsonify({"error": "Job is not in a cancellable state."}), 400

@app.route('/api/download_media/file/<job_id>', methods=['GET'])
def download_media_file(job_id):
    with download_jobs_lock:
        job = download_jobs.get(job_id)
        
    if not job or job["status"] != "completed":
        return jsonify({"error": "Job not found or file not ready."}), 404
        
    file_path = job["file_path"]
    download_name = job["download_name"]
    
    if not file_path or not os.path.exists(file_path):
        return jsonify({"error": "Media file does not exist on disk."}), 404
        
    return send_file(
        file_path,
        as_attachment=True,
        download_name=download_name
    )

if __name__ == '__main__':
    port = int(os.getenv("PORT", 5001))
    print(f"Starting YouTube Extractor server on port {port}...")
    app.run(host='0.0.0.0', port=port, debug=True)
