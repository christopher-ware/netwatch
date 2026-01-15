"""Packet capture and analysis functionality."""
import asyncio
import subprocess
import os
import re
from datetime import datetime
from typing import List, Dict, Optional, Callable, Any
from collections import defaultdict
import logging
import json

logger = logging.getLogger(__name__)


class PacketCapture:
    """Capture and analyze network packets."""
    
    def __init__(self, config=None):
        self.config = config
        self.buffer_size = config.capture_buffer_size if config else 65536
        self.max_packets = config.max_capture_packets if config else 10000
        self._running = False
        self._capture_process: Optional[asyncio.subprocess.Process] = None
        self._packets: List[Dict] = []
        self._callbacks: List[Callable] = []
    
    def add_callback(self, callback: Callable[[Dict], Any]):
        """Add a callback for captured packets."""
        self._callbacks.append(callback)
    
    def remove_callback(self, callback: Callable):
        """Remove a callback."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)
    
    async def _notify_callbacks(self, packet: Dict):
        """Notify all callbacks of a captured packet."""
        for callback in self._callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    await callback(packet)
                else:
                    callback(packet)
            except Exception as e:
                logger.error(f"Callback error: {e}")
    
    async def start_capture(
        self,
        interface: str = None,
        filter_expr: str = None,
        max_packets: int = None,
        timeout: int = None
    ):
        """Start packet capture."""
        if self._running:
            logger.warning("Capture already running")
            return
        
        self._running = True
        self._packets = []
        
        cmd = ['tcpdump', '-nn', '-l', '-e']
        
        if interface:
            cmd.extend(['-i', interface])
        
        if max_packets:
            cmd.extend(['-c', str(max_packets)])
        elif self.max_packets:
            cmd.extend(['-c', str(self.max_packets)])
        
        if filter_expr:
            cmd.append(filter_expr)
        
        logger.info(f"Starting capture: {' '.join(cmd)}")
        
        try:
            self._capture_process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            async def read_output():
                while self._running and self._capture_process:
                    try:
                        line = await asyncio.wait_for(
                            self._capture_process.stdout.readline(),
                            timeout=1.0
                        )
                        if line:
                            packet = self._parse_tcpdump_line(line.decode())
                            if packet:
                                self._packets.append(packet)
                                await self._notify_callbacks(packet)
                        elif self._capture_process.returncode is not None:
                            break
                    except asyncio.TimeoutError:
                        continue
                    except Exception as e:
                        logger.error(f"Error reading capture: {e}")
                        break
            
            if timeout:
                try:
                    await asyncio.wait_for(read_output(), timeout=timeout)
                except asyncio.TimeoutError:
                    pass
            else:
                await read_output()
                
        except FileNotFoundError:
            logger.error("tcpdump not found")
        except Exception as e:
            logger.error(f"Capture error: {e}")
        finally:
            await self.stop_capture()
    
    async def stop_capture(self):
        """Stop packet capture."""
        self._running = False
        if self._capture_process:
            try:
                self._capture_process.terminate()
                await asyncio.wait_for(self._capture_process.wait(), timeout=2)
            except asyncio.TimeoutError:
                self._capture_process.kill()
            except Exception:
                pass
            self._capture_process = None
    
    def _parse_tcpdump_line(self, line: str) -> Optional[Dict]:
        """Parse a tcpdump output line into a packet dict."""
        if not line.strip():
            return None
        
        packet = {
            'timestamp': datetime.now().isoformat(),
            'raw': line.strip(),
            'src_mac': None,
            'dst_mac': None,
            'src_ip': None,
            'dst_ip': None,
            'src_port': None,
            'dst_port': None,
            'protocol': None,
            'length': None,
            'info': None
        }
        
        # Parse timestamp
        time_match = re.match(r'^(\d+:\d+:\d+\.\d+)', line)
        if time_match:
            packet['timestamp'] = time_match.group(1)
        
        # Parse MAC addresses
        mac_match = re.search(r'([0-9a-f:]{17}) > ([0-9a-f:]{17})', line, re.IGNORECASE)
        if mac_match:
            packet['src_mac'] = mac_match.group(1)
            packet['dst_mac'] = mac_match.group(2)
        
        # Parse IP addresses and ports
        ip_match = re.search(r'(\d+\.\d+\.\d+\.\d+)\.?(\d+)? > (\d+\.\d+\.\d+\.\d+)\.?(\d+)?', line)
        if ip_match:
            packet['src_ip'] = ip_match.group(1)
            packet['src_port'] = int(ip_match.group(2)) if ip_match.group(2) else None
            packet['dst_ip'] = ip_match.group(3)
            packet['dst_port'] = int(ip_match.group(4)) if ip_match.group(4) else None
        
        # Parse protocol
        if 'TCP' in line or 'tcp' in line:
            packet['protocol'] = 'TCP'
        elif 'UDP' in line or 'udp' in line:
            packet['protocol'] = 'UDP'
        elif 'ICMP' in line or 'icmp' in line:
            packet['protocol'] = 'ICMP'
        elif 'ARP' in line or 'arp' in line:
            packet['protocol'] = 'ARP'
        elif 'DNS' in line or 'domain' in line:
            packet['protocol'] = 'DNS'
        else:
            packet['protocol'] = 'OTHER'
        
        # Parse length
        len_match = re.search(r'length (\d+)', line)
        if len_match:
            packet['length'] = int(len_match.group(1))
        
        # Extract additional info
        if 'Flags' in line:
            flags_match = re.search(r'Flags \[([^\]]+)\]', line)
            if flags_match:
                packet['info'] = f"TCP Flags: {flags_match.group(1)}"
        elif 'ARP' in line:
            if 'Request' in line:
                packet['info'] = 'ARP Request'
            elif 'Reply' in line:
                packet['info'] = 'ARP Reply'
        
        return packet
    
    def get_captured_packets(self) -> List[Dict]:
        """Get all captured packets."""
        return self._packets.copy()
    
    def clear_packets(self):
        """Clear captured packets."""
        self._packets = []
    
    def get_packet_stats(self) -> Dict:
        """Get statistics about captured packets."""
        if not self._packets:
            return {
                'total': 0,
                'protocols': {},
                'top_sources': {},
                'top_destinations': {}
            }
        
        protocols = defaultdict(int)
        sources = defaultdict(int)
        destinations = defaultdict(int)
        total_bytes = 0
        
        for packet in self._packets:
            protocols[packet.get('protocol', 'UNKNOWN')] += 1
            if packet.get('src_ip'):
                sources[packet['src_ip']] += 1
            if packet.get('dst_ip'):
                destinations[packet['dst_ip']] += 1
            if packet.get('length'):
                total_bytes += packet['length']
        
        return {
            'total': len(self._packets),
            'total_bytes': total_bytes,
            'protocols': dict(protocols),
            'top_sources': dict(sorted(sources.items(), key=lambda x: x[1], reverse=True)[:10]),
            'top_destinations': dict(sorted(destinations.items(), key=lambda x: x[1], reverse=True)[:10])
        }
    
    async def capture_to_file(
        self,
        filename: str,
        interface: str = None,
        filter_expr: str = None,
        max_packets: int = None,
        timeout: int = None
    ):
        """Capture packets to a pcap file."""
        cmd = ['tcpdump', '-w', filename]
        
        if interface:
            cmd.extend(['-i', interface])
        
        if max_packets:
            cmd.extend(['-c', str(max_packets)])
        
        if filter_expr:
            cmd.append(filter_expr)
        
        logger.info(f"Capturing to file: {filename}")
        
        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            if timeout:
                try:
                    await asyncio.wait_for(proc.wait(), timeout=timeout)
                except asyncio.TimeoutError:
                    proc.terminate()
                    await proc.wait()
            else:
                await proc.wait()
            
            return os.path.exists(filename)
            
        except Exception as e:
            logger.error(f"Error capturing to file: {e}")
            return False
    
    async def read_pcap_file(self, filename: str) -> List[Dict]:
        """Read packets from a pcap file."""
        packets = []
        
        try:
            proc = await asyncio.create_subprocess_exec(
                'tcpdump', '-nn', '-r', filename,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            stdout, _ = await proc.communicate()
            
            for line in stdout.decode().split('\n'):
                packet = self._parse_tcpdump_line(line)
                if packet:
                    packets.append(packet)
                    
        except Exception as e:
            logger.error(f"Error reading pcap file: {e}")
        
        return packets
    
    def filter_packets(
        self,
        packets: List[Dict] = None,
        src_ip: str = None,
        dst_ip: str = None,
        protocol: str = None,
        port: int = None
    ) -> List[Dict]:
        """Filter packets based on criteria."""
        if packets is None:
            packets = self._packets
        
        filtered = []
        for packet in packets:
            if src_ip and packet.get('src_ip') != src_ip:
                continue
            if dst_ip and packet.get('dst_ip') != dst_ip:
                continue
            if protocol and packet.get('protocol') != protocol.upper():
                continue
            if port:
                if packet.get('src_port') != port and packet.get('dst_port') != port:
                    continue
            filtered.append(packet)
        
        return filtered
    
    def export_packets(self, filename: str, format: str = 'json') -> bool:
        """Export captured packets to a file."""
        try:
            if format == 'json':
                with open(filename, 'w') as f:
                    json.dump(self._packets, f, indent=2)
            elif format == 'csv':
                import csv
                with open(filename, 'w', newline='') as f:
                    if self._packets:
                        writer = csv.DictWriter(f, fieldnames=self._packets[0].keys())
                        writer.writeheader()
                        writer.writerows(self._packets)
            else:
                logger.error(f"Unknown export format: {format}")
                return False
            return True
        except Exception as e:
            logger.error(f"Error exporting packets: {e}")
            return False
    
    def get_conversations(self) -> List[Dict]:
        """Get unique conversations from captured packets."""
        conversations = defaultdict(lambda: {
            'packets': 0,
            'bytes': 0,
            'protocols': set()
        })
        
        for packet in self._packets:
            src = packet.get('src_ip')
            dst = packet.get('dst_ip')
            if src and dst:
                # Normalize conversation key (smaller IP first)
                key = tuple(sorted([src, dst]))
                conversations[key]['packets'] += 1
                conversations[key]['bytes'] += packet.get('length', 0)
                if packet.get('protocol'):
                    conversations[key]['protocols'].add(packet['protocol'])
        
        result = []
        for (ip1, ip2), stats in conversations.items():
            result.append({
                'ip1': ip1,
                'ip2': ip2,
                'packets': stats['packets'],
                'bytes': stats['bytes'],
                'protocols': list(stats['protocols'])
            })
        
        return sorted(result, key=lambda x: x['packets'], reverse=True)
