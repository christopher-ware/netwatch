"""Data models for NetWatch."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, List, Any
from enum import Enum
import uuid
import json


class DeviceType(Enum):
    UNKNOWN = "unknown"
    ROUTER = "router"
    SWITCH = "switch"
    HOST = "host"
    SERVER = "server"
    PRINTER = "printer"
    IOT = "iot"
    PHONE = "phone"
    CAMERA = "camera"
    NAS = "nas"
    ACCESS_POINT = "access_point"


class DeviceStatus(Enum):
    UNKNOWN = "unknown"
    UP = "up"
    DOWN = "down"
    DEGRADED = "degraded"


class LinkType(Enum):
    UNKNOWN = "unknown"
    ETHERNET = "ethernet"
    WIFI = "wifi"
    VIRTUAL = "virtual"


@dataclass
class Device:
    """Represents a network device."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    ip_address: Optional[str] = None
    mac_address: Optional[str] = None
    hostname: Optional[str] = None
    vendor: Optional[str] = None
    device_type: DeviceType = DeviceType.UNKNOWN
    status: DeviceStatus = DeviceStatus.UNKNOWN
    os_fingerprint: Optional[str] = None
    open_ports: List[int] = field(default_factory=list)
    services: Dict[int, str] = field(default_factory=dict)
    first_seen: datetime = field(default_factory=datetime.now)
    last_seen: datetime = field(default_factory=datetime.now)
    x_position: float = 0.0
    y_position: float = 0.0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'ip_address': self.ip_address,
            'mac_address': self.mac_address,
            'hostname': self.hostname,
            'vendor': self.vendor,
            'device_type': self.device_type.value,
            'status': self.status.value,
            'os_fingerprint': self.os_fingerprint,
            'open_ports': self.open_ports,
            'services': self.services,
            'first_seen': self.first_seen.isoformat(),
            'last_seen': self.last_seen.isoformat(),
            'x_position': self.x_position,
            'y_position': self.y_position
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Device':
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            ip_address=data.get('ip_address'),
            mac_address=data.get('mac_address'),
            hostname=data.get('hostname'),
            vendor=data.get('vendor'),
            device_type=DeviceType(data.get('device_type', 'unknown')),
            status=DeviceStatus(data.get('status', 'unknown')),
            os_fingerprint=data.get('os_fingerprint'),
            open_ports=data.get('open_ports', []),
            services=data.get('services', {}),
            first_seen=datetime.fromisoformat(data['first_seen']) if 'first_seen' in data else datetime.now(),
            last_seen=datetime.fromisoformat(data['last_seen']) if 'last_seen' in data else datetime.now(),
            x_position=data.get('x_position', 0.0),
            y_position=data.get('y_position', 0.0)
        )


@dataclass
class DeviceMetadata:
    """User-defined metadata for a device."""
    device_id: str
    name: Optional[str] = None
    location: Optional[str] = None
    owner: Optional[str] = None
    notes: Optional[str] = None
    tags: List[str] = field(default_factory=list)
    custom_fields: Dict[str, Any] = field(default_factory=dict)
    icon: Optional[str] = None
    color: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'device_id': self.device_id,
            'name': self.name,
            'location': self.location,
            'owner': self.owner,
            'notes': self.notes,
            'tags': self.tags,
            'custom_fields': self.custom_fields,
            'icon': self.icon,
            'color': self.color
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'DeviceMetadata':
        return cls(
            device_id=data['device_id'],
            name=data.get('name'),
            location=data.get('location'),
            owner=data.get('owner'),
            notes=data.get('notes'),
            tags=data.get('tags', []),
            custom_fields=data.get('custom_fields', {}),
            icon=data.get('icon'),
            color=data.get('color')
        )


@dataclass
class Link:
    """Represents a connection between two devices."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    source_id: str = ""
    target_id: str = ""
    link_type: LinkType = LinkType.UNKNOWN
    bandwidth: Optional[int] = None  # in Mbps
    latency: Optional[float] = None  # in ms
    packet_loss: Optional[float] = None  # percentage
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'source_id': self.source_id,
            'target_id': self.target_id,
            'link_type': self.link_type.value,
            'bandwidth': self.bandwidth,
            'latency': self.latency,
            'packet_loss': self.packet_loss
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Link':
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            source_id=data['source_id'],
            target_id=data['target_id'],
            link_type=LinkType(data.get('link_type', 'unknown')),
            bandwidth=data.get('bandwidth'),
            latency=data.get('latency'),
            packet_loss=data.get('packet_loss')
        )


@dataclass
class Network:
    """Represents a network/subnet."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    cidr: str = ""
    name: Optional[str] = None
    gateway: Optional[str] = None
    dns_servers: List[str] = field(default_factory=list)
    vlan_id: Optional[int] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'cidr': self.cidr,
            'name': self.name,
            'gateway': self.gateway,
            'dns_servers': self.dns_servers,
            'vlan_id': self.vlan_id
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'Network':
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            cidr=data['cidr'],
            name=data.get('name'),
            gateway=data.get('gateway'),
            dns_servers=data.get('dns_servers', []),
            vlan_id=data.get('vlan_id')
        )


@dataclass
class AutomationTask:
    """Represents an automation task associated with a device or event."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    name: str = ""
    description: Optional[str] = None
    device_id: Optional[str] = None  # None means global task
    trigger_type: str = "manual"  # manual, schedule, event
    trigger_config: Dict[str, Any] = field(default_factory=dict)
    script_type: str = "shell"  # shell, python
    script_content: str = ""
    enabled: bool = True
    last_run: Optional[datetime] = None
    last_result: Optional[str] = None
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'name': self.name,
            'description': self.description,
            'device_id': self.device_id,
            'trigger_type': self.trigger_type,
            'trigger_config': self.trigger_config,
            'script_type': self.script_type,
            'script_content': self.script_content,
            'enabled': self.enabled,
            'last_run': self.last_run.isoformat() if self.last_run else None,
            'last_result': self.last_result
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'AutomationTask':
        return cls(
            id=data.get('id', str(uuid.uuid4())),
            name=data['name'],
            description=data.get('description'),
            device_id=data.get('device_id'),
            trigger_type=data.get('trigger_type', 'manual'),
            trigger_config=data.get('trigger_config', {}),
            script_type=data.get('script_type', 'shell'),
            script_content=data.get('script_content', ''),
            enabled=data.get('enabled', True),
            last_run=datetime.fromisoformat(data['last_run']) if data.get('last_run') else None,
            last_result=data.get('last_result')
        )


@dataclass
class TrafficStats:
    """Traffic statistics for a device."""
    device_id: str
    timestamp: datetime = field(default_factory=datetime.now)
    bytes_sent: int = 0
    bytes_received: int = 0
    packets_sent: int = 0
    packets_received: int = 0
    connections: int = 0
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'device_id': self.device_id,
            'timestamp': self.timestamp.isoformat(),
            'bytes_sent': self.bytes_sent,
            'bytes_received': self.bytes_received,
            'packets_sent': self.packets_sent,
            'packets_received': self.packets_received,
            'connections': self.connections
        }


@dataclass
class Alert:
    """Represents a monitoring alert."""
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    device_id: Optional[str] = None
    severity: str = "info"  # info, warning, error, critical
    message: str = ""
    timestamp: datetime = field(default_factory=datetime.now)
    acknowledged: bool = False
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            'id': self.id,
            'device_id': self.device_id,
            'severity': self.severity,
            'message': self.message,
            'timestamp': self.timestamp.isoformat(),
            'acknowledged': self.acknowledged
        }
