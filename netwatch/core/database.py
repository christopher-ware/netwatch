"""Database management for NetWatch using SQLite."""
import sqlite3
import json
from datetime import datetime
from typing import List, Optional, Dict, Any
from pathlib import Path
from contextlib import contextmanager

from .models import Device, DeviceMetadata, Link, Network, AutomationTask, Alert, TrafficStats


class Database:
    """SQLite database manager for NetWatch."""
    
    def __init__(self, db_path: str = "netwatch.db"):
        self.db_path = db_path
        self._init_db()
    
    @contextmanager
    def _get_connection(self):
        """Get a database connection with context management."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()
    
    def _init_db(self):
        """Initialize database schema."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            
            # Devices table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS devices (
                    id TEXT PRIMARY KEY,
                    ip_address TEXT,
                    mac_address TEXT,
                    hostname TEXT,
                    vendor TEXT,
                    device_type TEXT DEFAULT 'unknown',
                    status TEXT DEFAULT 'unknown',
                    os_fingerprint TEXT,
                    open_ports TEXT DEFAULT '[]',
                    services TEXT DEFAULT '{}',
                    first_seen TEXT,
                    last_seen TEXT,
                    x_position REAL DEFAULT 0,
                    y_position REAL DEFAULT 0
                )
            ''')
            
            # Device metadata table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS device_metadata (
                    device_id TEXT PRIMARY KEY,
                    name TEXT,
                    location TEXT,
                    owner TEXT,
                    notes TEXT,
                    tags TEXT DEFAULT '[]',
                    custom_fields TEXT DEFAULT '{}',
                    icon TEXT,
                    color TEXT,
                    FOREIGN KEY (device_id) REFERENCES devices(id)
                )
            ''')
            
            # Links table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS links (
                    id TEXT PRIMARY KEY,
                    source_id TEXT,
                    target_id TEXT,
                    link_type TEXT DEFAULT 'unknown',
                    bandwidth INTEGER,
                    latency REAL,
                    packet_loss REAL,
                    FOREIGN KEY (source_id) REFERENCES devices(id),
                    FOREIGN KEY (target_id) REFERENCES devices(id)
                )
            ''')
            
            # Networks table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS networks (
                    id TEXT PRIMARY KEY,
                    cidr TEXT,
                    name TEXT,
                    gateway TEXT,
                    dns_servers TEXT DEFAULT '[]',
                    vlan_id INTEGER
                )
            ''')
            
            # Automation tasks table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS automation_tasks (
                    id TEXT PRIMARY KEY,
                    name TEXT,
                    description TEXT,
                    device_id TEXT,
                    trigger_type TEXT DEFAULT 'manual',
                    trigger_config TEXT DEFAULT '{}',
                    script_type TEXT DEFAULT 'shell',
                    script_content TEXT,
                    enabled INTEGER DEFAULT 1,
                    last_run TEXT,
                    last_result TEXT,
                    FOREIGN KEY (device_id) REFERENCES devices(id)
                )
            ''')
            
            # Alerts table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS alerts (
                    id TEXT PRIMARY KEY,
                    device_id TEXT,
                    severity TEXT DEFAULT 'info',
                    message TEXT,
                    timestamp TEXT,
                    acknowledged INTEGER DEFAULT 0,
                    FOREIGN KEY (device_id) REFERENCES devices(id)
                )
            ''')
            
            # Traffic stats table
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS traffic_stats (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT,
                    timestamp TEXT,
                    bytes_sent INTEGER DEFAULT 0,
                    bytes_received INTEGER DEFAULT 0,
                    packets_sent INTEGER DEFAULT 0,
                    packets_received INTEGER DEFAULT 0,
                    connections INTEGER DEFAULT 0,
                    FOREIGN KEY (device_id) REFERENCES devices(id)
                )
            ''')
            
            # Create indexes
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_devices_ip ON devices(ip_address)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_devices_mac ON devices(mac_address)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_traffic_device ON traffic_stats(device_id)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_traffic_time ON traffic_stats(timestamp)')
            cursor.execute('CREATE INDEX IF NOT EXISTS idx_alerts_device ON alerts(device_id)')
    
    # Device operations
    def save_device(self, device: Device) -> None:
        """Save or update a device."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO devices 
                (id, ip_address, mac_address, hostname, vendor, device_type, status,
                 os_fingerprint, open_ports, services, first_seen, last_seen, x_position, y_position)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                device.id, device.ip_address, device.mac_address, device.hostname,
                device.vendor, device.device_type.value, device.status.value,
                device.os_fingerprint, json.dumps(device.open_ports),
                json.dumps(device.services), device.first_seen.isoformat(),
                device.last_seen.isoformat(), device.x_position, device.y_position
            ))
    
    def get_device(self, device_id: str) -> Optional[Device]:
        """Get a device by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM devices WHERE id = ?', (device_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_device(row)
        return None
    
    def get_device_by_ip(self, ip_address: str) -> Optional[Device]:
        """Get a device by IP address."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM devices WHERE ip_address = ?', (ip_address,))
            row = cursor.fetchone()
            if row:
                return self._row_to_device(row)
        return None
    
    def get_device_by_mac(self, mac_address: str) -> Optional[Device]:
        """Get a device by MAC address."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM devices WHERE mac_address = ?', (mac_address.upper(),))
            row = cursor.fetchone()
            if row:
                return self._row_to_device(row)
        return None
    
    def get_all_devices(self) -> List[Device]:
        """Get all devices."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM devices')
            return [self._row_to_device(row) for row in cursor.fetchall()]
    
    def delete_device(self, device_id: str) -> None:
        """Delete a device and related data."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM device_metadata WHERE device_id = ?', (device_id,))
            cursor.execute('DELETE FROM links WHERE source_id = ? OR target_id = ?', (device_id, device_id))
            cursor.execute('DELETE FROM automation_tasks WHERE device_id = ?', (device_id,))
            cursor.execute('DELETE FROM alerts WHERE device_id = ?', (device_id,))
            cursor.execute('DELETE FROM traffic_stats WHERE device_id = ?', (device_id,))
            cursor.execute('DELETE FROM devices WHERE id = ?', (device_id,))
    
    def _row_to_device(self, row) -> Device:
        """Convert a database row to a Device object."""
        from .models import DeviceType, DeviceStatus
        return Device(
            id=row['id'],
            ip_address=row['ip_address'],
            mac_address=row['mac_address'],
            hostname=row['hostname'],
            vendor=row['vendor'],
            device_type=DeviceType(row['device_type']),
            status=DeviceStatus(row['status']),
            os_fingerprint=row['os_fingerprint'],
            open_ports=json.loads(row['open_ports']) if row['open_ports'] else [],
            services=json.loads(row['services']) if row['services'] else {},
            first_seen=datetime.fromisoformat(row['first_seen']) if row['first_seen'] else datetime.now(),
            last_seen=datetime.fromisoformat(row['last_seen']) if row['last_seen'] else datetime.now(),
            x_position=row['x_position'] or 0,
            y_position=row['y_position'] or 0
        )
    
    # Device metadata operations
    def save_metadata(self, metadata: DeviceMetadata) -> None:
        """Save or update device metadata."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO device_metadata
                (device_id, name, location, owner, notes, tags, custom_fields, icon, color)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                metadata.device_id, metadata.name, metadata.location, metadata.owner,
                metadata.notes, json.dumps(metadata.tags), json.dumps(metadata.custom_fields),
                metadata.icon, metadata.color
            ))
    
    def get_metadata(self, device_id: str) -> Optional[DeviceMetadata]:
        """Get metadata for a device."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM device_metadata WHERE device_id = ?', (device_id,))
            row = cursor.fetchone()
            if row:
                return DeviceMetadata(
                    device_id=row['device_id'],
                    name=row['name'],
                    location=row['location'],
                    owner=row['owner'],
                    notes=row['notes'],
                    tags=json.loads(row['tags']) if row['tags'] else [],
                    custom_fields=json.loads(row['custom_fields']) if row['custom_fields'] else {},
                    icon=row['icon'],
                    color=row['color']
                )
        return None
    
    # Link operations
    def save_link(self, link: Link) -> None:
        """Save or update a link."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO links
                (id, source_id, target_id, link_type, bandwidth, latency, packet_loss)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                link.id, link.source_id, link.target_id, link.link_type.value,
                link.bandwidth, link.latency, link.packet_loss
            ))
    
    def get_all_links(self) -> List[Link]:
        """Get all links."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM links')
            from .models import LinkType
            return [Link(
                id=row['id'],
                source_id=row['source_id'],
                target_id=row['target_id'],
                link_type=LinkType(row['link_type']),
                bandwidth=row['bandwidth'],
                latency=row['latency'],
                packet_loss=row['packet_loss']
            ) for row in cursor.fetchall()]
    
    def delete_link(self, link_id: str) -> None:
        """Delete a link."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM links WHERE id = ?', (link_id,))
    
    # Network operations
    def save_network(self, network: Network) -> None:
        """Save or update a network."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO networks
                (id, cidr, name, gateway, dns_servers, vlan_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                network.id, network.cidr, network.name, network.gateway,
                json.dumps(network.dns_servers), network.vlan_id
            ))
    
    def get_all_networks(self) -> List[Network]:
        """Get all networks."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM networks')
            return [Network(
                id=row['id'],
                cidr=row['cidr'],
                name=row['name'],
                gateway=row['gateway'],
                dns_servers=json.loads(row['dns_servers']) if row['dns_servers'] else [],
                vlan_id=row['vlan_id']
            ) for row in cursor.fetchall()]
    
    # Automation task operations
    def save_task(self, task: AutomationTask) -> None:
        """Save or update an automation task."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO automation_tasks
                (id, name, description, device_id, trigger_type, trigger_config,
                 script_type, script_content, enabled, last_run, last_result)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                task.id, task.name, task.description, task.device_id,
                task.trigger_type, json.dumps(task.trigger_config),
                task.script_type, task.script_content, 1 if task.enabled else 0,
                task.last_run.isoformat() if task.last_run else None, task.last_result
            ))
    
    def get_task(self, task_id: str) -> Optional[AutomationTask]:
        """Get a task by ID."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM automation_tasks WHERE id = ?', (task_id,))
            row = cursor.fetchone()
            if row:
                return self._row_to_task(row)
        return None
    
    def get_all_tasks(self) -> List[AutomationTask]:
        """Get all automation tasks."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM automation_tasks')
            return [self._row_to_task(row) for row in cursor.fetchall()]
    
    def get_device_tasks(self, device_id: str) -> List[AutomationTask]:
        """Get tasks for a specific device."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM automation_tasks WHERE device_id = ?', (device_id,))
            return [self._row_to_task(row) for row in cursor.fetchall()]
    
    def delete_task(self, task_id: str) -> None:
        """Delete a task."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('DELETE FROM automation_tasks WHERE id = ?', (task_id,))
    
    def _row_to_task(self, row) -> AutomationTask:
        """Convert a database row to an AutomationTask object."""
        return AutomationTask(
            id=row['id'],
            name=row['name'],
            description=row['description'],
            device_id=row['device_id'],
            trigger_type=row['trigger_type'],
            trigger_config=json.loads(row['trigger_config']) if row['trigger_config'] else {},
            script_type=row['script_type'],
            script_content=row['script_content'],
            enabled=bool(row['enabled']),
            last_run=datetime.fromisoformat(row['last_run']) if row['last_run'] else None,
            last_result=row['last_result']
        )
    
    # Alert operations
    def save_alert(self, alert: Alert) -> None:
        """Save an alert."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT OR REPLACE INTO alerts
                (id, device_id, severity, message, timestamp, acknowledged)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (
                alert.id, alert.device_id, alert.severity, alert.message,
                alert.timestamp.isoformat(), 1 if alert.acknowledged else 0
            ))
    
    def get_alerts(self, limit: int = 100, unacknowledged_only: bool = False) -> List[Alert]:
        """Get alerts."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            if unacknowledged_only:
                cursor.execute(
                    'SELECT * FROM alerts WHERE acknowledged = 0 ORDER BY timestamp DESC LIMIT ?',
                    (limit,)
                )
            else:
                cursor.execute(
                    'SELECT * FROM alerts ORDER BY timestamp DESC LIMIT ?',
                    (limit,)
                )
            return [Alert(
                id=row['id'],
                device_id=row['device_id'],
                severity=row['severity'],
                message=row['message'],
                timestamp=datetime.fromisoformat(row['timestamp']) if row['timestamp'] else datetime.now(),
                acknowledged=bool(row['acknowledged'])
            ) for row in cursor.fetchall()]
    
    def acknowledge_alert(self, alert_id: str) -> None:
        """Acknowledge an alert."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('UPDATE alerts SET acknowledged = 1 WHERE id = ?', (alert_id,))
    
    # Traffic stats operations
    def save_traffic_stats(self, stats: TrafficStats) -> None:
        """Save traffic statistics."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute('''
                INSERT INTO traffic_stats
                (device_id, timestamp, bytes_sent, bytes_received, packets_sent, packets_received, connections)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                stats.device_id, stats.timestamp.isoformat(),
                stats.bytes_sent, stats.bytes_received,
                stats.packets_sent, stats.packets_received, stats.connections
            ))
    
    def get_traffic_stats(self, device_id: str, hours: int = 24) -> List[TrafficStats]:
        """Get traffic stats for a device."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cutoff = datetime.now().timestamp() - (hours * 3600)
            cursor.execute('''
                SELECT * FROM traffic_stats 
                WHERE device_id = ? AND timestamp > ?
                ORDER BY timestamp DESC
            ''', (device_id, datetime.fromtimestamp(cutoff).isoformat()))
            return [TrafficStats(
                device_id=row['device_id'],
                timestamp=datetime.fromisoformat(row['timestamp']),
                bytes_sent=row['bytes_sent'],
                bytes_received=row['bytes_received'],
                packets_sent=row['packets_sent'],
                packets_received=row['packets_received'],
                connections=row['connections']
            ) for row in cursor.fetchall()]
    
    def cleanup_old_stats(self, hours: int = 24) -> None:
        """Remove traffic stats older than specified hours."""
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cutoff = datetime.now().timestamp() - (hours * 3600)
            cursor.execute(
                'DELETE FROM traffic_stats WHERE timestamp < ?',
                (datetime.fromtimestamp(cutoff).isoformat(),)
            )
