"""FastAPI REST API server for NetWatch."""
import asyncio
import os
from typing import Optional, List, Dict, Any
from datetime import datetime

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, FileResponse
from pydantic import BaseModel

from ..core.config import Config
from ..core.database import Database
from ..core.models import DeviceType, DeviceStatus, DeviceMetadata, AutomationTask
from ..topology.mapper import TopologyMapper
from ..monitoring.monitor import DeviceMonitor
from ..monitoring.snmp import SNMPMonitor
from ..traffic.analyzer import TrafficAnalyzer
from ..sniffer.capture import PacketCapture
from ..automation.executor import AutomationExecutor, TASK_TEMPLATES
from ..automation.scheduler import TaskScheduler, EVENT_TYPES


# Pydantic models for API
class DeviceCreate(BaseModel):
    ip_address: str
    hostname: Optional[str] = None
    mac_address: Optional[str] = None
    device_type: Optional[str] = "unknown"
    x: Optional[float] = 0
    y: Optional[float] = 0


class DeviceUpdate(BaseModel):
    hostname: Optional[str] = None
    device_type: Optional[str] = None
    x: Optional[float] = None
    y: Optional[float] = None


class MetadataUpdate(BaseModel):
    name: Optional[str] = None
    location: Optional[str] = None
    owner: Optional[str] = None
    notes: Optional[str] = None
    tags: Optional[List[str]] = None
    custom_fields: Optional[Dict[str, Any]] = None
    icon: Optional[str] = None
    color: Optional[str] = None


class LinkCreate(BaseModel):
    source_id: str
    target_id: str
    link_type: Optional[str] = "unknown"
    bandwidth: Optional[int] = None


class TaskCreate(BaseModel):
    name: str
    description: Optional[str] = None
    device_id: Optional[str] = None
    trigger_type: Optional[str] = "manual"
    trigger_config: Optional[Dict[str, Any]] = None
    script_type: Optional[str] = "shell"
    script_content: str


class TaskUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    trigger_type: Optional[str] = None
    trigger_config: Optional[Dict[str, Any]] = None
    script_type: Optional[str] = None
    script_content: Optional[str] = None
    enabled: Optional[bool] = None


class QuickCommand(BaseModel):
    command: str
    device_id: Optional[str] = None


class CaptureRequest(BaseModel):
    interface: Optional[str] = None
    filter_expr: Optional[str] = None
    max_packets: Optional[int] = 1000
    timeout: Optional[int] = 30


class NetWatchAPI:
    """NetWatch API wrapper class."""
    
    def __init__(self, config: Config = None):
        self.config = config or Config.load()
        self.db = Database(self.config.db_path)
        self.topology = TopologyMapper(self.db, self.config)
        self.monitor = DeviceMonitor(self.db, self.config)
        self.snmp = SNMPMonitor(self.config)
        self.traffic = TrafficAnalyzer(self.db, self.config)
        self.capture = PacketCapture(self.config)
        self.executor = AutomationExecutor(self.db, self.config)
        self.scheduler = TaskScheduler(self.db, self.executor)
        self._websocket_clients: List[WebSocket] = []
        self._background_tasks: List[asyncio.Task] = []
    
    async def start_background_services(self):
        """Start background monitoring and analysis services."""
        # Start monitoring
        monitor_task = asyncio.create_task(
            self.monitor.start_continuous_monitoring(self.config.monitor_interval)
        )
        self._background_tasks.append(monitor_task)
        
        # Start traffic analysis
        traffic_task = asyncio.create_task(
            self.traffic.start_continuous_analysis(self.config.traffic_sample_interval)
        )
        self._background_tasks.append(traffic_task)
        
        # Start scheduler
        scheduler_task = asyncio.create_task(self.scheduler.start())
        self._background_tasks.append(scheduler_task)
        
        # Add callback for WebSocket notifications
        self.monitor.add_callback(self._broadcast_event)
    
    async def stop_background_services(self):
        """Stop background services."""
        self.monitor.stop_monitoring()
        self.traffic.stop_analysis()
        self.scheduler.stop()
        
        for task in self._background_tasks:
            task.cancel()
    
    async def _broadcast_event(self, event_type: str, data: Dict):
        """Broadcast event to all WebSocket clients."""
        message = {'type': event_type, 'data': data, 'timestamp': datetime.now().isoformat()}
        
        disconnected = []
        for ws in self._websocket_clients:
            try:
                await ws.send_json(message)
            except Exception:
                disconnected.append(ws)
        
        for ws in disconnected:
            self._websocket_clients.remove(ws)
        
        # Trigger automation events
        await self.scheduler.trigger_event(event_type, data)


