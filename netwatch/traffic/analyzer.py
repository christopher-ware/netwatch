"""Network traffic analysis for top talkers and bandwidth monitoring."""
import asyncio
import subprocess
import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from collections import defaultdict
import logging

from ..core.models import TrafficStats
from ..core.database import Database

logger = logging.getLogger(__name__)


class TrafficAnalyzer:
    """Analyze network traffic to identify top talkers and bandwidth usage."""
    
    def __init__(self, db: Database, config=None):
        self.db = db
        self.config = config
        self.sample_interval = config.traffic_sample_interval if config else 10
        self._running = False
        self._traffic_data: Dict[str, Dict] = defaultdict(lambda: {
            'bytes_sent': 0,
            'bytes_received': 0,
            'packets_sent': 0,
            'packets_received': 0,
            'connections': set()
        })
    
    def get_interface_stats(self) -> Dict[str, Dict]:
        """Get current interface statistics from /proc/net/dev."""
        stats = {}
        try:
            with open('/proc/net/dev', 'r') as f:
                lines = f.readlines()[2:]  # Skip header lines
                for line in lines:
                    parts = line.split()
                    if len(parts) >= 17:
                        iface = parts[0].rstrip(':')
                        stats[iface] = {
                            'rx_bytes': int(parts[1]),
                            'rx_packets': int(parts[2]),
                            'rx_errors': int(parts[3]),
                            'tx_bytes': int(parts[9]),
                            'tx_packets': int(parts[10]),
                            'tx_errors': int(parts[11])
                        }
        except Exception as e:
            logger.error(f"Error reading interface stats: {e}")
        return stats
    
    def get_connection_stats(self) -> List[Dict]:
        """Get current network connections from /proc/net/tcp and /proc/net/udp."""
        connections = []
        
        for proto, path in [('tcp', '/proc/net/tcp'), ('udp', '/proc/net/udp')]:
            try:
                with open(path, 'r') as f:
                    lines = f.readlines()[1:]  # Skip header
                    for line in lines:
                        parts = line.split()
                        if len(parts) >= 10:
                            local = self._parse_addr(parts[1])
                            remote = self._parse_addr(parts[2])
                            state = int(parts[3], 16) if proto == 'tcp' else 0
                            
                            connections.append({
                                'protocol': proto,
                                'local_ip': local[0],
                                'local_port': local[1],
                                'remote_ip': remote[0],
                                'remote_port': remote[1],
                                'state': self._tcp_state(state) if proto == 'tcp' else 'stateless'
                            })
            except Exception as e:
                logger.debug(f"Error reading {path}: {e}")
        
        return connections
    
    def _parse_addr(self, addr_str: str) -> Tuple[str, int]:
        """Parse address string from /proc/net/tcp format."""
        ip_hex, port_hex = addr_str.split(':')
        # Convert hex IP (little-endian) to dotted decimal
        ip_int = int(ip_hex, 16)
        ip = '.'.join([
            str((ip_int >> 0) & 0xFF),
            str((ip_int >> 8) & 0xFF),
            str((ip_int >> 16) & 0xFF),
            str((ip_int >> 24) & 0xFF)
        ])
        port = int(port_hex, 16)
        return ip, port
    
    def _tcp_state(self, state: int) -> str:
        """Convert TCP state number to string."""
        states = {
            1: 'ESTABLISHED',
            2: 'SYN_SENT',
            3: 'SYN_RECV',
            4: 'FIN_WAIT1',
            5: 'FIN_WAIT2',
            6: 'TIME_WAIT',
            7: 'CLOSE',
            8: 'CLOSE_WAIT',
            9: 'LAST_ACK',
            10: 'LISTEN',
            11: 'CLOSING'
        }
        return states.get(state, 'UNKNOWN')
    
    async def get_top_talkers(self, limit: int = 10) -> List[Dict]:
        """Get top talkers by bandwidth usage."""
        # Use ss or netstat to get connection info with bytes
        top_talkers = []
        
        try:
            # Try using ss command
            proc = await asyncio.create_subprocess_exec(
                'ss', '-tunap',
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await proc.communicate()
            
            ip_stats = defaultdict(lambda: {'connections': 0, 'ports': set()})
            
            for line in stdout.decode().split('\n')[1:]:
                parts = line.split()
                if len(parts) >= 5:
                    # Parse local and remote addresses
                    local = parts[4] if len(parts) > 4 else ''
                    remote = parts[5] if len(parts) > 5 else ''
                    
                    # Extract IPs
                    for addr in [local, remote]:
                        if ':' in addr:
                            ip = addr.rsplit(':', 1)[0]
                            port = addr.rsplit(':', 1)[1] if ':' in addr else '0'
                            if ip and not ip.startswith('127.') and ip != '*' and ip != '0.0.0.0':
                                ip_stats[ip]['connections'] += 1
                                try:
                                    ip_stats[ip]['ports'].add(int(port))
                                except ValueError:
                                    pass
            
            # Sort by connection count
            sorted_ips = sorted(ip_stats.items(), key=lambda x: x[1]['connections'], reverse=True)
            
            for ip, stats in sorted_ips[:limit]:
                top_talkers.append({
                    'ip': ip,
                    'connections': stats['connections'],
                    'ports': list(stats['ports'])[:10]
                })
                
        except Exception as e:
            logger.error(f"Error getting top talkers: {e}")
        
        return top_talkers
    
    async def get_bandwidth_by_ip(self) -> Dict[str, Dict]:
        """Get bandwidth usage per IP using iptables or nftables."""
        bandwidth = {}
        
        # This requires iptables rules to be set up for accounting
        # For now, return connection-based estimates
        connections = self.get_connection_stats()
        
        ip_connections = defaultdict(int)
        for conn in connections:
            if conn['remote_ip'] != '0.0.0.0':
                ip_connections[conn['remote_ip']] += 1
        
        for ip, count in ip_connections.items():
            bandwidth[ip] = {
                'connections': count,
                'estimated_bandwidth': count * 1000  # Rough estimate
            }
        
        return bandwidth
    
    async def capture_traffic_sample(self, interface: str = None, duration: int = 5) -> Dict:
        """Capture a traffic sample using tcpdump."""
        sample = {
            'timestamp': datetime.now().isoformat(),
            'duration': duration,
            'packets': 0,
            'bytes': 0,
            'protocols': defaultdict(int),
            'top_ips': defaultdict(int)
        }
        
        try:
            cmd = ['tcpdump', '-c', '1000', '-nn', '-q']
            if interface:
                cmd.extend(['-i', interface])
            
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=duration + 2)
            except asyncio.TimeoutError:
                proc.kill()
                stdout, stderr = await proc.communicate()
            
            # Parse tcpdump output
            for line in stdout.decode().split('\n'):
                if line.strip():
                    sample['packets'] += 1
                    
                    # Extract IPs
                    ip_match = re.findall(r'(\d+\.\d+\.\d+\.\d+)', line)
                    for ip in ip_match:
                        if not ip.startswith('127.'):
                            sample['top_ips'][ip] += 1
                    
                    # Identify protocol
                    if 'TCP' in line or 'tcp' in line:
                        sample['protocols']['TCP'] += 1
                    elif 'UDP' in line or 'udp' in line:
                        sample['protocols']['UDP'] += 1
                    elif 'ICMP' in line or 'icmp' in line:
                        sample['protocols']['ICMP'] += 1
                    elif 'ARP' in line or 'arp' in line:
                        sample['protocols']['ARP'] += 1
                    else:
                        sample['protocols']['Other'] += 1
            
            # Convert defaultdicts to regular dicts
            sample['protocols'] = dict(sample['protocols'])
            sample['top_ips'] = dict(sorted(
                sample['top_ips'].items(),
                key=lambda x: x[1],
                reverse=True
            )[:20])
            
        except FileNotFoundError:
            logger.warning("tcpdump not available")
        except Exception as e:
            logger.error(f"Error capturing traffic: {e}")
        
        return sample
    
    def record_traffic_stats(self, device_id: str, stats: Dict):
        """Record traffic statistics for a device."""
        traffic_stats = TrafficStats(
            device_id=device_id,
            bytes_sent=stats.get('bytes_sent', 0),
            bytes_received=stats.get('bytes_received', 0),
            packets_sent=stats.get('packets_sent', 0),
            packets_received=stats.get('packets_received', 0),
            connections=stats.get('connections', 0)
        )
        self.db.save_traffic_stats(traffic_stats)
    
    def get_traffic_history(self, device_id: str, hours: int = 24) -> List[Dict]:
        """Get traffic history for a device."""
        stats = self.db.get_traffic_stats(device_id, hours)
        return [s.to_dict() for s in stats]
    
    async def get_protocol_distribution(self) -> Dict[str, int]:
        """Get distribution of protocols in current connections."""
        connections = self.get_connection_stats()
        
        distribution = defaultdict(int)
        for conn in connections:
            distribution[conn['protocol'].upper()] += 1
        
        return dict(distribution)
    
    async def get_port_usage(self) -> Dict[int, int]:
        """Get usage statistics by port."""
        connections = self.get_connection_stats()
        
        port_usage = defaultdict(int)
        for conn in connections:
            port_usage[conn['local_port']] += 1
            if conn['remote_port'] != 0:
                port_usage[conn['remote_port']] += 1
        
        # Sort by usage and return top ports
        sorted_ports = sorted(port_usage.items(), key=lambda x: x[1], reverse=True)
        return dict(sorted_ports[:50])
    
    async def start_continuous_analysis(self, interval: int = None):
        """Start continuous traffic analysis."""
        if interval is None:
            interval = self.sample_interval
        
        self._running = True
        logger.info(f"Starting traffic analysis with {interval}s interval")
        
        prev_stats = self.get_interface_stats()
        
        while self._running:
            try:
                await asyncio.sleep(interval)
                
                # Get current stats
                curr_stats = self.get_interface_stats()
                
                # Calculate deltas
                for iface, stats in curr_stats.items():
                    if iface in prev_stats:
                        delta = {
                            'rx_bytes': stats['rx_bytes'] - prev_stats[iface]['rx_bytes'],
                            'tx_bytes': stats['tx_bytes'] - prev_stats[iface]['tx_bytes'],
                            'rx_packets': stats['rx_packets'] - prev_stats[iface]['rx_packets'],
                            'tx_packets': stats['tx_packets'] - prev_stats[iface]['tx_packets']
                        }
                        
                        # Calculate rates
                        delta['rx_rate'] = delta['rx_bytes'] / interval  # bytes/sec
                        delta['tx_rate'] = delta['tx_bytes'] / interval
                        
                        logger.debug(f"{iface}: RX {delta['rx_rate']:.0f} B/s, TX {delta['tx_rate']:.0f} B/s")
                
                prev_stats = curr_stats
                
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Traffic analysis error: {e}")
    
    def stop_analysis(self):
        """Stop continuous traffic analysis."""
        self._running = False
    
    async def get_traffic_summary(self) -> Dict:
        """Get a summary of current traffic."""
        interface_stats = self.get_interface_stats()
        connections = self.get_connection_stats()
        top_talkers = await self.get_top_talkers(5)
        protocol_dist = await self.get_protocol_distribution()
        
        # Calculate totals
        total_rx = sum(s['rx_bytes'] for s in interface_stats.values())
        total_tx = sum(s['tx_bytes'] for s in interface_stats.values())
        
        return {
            'interfaces': interface_stats,
            'total_rx_bytes': total_rx,
            'total_tx_bytes': total_tx,
            'active_connections': len([c for c in connections if c.get('state') == 'ESTABLISHED']),
            'total_connections': len(connections),
            'top_talkers': top_talkers,
            'protocol_distribution': protocol_dist
        }
