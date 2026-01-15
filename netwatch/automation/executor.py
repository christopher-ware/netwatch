"""Script execution for automation tasks."""
import asyncio
import subprocess
import os
import tempfile
from datetime import datetime
from typing import Dict, Optional, Any
import logging

from ..core.models import AutomationTask, Device
from ..core.database import Database

logger = logging.getLogger(__name__)


class AutomationExecutor:
    """Execute automation scripts safely."""
    
    def __init__(self, db: Database, config=None):
        self.db = db
        self.config = config
        self.max_runtime = config.max_script_runtime if config else 300
        self.sandbox = config.script_sandbox if config else True
        self._running_tasks: Dict[str, asyncio.Task] = {}
    
    async def execute_task(self, task_id: str, context: Dict = None) -> Dict:
        """Execute an automation task."""
        task = self.db.get_task(task_id)
        if not task:
            return {'success': False, 'error': 'Task not found'}
        
        if not task.enabled:
            return {'success': False, 'error': 'Task is disabled'}
        
        # Build execution context
        exec_context = self._build_context(task, context)
        
        # Execute based on script type
        if task.script_type == 'shell':
            result = await self._execute_shell(task.script_content, exec_context)
        elif task.script_type == 'python':
            result = await self._execute_python(task.script_content, exec_context)
        else:
            result = {'success': False, 'error': f'Unknown script type: {task.script_type}'}
        
        # Update task with result
        task.last_run = datetime.now()
        task.last_result = 'success' if result['success'] else f"error: {result.get('error', 'unknown')}"
        self.db.save_task(task)
        
        return result
    
    def _build_context(self, task: AutomationTask, extra_context: Dict = None) -> Dict:
        """Build execution context with device info and environment."""
        context = {
            'TASK_ID': task.id,
            'TASK_NAME': task.name,
            'TIMESTAMP': datetime.now().isoformat()
        }
        
        # Add device info if task is device-specific
        if task.device_id:
            device = self.db.get_device(task.device_id)
            if device:
                context.update({
                    'DEVICE_ID': device.id,
                    'DEVICE_IP': device.ip_address or '',
                    'DEVICE_MAC': device.mac_address or '',
                    'DEVICE_HOSTNAME': device.hostname or '',
                    'DEVICE_TYPE': device.device_type.value,
                    'DEVICE_STATUS': device.status.value
                })
                
                # Add metadata
                metadata = self.db.get_metadata(device.id)
                if metadata:
                    context.update({
                        'DEVICE_NAME': metadata.name or '',
                        'DEVICE_LOCATION': metadata.location or '',
                        'DEVICE_OWNER': metadata.owner or ''
                    })
        
        # Add extra context
        if extra_context:
            context.update(extra_context)
        
        return context
    
    async def _execute_shell(self, script: str, context: Dict) -> Dict:
        """Execute a shell script."""
        result = {
            'success': False,
            'stdout': '',
            'stderr': '',
            'return_code': None,
            'duration': 0
        }
        
        # Create temporary script file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.sh', delete=False) as f:
            f.write('#!/bin/bash\n')
            f.write(script)
            script_path = f.name
        
        try:
            os.chmod(script_path, 0o755)
            
            # Build environment
            env = os.environ.copy()
            env.update({k: str(v) for k, v in context.items()})
            
            start_time = datetime.now()
            
            proc = await asyncio.create_subprocess_exec(
                '/bin/bash', script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=env
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=self.max_runtime
                )
                result['stdout'] = stdout.decode()
                result['stderr'] = stderr.decode()
                result['return_code'] = proc.returncode
                result['success'] = proc.returncode == 0
            except asyncio.TimeoutError:
                proc.kill()
                result['error'] = f'Script timed out after {self.max_runtime}s'
            
            result['duration'] = (datetime.now() - start_time).total_seconds()
            
        except Exception as e:
            result['error'] = str(e)
        finally:
            os.unlink(script_path)
        
        return result
    
    async def _execute_python(self, script: str, context: Dict) -> Dict:
        """Execute a Python script."""
        result = {
            'success': False,
            'stdout': '',
            'stderr': '',
            'return_code': None,
            'duration': 0
        }
        
        # Wrap script with context injection
        wrapped_script = f'''
import os
import sys
import json

# Inject context as variables
context = {repr(context)}
for key, value in context.items():
    globals()[key] = value
    os.environ[key] = str(value)

# User script starts here
{script}
'''
        
        # Create temporary script file
        with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
            f.write(wrapped_script)
            script_path = f.name
        
        try:
            start_time = datetime.now()
            
            proc = await asyncio.create_subprocess_exec(
                'python3', script_path,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )
            
            try:
                stdout, stderr = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=self.max_runtime
                )
                result['stdout'] = stdout.decode()
                result['stderr'] = stderr.decode()
                result['return_code'] = proc.returncode
                result['success'] = proc.returncode == 0
            except asyncio.TimeoutError:
                proc.kill()
                result['error'] = f'Script timed out after {self.max_runtime}s'
            
            result['duration'] = (datetime.now() - start_time).total_seconds()
            
        except Exception as e:
            result['error'] = str(e)
        finally:
            os.unlink(script_path)
        
        return result
    
    async def execute_quick_command(self, command: str, device_id: str = None) -> Dict:
        """Execute a quick shell command."""
        context = {}
        
        if device_id:
            device = self.db.get_device(device_id)
            if device:
                context = {
                    'DEVICE_IP': device.ip_address or '',
                    'DEVICE_MAC': device.mac_address or '',
                    'DEVICE_HOSTNAME': device.hostname or ''
                }
        
        return await self._execute_shell(command, context)
    
    def create_task(
        self,
        name: str,
        script_content: str,
        script_type: str = 'shell',
        device_id: str = None,
        trigger_type: str = 'manual',
        trigger_config: Dict = None,
        description: str = None
    ) -> AutomationTask:
        """Create a new automation task."""
        task = AutomationTask(
            name=name,
            description=description,
            device_id=device_id,
            trigger_type=trigger_type,
            trigger_config=trigger_config or {},
            script_type=script_type,
            script_content=script_content
        )
        self.db.save_task(task)
        return task
    
    def update_task(self, task_id: str, **kwargs) -> Optional[AutomationTask]:
        """Update an existing task."""
        task = self.db.get_task(task_id)
        if not task:
            return None
        
        for key, value in kwargs.items():
            if hasattr(task, key):
                setattr(task, key, value)
        
        self.db.save_task(task)
        return task
    
    def delete_task(self, task_id: str) -> bool:
        """Delete a task."""
        self.db.delete_task(task_id)
        return True
    
    def get_task(self, task_id: str) -> Optional[AutomationTask]:
        """Get a task by ID."""
        return self.db.get_task(task_id)
    
    def get_all_tasks(self) -> list:
        """Get all tasks."""
        return self.db.get_all_tasks()
    
    def get_device_tasks(self, device_id: str) -> list:
        """Get tasks for a specific device."""
        return self.db.get_device_tasks(device_id)


