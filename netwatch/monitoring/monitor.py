"""Device monitoring functionality."""
import asyncio
import re
import time
from datetime import datetime
from typing import List, Dict, Optional, Callable, Any
import logging

from ..core.models import Device, DeviceStatus, Alert
from ..core.database import Database

logger = logging.getLogger(__name__)


class DeviceMonitor:
    """Monitor device status and health."""
    
    def __init__(self, db: Database, config=None):
        self.db = db
        self.config = config
        self.ping_timeout = config.ping_timeout if config else 1.0
        self.ping_count = config.ping_count if config else 3
        self.alert_threshold_latency = config.alert_threshold_latency if config else 100.0
        self.alert_threshold_packet_loss = config.alert_threshold_packet_loss if config else 5.0
        self._running = False
        self._callbacks: List[Callable] = []
        self._monitor_task: Optional[asyncio.Task] = None
    
    def add_callback(self, callback: Callable[[str, Dict], Any]):
        """Add a callback for status changes."""
        self._callbacks.append(callback)
    
    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)
    
    async def _notify_callbacks(self, event_type: str, data: Dict):
        """Notify all callbacks of an event."""
        for callback in self._callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(event_type, data)
                else:
                    callback(event_type, data)
            except Exception as e:
                logger.error(f"Callback error: {e}")
    
    async def ping_device(self, ip: str) -> Dict:
        """Ping a device and return statistics."""
        result = {
            'ip': ip,
            'status': DeviceStatus.UNKNOWN,
            'latency': None,
            'packet_loss': None,
            'timestamp': datetime.now()
        }
        
        try:
            proc = await asyncio.create_subprocess_exec(
                'ping', '-c', str(self.ping_count), '-W', str(int(self.ping_timeout)), ip,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await asyncio.wait_for(
                proc.communicate(),
                timeout=self.ping_timeout * self.ping_count + 2
            )
            output = stdout.decode()
            
            if proc.returncode == 0:
                result['status'] = DeviceStatus.UP
                
                # Parse latency
                latency_match = re.search(
                    r'rtt min/avg/max/mdev = [\d.]+/([\d.]+)/[\d.]+/[\d.]+ ms',
                    output
                )
                if latency_match:
                    result['latency'] = float(latency_match.group(1))
                
                # Parse packet loss
                loss_match = re.search(r'(\d+)% packet loss', output)
                if loss_match:
                    result['packet_loss'] = float(loss_match.group(1))
            else:
                result['status'] = DeviceStatus.DOWN
                result['packet_loss'] = 100.0
                
        except asyncio.TimeoutError:
            result['status'] = DeviceStatus.DOWN
            result['packet_loss'] = 100.0
        except Exception as e:
            logger.error(f"Ping error for {ip}: {e}")
            result['status'] = DeviceStatus.UNKNOWN
        
        return result
    
    async def check_port(self, ip: str, port: int, timeout: float = 2.0) -> bool:
        """Check if a port is open."""
        try:
            conn = asyncio.open_connection(ip, port)
            reader, writer = await asyncio.wait_for(conn, timeout=timeout)
            writer.close()
            await writer.wait_closed()
            return True
        except (asyncio.TimeoutError, ConnectionRefusedError, OSError):
            return False
    
    async def check_service(self, ip: str, port: int, expected_response: Optional[str] = None) -> Dict:
        """Check if a service is responding correctly."""
        result = {
            'ip': ip,
            'port': port,
            'status': 'unknown',
            'response_time': None,
            'response': None
        }
        
        start_time = time.time()
        try:
            conn = asyncio.open_connection(ip, port)
            reader, writer = await asyncio.wait_for(conn, timeout=5.0)
            
            # For HTTP services, send a request
            if port in [80, 8080, 443, 8443]:
                writer.write(b'HEAD / HTTP/1.0\r\nHost: ' + ip.encode() + b'\r\n\r\n')
                await writer.drain()
            
            try:
                data = await asyncio.wait_for(reader.read(1024), timeout=5.0)
                result['response'] = data.decode('utf-8', errors='ignore')[:200]
            except asyncio.TimeoutError:
                pass
            
            writer.close()
            await writer.wait_closed()
            
            result['response_time'] = (time.time() - start_time) * 1000  # ms
            result['status'] = 'up'
            
            if expected_response and result['response']:
                if expected_response not in result['response']:
                    result['status'] = 'degraded'
                    
        except (asyncio.TimeoutError, ConnectionRefusedError, OSError) as e:
            result['status'] = 'down'
            result['response_time'] = (time.time() - start_time) * 1000
        
        return result
    
    async def monitor_device(self, device_id: str) -> Dict:
        """Perform full monitoring check on a device."""
        device = self.db.get_device(device_id)
        if not device or not device.ip_address:
            return {'error': 'Device not found'}
        
        # Ping check
        ping_result = await self.ping_device(device.ip_address)
        
        # Update device status
        old_status = device.status
        device.status = ping_result['status']
        if ping_result['status'] == DeviceStatus.UP:
            device.last_seen = datetime.now()
        self.db.save_device(device)
        
        # Check for status change
        if old_status != device.status:
            await self._notify_callbacks('status_change', {
                'device_id': device_id,
                'old_status': old_status.value,
                'new_status': device.status.value,
                'ip': device.ip_address
            })
            
            # Create alert for status change
            if device.status == DeviceStatus.DOWN:
                alert = Alert(
                    device_id=device_id,
                    severity='error',
                    message=f"Device {device.ip_address} is DOWN"
                )
                self.db.save_alert(alert)
            elif old_status == DeviceStatus.DOWN and device.status == DeviceStatus.UP:
                alert = Alert(
                    device_id=device_id,
                    severity='info',
                    message=f"Device {device.ip_address} is back UP"
                )
                self.db.save_alert(alert)
        
        # Check latency threshold
        if ping_result['latency'] and ping_result['latency'] > self.alert_threshold_latency:
            alert = Alert(
                device_id=device_id,
                severity='warning',
                message=f"High latency to {device.ip_address}: {ping_result['latency']:.1f}ms"
            )
            self.db.save_alert(alert)
        
        # Check packet loss threshold
        if ping_result['packet_loss'] and 0 < ping_result['packet_loss'] < 100:
            if ping_result['packet_loss'] > self.alert_threshold_packet_loss:
                alert = Alert(
                    device_id=device_id,
                    severity='warning',
                    message=f"Packet loss to {device.ip_address}: {ping_result['packet_loss']:.1f}%"
                )
                self.db.save_alert(alert)
        
        # Service checks
        service_results = {}
        for port in device.open_ports[:5]:  # Limit to first 5 ports
            service_results[port] = await self.check_service(device.ip_address, port)
        
        return {
            'device_id': device_id,
            'ip': device.ip_address,
            'ping': ping_result,
            'services': service_results
        }
    
    async def monitor_all_devices(self) -> List[Dict]:
        """Monitor all devices."""
        devices = self.db.get_all_devices()
        results = []
        
        # Run monitoring in parallel batches
        batch_size = 10
        for i in range(0, len(devices), batch_size):
            batch = devices[i:i + batch_size]
            tasks = [self.monitor_device(d.id) for d in batch]
            batch_results = await asyncio.gather(*tasks)
            results.extend(batch_results)
        
        return results
    
    async def start_continuous_monitoring(self, interval: int = 60):
        """Start continuous monitoring loop."""
        self._running = True
        logger.info(f"Starting continuous monitoring with {interval}s interval")
        
        while self._running:
            try:
                await self.monitor_all_devices()
                await asyncio.sleep(interval)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Monitoring error: {e}")
                await asyncio.sleep(interval)
    
    def stop_monitoring(self):
        """Stop continuous monitoring."""
        self._running = False
        if self._monitor_task:
            self._monitor_task.cancel()
    
    def get_device_history(self, device_id: str, hours: int = 24) -> List[Dict]:
        """Get monitoring history for a device."""
        # This would typically query a time-series database
        # For now, return traffic stats as a proxy
        stats = self.db.get_traffic_stats(device_id, hours)
        return [s.to_dict() for s in stats]
    
    def get_alerts(self, limit: int = 100, unacknowledged_only: bool = False) -> List[Dict]:
        """Get recent alerts."""
        alerts = self.db.get_alerts(limit, unacknowledged_only)
        return [a.to_dict() for a in alerts]
    
    def acknowledge_alert(self, alert_id: str) -> bool:
        """Acknowledge an alert."""
        self.db.acknowledge_alert(alert_id)
        return True
    
    async def get_network_summary(self) -> Dict:
        """Get a summary of network health."""
        devices = self.db.get_all_devices()
        
        total = len(devices)
        up = sum(1 for d in devices if d.status == DeviceStatus.UP)
        down = sum(1 for d in devices if d.status == DeviceStatus.DOWN)
        unknown = total - up - down
        
        alerts = self.db.get_alerts(100, unacknowledged_only=True)
        critical = sum(1 for a in alerts if a.severity == 'critical')
        errors = sum(1 for a in alerts if a.severity == 'error')
        warnings = sum(1 for a in alerts if a.severity == 'warning')
        
        return {
            'devices': {
                'total': total,
                'up': up,
                'down': down,
                'unknown': unknown
            },
            'alerts': {
                'total': len(alerts),
                'critical': critical,
                'errors': errors,
                'warnings': warnings
            },
            'health_score': (up / total * 100) if total > 0 else 0
        }
