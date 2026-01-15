"""
NetWatch - Network Monitoring and Topology Mapping Package

A comprehensive network monitoring solution for home use that provides:
- Auto-discovery of network topology
- Interactive graphical network map
- Device metadata and automation association
- System status monitoring
- Top talkers and traffic analysis
- Packet sniffing and capture
- Automation framework for housekeeping scripts

Similar to tkined but with a modern web-based interface.
"""

__version__ = "1.0.0"
__author__ = "NetWatch"

from .core.config import Config
from .core.database import Database
from .core.models import Device, Network, Link, DeviceMetadata, AutomationTask
from .topology.mapper import TopologyMapper
from .monitoring.monitor import DeviceMonitor
from .traffic.analyzer import TrafficAnalyzer
from .sniffer.capture import PacketCapture
from .automation.executor import AutomationExecutor
from .api.server import create_app, NetWatchAPI

__all__ = [
    'Config',
    'Database',
    'Device',
    'Network',
    'Link',
    'DeviceMetadata',
    'AutomationTask',
    'TopologyMapper',
    'DeviceMonitor',
    'TrafficAnalyzer',
    'PacketCapture',
    'AutomationExecutor',
    'create_app',
    'NetWatchAPI'
]
