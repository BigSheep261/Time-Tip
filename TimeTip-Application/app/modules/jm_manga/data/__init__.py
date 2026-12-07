"""Local storage contract for JM漫画下载."""
from app.time_tip.data.database import StorageSchema

SCHEMA = StorageSchema(
    settings=('jm_image_suffix', 'jm_client_type', 'jm_client_domain', 'jm_retry_times', 'jm_proxy_url'),
    collections=('jm_favorites', 'jm_download_history'),
    assets=('jm_downloads',),
)
