# Copyright 2025 Timandes White
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Fnos - A Python client for fnOS WebSocket and OAuth HTTP APIs
"""

from .client import FnosClient
from .request_client import FnosRequestClient
from .oauth_adapter import (
    FNOS_OAUTH_CLIENT_ID,
    FNOS_OAUTH_SCOPES,
    FnosOAuthAdapter,
    FnosOAuthSession,
    FnosPendingAuthorization,
)
from .oauth_client import FnosOAuthClient
from .exceptions import HTTPSRequiredError, NotConnectedError
from .store import Store
from .resource_monitor import ResourceMonitor
from .sac import SAC
from .system_info import SystemInfo
from .user import User
from .network import Network
from .file import File
from .docker_manager import DockerManager
from .event_logger import EventLogger
from .share import Share
from .notify import Notify
from .iscsi_manager import IscsiManager
from .backup_manager import BackupManager
from .download_center import DownloadCenter
from .ip_blocker import IPBlocker
from .security import Security
from .license_manager import LicenseManager
from .system_restore import SystemRestore
from .live_update import LiveUpdate
from .mount_manager import MountManager
from .network_server import NetworkServer

__version__ = "0.13.0"

__all__ = [
    "FnosClient",
    "FnosRequestClient",
    "FnosOAuthAdapter",
    "FnosOAuthClient",
    "FnosOAuthSession",
    "FnosPendingAuthorization",
    "FNOS_OAUTH_CLIENT_ID",
    "FNOS_OAUTH_SCOPES",
    "HTTPSRequiredError",
    "Store",
    "ResourceMonitor",
    "SAC",
    "SystemInfo",
    "User",
    "Network",
    "File",
    "DockerManager",
    "EventLogger",
    "Share",
    "Notify",
    "IscsiManager",
    "BackupManager",
    "DownloadCenter",
    "IPBlocker",
    "Security",
    "LicenseManager",
    "SystemRestore",
    "LiveUpdate",
    "MountManager",
    "NetworkServer",
]