# Pre-built automation templates
TASK_TEMPLATES = {
    'ping_check': {
        'name': 'Ping Check',
        'description': 'Check if device is reachable',
        'script_type': 'shell',
        'script_content': '''
ping -c 3 -W 2 "$DEVICE_IP"
if [ $? -eq 0 ]; then
    echo "Device $DEVICE_IP is reachable"
    exit 0
else
    echo "Device $DEVICE_IP is not reachable"
    exit 1
fi
'''
    },
    'port_check': {
        'name': 'Port Check',
        'description': 'Check if specific ports are open',
        'script_type': 'shell',
        'script_content': '''
PORTS="22 80 443"
for port in $PORTS; do
    nc -z -w 2 "$DEVICE_IP" $port
    if [ $? -eq 0 ]; then
        echo "Port $port is open on $DEVICE_IP"
    else
        echo "Port $port is closed on $DEVICE_IP"
    fi
done
'''
    },
    'backup_config': {
        'name': 'Backup Configuration',
        'description': 'Backup device configuration via SSH',
        'script_type': 'shell',
        'script_content': '''
BACKUP_DIR="/var/backups/netwatch"
mkdir -p "$BACKUP_DIR"
DATE=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/${DEVICE_HOSTNAME}_${DATE}.txt"

# Example for Linux devices
ssh -o ConnectTimeout=10 "$DEVICE_IP" "cat /etc/hostname; uname -a" > "$BACKUP_FILE" 2>&1

if [ $? -eq 0 ]; then
    echo "Backup saved to $BACKUP_FILE"
else
    echo "Backup failed"
    exit 1
fi
'''
    },
    'disk_check': {
        'name': 'Disk Space Check',
        'description': 'Check disk space on remote device',
        'script_type': 'shell',
        'script_content': '''
ssh -o ConnectTimeout=10 "$DEVICE_IP" "df -h" 2>&1
'''
    },
    'service_restart': {
        'name': 'Service Restart',
        'description': 'Restart a service on remote device',
        'script_type': 'shell',
        'script_content': '''
SERVICE_NAME="${SERVICE_NAME:-nginx}"
ssh -o ConnectTimeout=10 "$DEVICE_IP" "sudo systemctl restart $SERVICE_NAME" 2>&1
if [ $? -eq 0 ]; then
    echo "Service $SERVICE_NAME restarted successfully"
else
    echo "Failed to restart service $SERVICE_NAME"
    exit 1
fi
'''
    },
    'log_collection': {
        'name': 'Log Collection',
        'description': 'Collect logs from remote device',
        'script_type': 'python',
        'script_content': '''
import subprocess
import os
from datetime import datetime

log_dir = "/var/log/netwatch/collected"
os.makedirs(log_dir, exist_ok=True)

timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
output_file = f"{log_dir}/{DEVICE_HOSTNAME}_{timestamp}.log"

# Collect system logs
result = subprocess.run(
    ["ssh", "-o", "ConnectTimeout=10", DEVICE_IP, "journalctl -n 100 --no-pager"],
    capture_output=True,
    text=True
)

with open(output_file, "w") as f:
    f.write(f"Logs from {DEVICE_IP} ({DEVICE_HOSTNAME})\\n")
    f.write(f"Collected at: {timestamp}\\n")
    f.write("=" * 50 + "\\n")
    f.write(result.stdout)

print(f"Logs saved to {output_file}")
'''
    },
    'network_test': {
        'name': 'Network Connectivity Test',
        'description': 'Test network connectivity to common endpoints',
        'script_type': 'python',
        'script_content': '''
import subprocess
import socket

endpoints = [
    ("8.8.8.8", "Google DNS"),
    ("1.1.1.1", "Cloudflare DNS"),
    ("208.67.222.222", "OpenDNS"),
]

print(f"Network connectivity test from {DEVICE_IP}")
print("=" * 50)

for ip, name in endpoints:
    result = subprocess.run(
        ["ping", "-c", "3", "-W", "2", ip],
        capture_output=True
    )
    status = "OK" if result.returncode == 0 else "FAILED"
    print(f"{name} ({ip}): {status}")

# DNS resolution test
try:
    socket.gethostbyname("google.com")
    print("DNS resolution: OK")
except socket.gaierror:
    print("DNS resolution: FAILED")
'''
    }
}
