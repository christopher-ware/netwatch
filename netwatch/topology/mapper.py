"""Network topology mapping and discovery."""
import asyncio
import math
from datetime import datetime
from typing import List, Dict, Optional, Set, Tuple
import logging

from ..core.models import Device, Link, Network, DeviceType, DeviceStatus, LinkType
from ..core.database import Database
from ..discovery.scanner import NetworkScanner
from ..discovery.fingerprint import DeviceFingerprinter
from ..discovery.vendor import VendorLookup

logger = logging.getLogger(__name__)


class TopologyMapper:
    """Maps network topology by discovering devices and their relationships."""
    
    def __init__(self, db: Database, config=None):
        self.db = db
        self.config = config
        self.scanner = NetworkScanner(config)
        self.fingerprinter = DeviceFingerprinter(config)
        self.vendor_lookup = VendorLookup()
        self._gateway_ip: Optional[str] = None
    
    async def discover_topology(self, networks: Optional[List[str]] = None) -> Dict:
        """Discover network topology."""
        if networks is None:
            # Auto-detect local networks
            local_networks = self.scanner.get_local_networks()
            networks = [n.cidr for n in local_networks]
            
            # Save networks to database
            for network in local_networks:
                self.db.save_network(network)
        
        all_devices = []
        
        for cidr in networks:
            logger.info(f"Scanning network: {cidr}")
            devices = await self.scanner.scan_network(cidr)
            all_devices.extend(devices)
        
        # Resolve hostnames
        all_devices = await self.scanner.resolve_hostnames(all_devices)
        
        # Fingerprint devices
        for device in all_devices:
            # Lookup vendor
            if device.mac_address:
                device.vendor = self.vendor_lookup.lookup(device.mac_address)
            
            # Fingerprint for OS and device type
            device = await self.fingerprinter.fingerprint_device(device)
            
            # If still unknown type, try vendor-based detection
            if device.device_type == DeviceType.UNKNOWN and device.vendor:
                device.device_type = self.fingerprinter.identify_device_type_from_mac(
                    device.mac_address, device.vendor
                )
        
        # Identify gateway
        gateway_ip = self.scanner._get_default_gateway()
        self._gateway_ip = gateway_ip
        
        # Mark gateway device
        for device in all_devices:
            if device.ip_address == gateway_ip:
                device.device_type = DeviceType.ROUTER
        
        # Merge with existing devices
        existing_devices = {d.ip_address: d for d in self.db.get_all_devices()}
        
        for device in all_devices:
            if device.ip_address in existing_devices:
                # Update existing device
                existing = existing_devices[device.ip_address]
                device.id = existing.id
                device.first_seen = existing.first_seen
                device.x_position = existing.x_position
                device.y_position = existing.y_position
            
            self.db.save_device(device)
        
        # Infer links
        links = self._infer_links(all_devices)
        for link in links:
            self.db.save_link(link)
        
        return {
            'devices': len(all_devices),
            'networks': len(networks),
            'links': len(links)
        }
    
    def _infer_links(self, devices: List[Device]) -> List[Link]:
        """Infer network links between devices."""
        links = []
        
        # Find gateway device
        gateway_device = None
        for device in devices:
            if device.ip_address == self._gateway_ip:
                gateway_device = device
                break
        
        if not gateway_device:
            # Create a virtual gateway if not found
            gateway_device = Device(
                ip_address=self._gateway_ip,
                device_type=DeviceType.ROUTER,
                status=DeviceStatus.UP
            )
            devices.append(gateway_device)
            self.db.save_device(gateway_device)
        
        # Connect all devices to gateway (simple star topology)
        # In a real implementation, we'd use traceroute, SNMP, etc.
        for device in devices:
            if device.id != gateway_device.id:
                link = Link(
                    source_id=gateway_device.id,
                    target_id=device.id,
                    link_type=LinkType.ETHERNET
                )
                links.append(link)
        
        return links
    
    def get_topology_graph(self) -> Dict:
        """Get the current topology as a graph structure for visualization."""
        devices = self.db.get_all_devices()
        links = self.db.get_all_links()
        
        # Calculate positions if not set
        devices = self._calculate_positions(devices, links)
        
        # Build graph data
        nodes = []
        for device in devices:
            metadata = self.db.get_metadata(device.id)
            node = {
                'id': device.id,
                'ip': device.ip_address,
                'mac': device.mac_address,
                'hostname': device.hostname,
                'vendor': device.vendor,
                'type': device.device_type.value,
                'status': device.status.value,
                'os': device.os_fingerprint,
                'ports': device.open_ports,
                'services': device.services,
                'x': device.x_position,
                'y': device.y_position,
                'name': metadata.name if metadata else device.hostname or device.ip_address,
                'color': metadata.color if metadata else None,
                'icon': metadata.icon if metadata else None,
                'tags': metadata.tags if metadata else []
            }
            nodes.append(node)
        
        edges = []
        for link in links:
            edge = {
                'id': link.id,
                'source': link.source_id,
                'target': link.target_id,
                'type': link.link_type.value,
                'bandwidth': link.bandwidth,
                'latency': link.latency
            }
            edges.append(edge)
        
        return {
            'nodes': nodes,
            'edges': edges
        }
    
    def _calculate_positions(self, devices: List[Device], links: List[Link]) -> List[Device]:
        """Calculate node positions using a simple force-directed layout."""
        # Check if positions are already set
        has_positions = any(d.x_position != 0 or d.y_position != 0 for d in devices)
        if has_positions:
            return devices
        
        if not devices:
            return devices
        
        # Find gateway (center node)
        gateway_idx = 0
        for i, device in enumerate(devices):
            if device.device_type == DeviceType.ROUTER:
                gateway_idx = i
                break
        
        # Place gateway at center
        center_x, center_y = 400, 300
        devices[gateway_idx].x_position = center_x
        devices[gateway_idx].y_position = center_y
        
        # Place other devices in a circle around gateway
        other_devices = [d for i, d in enumerate(devices) if i != gateway_idx]
        n = len(other_devices)
        
        if n > 0:
            radius = min(200, 50 * math.sqrt(n))
            for i, device in enumerate(other_devices):
                angle = (2 * math.pi * i) / n
                device.x_position = center_x + radius * math.cos(angle)
                device.y_position = center_y + radius * math.sin(angle)
        
        # Save positions
        for device in devices:
            self.db.save_device(device)
        
        return devices
    
    def update_device_position(self, device_id: str, x: float, y: float) -> bool:
        """Update a device's position on the map."""
        device = self.db.get_device(device_id)
        if device:
            device.x_position = x
            device.y_position = y
            self.db.save_device(device)
            return True
        return False
    
    async def refresh_device(self, device_id: str) -> Optional[Device]:
        """Refresh information for a single device."""
        device = self.db.get_device(device_id)
        if not device or not device.ip_address:
            return None
        
        # Quick scan
        updated = await self.scanner.quick_scan(device.ip_address)
        
        # Preserve existing data
        updated.id = device.id
        updated.first_seen = device.first_seen
        updated.x_position = device.x_position
        updated.y_position = device.y_position
        
        # Update vendor and fingerprint
        if updated.mac_address:
            updated.vendor = self.vendor_lookup.lookup(updated.mac_address)
        updated = await self.fingerprinter.fingerprint_device(updated)
        
        self.db.save_device(updated)
        return updated
    
    async def check_device_status(self, device_id: str) -> DeviceStatus:
        """Check if a device is up or down."""
        device = self.db.get_device(device_id)
        if not device or not device.ip_address:
            return DeviceStatus.UNKNOWN
        
        try:
            proc = await asyncio.create_subprocess_exec(
                'ping', '-c', '1', '-W', '1', device.ip_address,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL
            )
            await asyncio.wait_for(proc.wait(), timeout=2)
            status = DeviceStatus.UP if proc.returncode == 0 else DeviceStatus.DOWN
        except Exception:
            status = DeviceStatus.UNKNOWN
        
        # Update device status
        device.status = status
        device.last_seen = datetime.now() if status == DeviceStatus.UP else device.last_seen
        self.db.save_device(device)
        
        return status
    
    def add_manual_device(self, ip_address: str, **kwargs) -> Device:
        """Manually add a device to the topology."""
        device = Device(
            ip_address=ip_address,
            hostname=kwargs.get('hostname'),
            mac_address=kwargs.get('mac_address'),
            device_type=DeviceType(kwargs.get('device_type', 'unknown')),
            x_position=kwargs.get('x', 0),
            y_position=kwargs.get('y', 0)
        )
        
        if device.mac_address:
            device.vendor = self.vendor_lookup.lookup(device.mac_address)
        
        self.db.save_device(device)
        return device
    
    def add_manual_link(self, source_id: str, target_id: str, **kwargs) -> Link:
        """Manually add a link between devices."""
        link = Link(
            source_id=source_id,
            target_id=target_id,
            link_type=LinkType(kwargs.get('link_type', 'unknown')),
            bandwidth=kwargs.get('bandwidth'),
            latency=kwargs.get('latency')
        )
        self.db.save_link(link)
        return link
    
    def remove_device(self, device_id: str) -> bool:
        """Remove a device from the topology."""
        device = self.db.get_device(device_id)
        if device:
            self.db.delete_device(device_id)
            return True
        return False
    
    def remove_link(self, link_id: str) -> bool:
        """Remove a link from the topology."""
        self.db.delete_link(link_id)
        return True
