import datetime
from dataclasses import dataclass, field, asdict
from typing import List, Optional

@dataclass
class YouTubeVideo:
    url: str
    video_id: str
    title: str
    channel_title: str
    channel_id: str
    published_at: str  # ISO string or YYYY-MM-DD
    duration: str  # ISO duration (e.g. PT1M30S) or formatted (e.g., 01:30)
    view_count: Optional[int] = None
    like_count: Optional[int] = None
    comment_count: Optional[int] = None
    description: str = ""
    tags: List[str] = field(default_factory=list)
    thumbnail_url: str = ""
    extracted_at: str = field(default_factory=lambda: datetime.datetime.utcnow().isoformat() + "Z")
    extraction_source: str = ""  # 'api' or 'lib'
    available_resolutions: List[str] = field(default_factory=list)

    def to_dict(self):
        d = asdict(self)
        # Convert list of tags to comma separated string for tabular export formats (CSV/Excel)
        d['tags_str'] = ", ".join(self.tags) if self.tags else ""
        return d