def create_app(config: Config = None) -> FastAPI:
    """Create and configure the FastAPI application."""
    
    app = FastAPI(
        title="NetWatch",
        description="Network Monitoring and Topology Mapping",
        version="1.0.0"
    )
    
    # CORS middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    
    # Initialize API
    api = NetWatchAPI(config)
    
    # Store API instance in app state
    app.state.api = api
    
    @app.on_event("startup")
    async def startup():
        await api.start_background_services()
    
    @app.on_event("shutdown")
    async def shutdown():
        await api.stop_background_services()
    
    # ==================== Topology Routes ====================
    
    @app.get("/api/topology")
    async def get_topology():
        """Get the current network topology graph."""
        return api.topology.get_topology_graph()
    
    @app.post("/api/topology/discover")
    async def discover_topology(networks: Optional[List[str]] = None):
        """Trigger network discovery."""
        result = await api.topology.discover_topology(networks)
        return result
    
    # ==================== Device Routes ====================
    
    @app.get("/api/devices")
    async def get_devices():
        """Get all devices."""
        devices = api.db.get_all_devices()
        return [d.to_dict() for d in devices]
    
    @app.get("/api/devices/{device_id}")
    async def get_device(device_id: str):
        """Get a specific device."""
        device = api.db.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        
        result = device.to_dict()
        metadata = api.db.get_metadata(device_id)
        if metadata:
            result['metadata'] = metadata.to_dict()
        
        return result
    
    @app.post("/api/devices")
    async def create_device(device: DeviceCreate):
        """Create a new device."""
        new_device = api.topology.add_manual_device(
            device.ip_address,
            hostname=device.hostname,
            mac_address=device.mac_address,
            device_type=device.device_type,
            x=device.x,
            y=device.y
        )
        return new_device.to_dict()
    
    @app.put("/api/devices/{device_id}")
    async def update_device(device_id: str, update: DeviceUpdate):
        """Update a device."""
        device = api.db.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        
        if update.hostname is not None:
            device.hostname = update.hostname
        if update.device_type is not None:
            device.device_type = DeviceType(update.device_type)
        if update.x is not None:
            device.x_position = update.x
        if update.y is not None:
            device.y_position = update.y
        
        api.db.save_device(device)
        return device.to_dict()
    
    @app.put("/api/devices/{device_id}/position")
    async def update_device_position(device_id: str, x: float, y: float):
        """Update device position on the map."""
        success = api.topology.update_device_position(device_id, x, y)
        if not success:
            raise HTTPException(status_code=404, detail="Device not found")
        return {"success": True}
    
    @app.delete("/api/devices/{device_id}")
    async def delete_device(device_id: str):
        """Delete a device."""
        success = api.topology.remove_device(device_id)
        if not success:
            raise HTTPException(status_code=404, detail="Device not found")
        return {"success": True}
    
    @app.post("/api/devices/{device_id}/refresh")
    async def refresh_device(device_id: str):
        """Refresh device information."""
        device = await api.topology.refresh_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        return device.to_dict()
    
    # ==================== Metadata Routes ====================
    
    @app.get("/api/devices/{device_id}/metadata")
    async def get_device_metadata(device_id: str):
        """Get device metadata."""
        metadata = api.db.get_metadata(device_id)
        if not metadata:
            return {}
        return metadata.to_dict()
    
    @app.put("/api/devices/{device_id}/metadata")
    async def update_device_metadata(device_id: str, update: MetadataUpdate):
        """Update device metadata."""
        device = api.db.get_device(device_id)
        if not device:
            raise HTTPException(status_code=404, detail="Device not found")
        
        metadata = api.db.get_metadata(device_id)
        if not metadata:
            metadata = DeviceMetadata(device_id=device_id)
        
        if update.name is not None:
            metadata.name = update.name
        if update.location is not None:
            metadata.location = update.location
        if update.owner is not None:
            metadata.owner = update.owner
        if update.notes is not None:
            metadata.notes = update.notes
        if update.tags is not None:
            metadata.tags = update.tags
        if update.custom_fields is not None:
            metadata.custom_fields = update.custom_fields
        if update.icon is not None:
            metadata.icon = update.icon
        if update.color is not None:
            metadata.color = update.color
        
        api.db.save_metadata(metadata)
        return metadata.to_dict()
    
    # ==================== Link Routes ====================
    
    @app.get("/api/links")
    async def get_links():
        """Get all links."""
        links = api.db.get_all_links()
        return [l.to_dict() for l in links]
    
    @app.post("/api/links")
    async def create_link(link: LinkCreate):
        """Create a new link."""
        new_link = api.topology.add_manual_link(
            link.source_id,
            link.target_id,
            link_type=link.link_type,
            bandwidth=link.bandwidth
        )
        return new_link.to_dict()
    
    @app.delete("/api/links/{link_id}")
    async def delete_link(link_id: str):
        """Delete a link."""
        api.topology.remove_link(link_id)
        return {"success": True}
    
    # ==================== Monitoring Routes ====================
    
    @app.get("/api/monitoring/summary")
    async def get_monitoring_summary():
        """Get network monitoring summary."""
        return await api.monitor.get_network_summary()
    
    @app.get("/api/monitoring/devices/{device_id}")
    async def monitor_device(device_id: str):
        """Get monitoring data for a device."""
        return await api.monitor.monitor_device(device_id)
    
    @app.get("/api/monitoring/devices/{device_id}/history")
    async def get_device_history(device_id: str, hours: int = 24):
        """Get monitoring history for a device."""
        return api.monitor.get_device_history(device_id, hours)
    
    @app.get("/api/alerts")
    async def get_alerts(limit: int = 100, unacknowledged: bool = False):
        """Get alerts."""
        return api.monitor.get_alerts(limit, unacknowledged)
    
    @app.post("/api/alerts/{alert_id}/acknowledge")
    async def acknowledge_alert(alert_id: str):
        """Acknowledge an alert."""
        api.monitor.acknowledge_alert(alert_id)
        return {"success": True}
    
    # ==================== SNMP Routes ====================
    
    @app.get("/api/snmp/{device_id}")
    async def get_snmp_data(device_id: str, community: str = "public"):
        """Get SNMP data for a device."""
        device = api.db.get_device(device_id)
        if not device or not device.ip_address:
            raise HTTPException(status_code=404, detail="Device not found")
        
        return await api.snmp.full_snmp_poll(device.ip_address, community)
    
    @app.get("/api/snmp/{device_id}/check")
    async def check_snmp(device_id: str, community: str = "public"):
        """Check if SNMP is available on a device."""
        device = api.db.get_device(device_id)
        if not device or not device.ip_address:
            raise HTTPException(status_code=404, detail="Device not found")
        
        available = await api.snmp.check_snmp_available(device.ip_address, community)
        return {"available": available}
    
    # ==================== Traffic Routes ====================
    
    @app.get("/api/traffic/summary")
    async def get_traffic_summary():
        """Get traffic summary."""
        return await api.traffic.get_traffic_summary()
    
    @app.get("/api/traffic/top-talkers")
    async def get_top_talkers(limit: int = 10):
        """Get top talkers."""
        return await api.traffic.get_top_talkers(limit)
    
    @app.get("/api/traffic/protocols")
    async def get_protocol_distribution():
        """Get protocol distribution."""
        return await api.traffic.get_protocol_distribution()
    
    @app.get("/api/traffic/ports")
    async def get_port_usage():
        """Get port usage statistics."""
        return await api.traffic.get_port_usage()
    
    @app.get("/api/traffic/devices/{device_id}")
    async def get_device_traffic(device_id: str, hours: int = 24):
        """Get traffic history for a device."""
        return api.traffic.get_traffic_history(device_id, hours)
    
    # ==================== Capture Routes ====================
    
    @app.post("/api/capture/start")
    async def start_capture(request: CaptureRequest, background_tasks: BackgroundTasks):
        """Start packet capture."""
        background_tasks.add_task(
            api.capture.start_capture,
            interface=request.interface,
            filter_expr=request.filter_expr,
            max_packets=request.max_packets,
            timeout=request.timeout
        )
        return {"status": "started"}
    
    @app.post("/api/capture/stop")
    async def stop_capture():
        """Stop packet capture."""
        await api.capture.stop_capture()
        return {"status": "stopped"}
    
    @app.get("/api/capture/packets")
    async def get_captured_packets():
        """Get captured packets."""
        return api.capture.get_captured_packets()
    
    @app.get("/api/capture/stats")
    async def get_capture_stats():
        """Get capture statistics."""
        return api.capture.get_packet_stats()
    
    @app.get("/api/capture/conversations")
    async def get_conversations():
        """Get network conversations from captured packets."""
        return api.capture.get_conversations()
    
    @app.post("/api/capture/clear")
    async def clear_capture():
        """Clear captured packets."""
        api.capture.clear_packets()
        return {"success": True}
    
    # ==================== Automation Routes ====================
    
    @app.get("/api/tasks")
    async def get_tasks():
        """Get all automation tasks."""
        tasks = api.executor.get_all_tasks()
        return [t.to_dict() for t in tasks]
    
    @app.get("/api/tasks/templates")
    async def get_task_templates():
        """Get available task templates."""
        return TASK_TEMPLATES
    
    @app.get("/api/tasks/events")
    async def get_event_types():
        """Get available event types."""
        return EVENT_TYPES
    
    @app.get("/api/tasks/{task_id}")
    async def get_task(task_id: str):
        """Get a specific task."""
        task = api.executor.get_task(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found")
        return task.to_dict()
    
    @app.post("/api/tasks")
    async def create_task(task: TaskCreate):
        """Create a new automation task."""
        new_task = api.executor.create_task(
            name=task.name,
            description=task.description,
            device_id=task.device_id,
            trigger_type=task.trigger_type,
            trigger_config=task.trigger_config,
            script_type=task.script_type,
            script_content=task.script_content
        )
        api.scheduler.add_task(new_task)
        return new_task.to_dict()
    
    @app.put("/api/tasks/{task_id}")
    async def update_task(task_id: str, update: TaskUpdate):
        """Update a task."""
        updated = api.executor.update_task(
            task_id,
            **{k: v for k, v in update.dict().items() if v is not None}
        )
        if not updated:
            raise HTTPException(status_code=404, detail="Task not found")
        api.scheduler.update_task(updated)
        return updated.to_dict()
    
    @app.delete("/api/tasks/{task_id}")
    async def delete_task(task_id: str):
        """Delete a task."""
        api.scheduler.remove_task(task_id)
        api.executor.delete_task(task_id)
        return {"success": True}
    
    @app.post("/api/tasks/{task_id}/run")
    async def run_task(task_id: str):
        """Run a task immediately."""
        result = await api.executor.execute_task(task_id)
        return result
    
    @app.post("/api/tasks/quick-command")
    async def run_quick_command(cmd: QuickCommand):
        """Run a quick shell command."""
        result = await api.executor.execute_quick_command(cmd.command, cmd.device_id)
        return result
    
    @app.get("/api/devices/{device_id}/tasks")
    async def get_device_tasks(device_id: str):
        """Get tasks for a specific device."""
        tasks = api.executor.get_device_tasks(device_id)
        return [t.to_dict() for t in tasks]
    
    # ==================== Network Routes ====================
    
    @app.get("/api/networks")
    async def get_networks():
        """Get all networks."""
        networks = api.db.get_all_networks()
        return [n.to_dict() for n in networks]
    
    # ==================== Config Routes ====================
    
    @app.get("/api/config")
    async def get_config():
        """Get current configuration."""
        return api.config.to_dict()
    
    @app.put("/api/config")
    async def update_config(config: Dict[str, Any]):
        """Update configuration."""
        for key, value in config.items():
            if hasattr(api.config, key):
                setattr(api.config, key, value)
        api.config.save()
        return api.config.to_dict()
    
    # ==================== WebSocket ====================
    
    @app.websocket("/ws")
    async def websocket_endpoint(websocket: WebSocket):
        """WebSocket endpoint for real-time updates."""
        await websocket.accept()
        api._websocket_clients.append(websocket)
        
        try:
            while True:
                # Keep connection alive and handle incoming messages
                data = await websocket.receive_text()
                # Handle commands from client if needed
        except WebSocketDisconnect:
            api._websocket_clients.remove(websocket)
    
    # ==================== Static Files & UI ====================
    
    # Get the directory where this file is located
    current_dir = os.path.dirname(os.path.abspath(__file__))
    web_dir = os.path.join(os.path.dirname(current_dir), 'web')
    static_dir = os.path.join(web_dir, 'static')
    
    if os.path.exists(static_dir):
        app.mount("/static", StaticFiles(directory=static_dir), name="static")
    
    @app.get("/", response_class=HTMLResponse)
    async def root():
        """Serve the main UI."""
        template_path = os.path.join(web_dir, 'templates', 'index.html')
        if os.path.exists(template_path):
            with open(template_path, 'r') as f:
                return f.read()
        return """
        <html>
            <head><title>NetWatch</title></head>
            <body>
                <h1>NetWatch API</h1>
                <p>API is running. Visit <a href="/docs">/docs</a> for API documentation.</p>
            </body>
        </html>
        """
    
    return app
