// NetWatch - Network Monitor Application

class NetWatch {
    constructor() {
        this.topology = null;
        this.devices = [];
        this.selectedDevice = null;
        this.ws = null;
        this.simulation = null;
        
        this.init();
    }
    
    async init() {
        this.setupNavigation();
        this.setupEventListeners();
        this.setupWebSocket();
        await this.loadData();
        this.initTopologyMap();
    }
    
    setupNavigation() {
        document.querySelectorAll('.nav-btn').forEach(btn => {
            btn.addEventListener('click', (e) => {
                document.querySelectorAll('.nav-btn').forEach(b => b.classList.remove('active'));
                document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
                
                e.target.classList.add('active');
                const view = e.target.dataset.view;
                document.getElementById(`${view}-view`).classList.add('active');
                
                if (view === 'topology') this.updateTopology();
                if (view === 'devices') this.renderDevicesTable();
                if (view === 'monitoring') this.loadMonitoringData();
                if (view === 'traffic') this.loadTrafficData();
                if (view === 'automation') this.loadTasks();
            });
        });
    }
    
    setupEventListeners() {
        // Discover button
        document.getElementById('discover-btn').addEventListener('click', () => this.discoverNetwork());
        
        // Refresh button
        document.getElementById('refresh-btn').addEventListener('click', () => this.loadData());
        
        // Zoom controls
        document.getElementById('zoom-in').addEventListener('click', () => this.zoomMap(1.2));
        document.getElementById('zoom-out').addEventListener('click', () => this.zoomMap(0.8));
        document.getElementById('zoom-reset').addEventListener('click', () => this.resetMapView());
        
        // Layout select
        document.getElementById('layout-select').addEventListener('change', (e) => {
            this.applyLayout(e.target.value);
        });
        
        // Show labels/status
        document.getElementById('show-labels').addEventListener('change', () => this.updateTopology());
        document.getElementById('show-status').addEventListener('change', () => this.updateTopology());
        
        // Device search
        document.getElementById('device-search').addEventListener('input', (e) => {
            this.filterDevices(e.target.value);
        });
        
        // Add device button
        document.getElementById('add-device-btn').addEventListener('click', () => this.showAddDeviceModal());
        
        // Capture controls
        document.getElementById('start-capture').addEventListener('click', () => this.startCapture());
        document.getElementById('stop-capture').addEventListener('click', () => this.stopCapture());
        
        // Add task button
        document.getElementById('add-task-btn').addEventListener('click', () => this.showAddTaskModal());
    }
    
    setupWebSocket() {
        const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
        const wsUrl = `${protocol}//${window.location.host}/ws`;
        
        try {
            this.ws = new WebSocket(wsUrl);
            
            this.ws.onopen = () => {
                console.log('WebSocket connected');
            };
            
            this.ws.onmessage = (event) => {
                const data = JSON.parse(event.data);
                this.handleWebSocketMessage(data);
            };
            
            this.ws.onclose = () => {
                console.log('WebSocket disconnected, reconnecting...');
                setTimeout(() => this.setupWebSocket(), 5000);
            };
        } catch (e) {
            console.error('WebSocket error:', e);
        }
    }
    
    handleWebSocketMessage(data) {
        if (data.type === 'status_change') {
            this.showToast(`Device ${data.data.ip} is now ${data.data.new_status}`, 
                data.data.new_status === 'up' ? 'success' : 'error');
            this.loadData();
        }
    }
    
    async loadData() {
        try {
            const [topology, summary, alerts, networks] = await Promise.all([
                this.api('/api/topology'),
                this.api('/api/monitoring/summary'),
                this.api('/api/alerts?limit=10'),
                this.api('/api/networks')
            ]);
            
            this.topology = topology;
            this.devices = topology.nodes;
            
            this.updateSummary(summary);
            this.updateAlerts(alerts);
            this.updateNetworks(networks);
            this.updateTopology();
        } catch (e) {
            console.error('Error loading data:', e);
            this.showToast('Error loading data', 'error');
        }
    }
    
    async api(url, options = {}) {
        const response = await fetch(url, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            }
        });
        
        if (!response.ok) {
            throw new Error(`API error: ${response.status}`);
        }
        
        return response.json();
    }
    
    updateSummary(summary) {
        document.getElementById('stat-total').textContent = summary.devices.total;
        document.getElementById('stat-up').textContent = summary.devices.up;
        document.getElementById('stat-down').textContent = summary.devices.down;
        document.getElementById('stat-alerts').textContent = summary.alerts.total;
    }
    
    updateAlerts(alerts) {
        const container = document.getElementById('alerts-list');
        container.innerHTML = alerts.map(alert => `
            <div class="alert-item ${alert.severity}">
                <div>${alert.message}</div>
                <small>${new Date(alert.timestamp).toLocaleTimeString()}</small>
            </div>
        `).join('') || '<div class="text-muted">No alerts</div>';
    }
    
    updateNetworks(networks) {
        const container = document.getElementById('networks-list');
        container.innerHTML = networks.map(net => `
            <div class="network-item">
                <div>${net.name || 'Network'}</div>
                <small>${net.cidr}</small>
            </div>
        `).join('') || '<div class="text-muted">No networks</div>';
    }
    
    initTopologyMap() {
        const container = document.getElementById('network-map');
        const width = container.clientWidth;
        const height = container.clientHeight;
        
        this.svg = d3.select('#network-map')
            .append('svg')
            .attr('width', '100%')
            .attr('height', '100%')
            .attr('viewBox', `0 0 ${width} ${height}`);
        
        // Add zoom behavior
        this.zoom = d3.zoom()
            .scaleExtent([0.1, 4])
            .on('zoom', (event) => {
                this.mapGroup.attr('transform', event.transform);
            });
        
        this.svg.call(this.zoom);
        
        // Create main group for zoom/pan
        this.mapGroup = this.svg.append('g');
        
        // Create groups for links and nodes
        this.linksGroup = this.mapGroup.append('g').attr('class', 'links');
        this.nodesGroup = this.mapGroup.append('g').attr('class', 'nodes');
        
        // Initialize force simulation
        this.simulation = d3.forceSimulation()
            .force('link', d3.forceLink().id(d => d.id).distance(100))
            .force('charge', d3.forceManyBody().strength(-300))
            .force('center', d3.forceCenter(width / 2, height / 2))
            .force('collision', d3.forceCollide().radius(40));
        
        this.updateTopology();
    }
    
    updateTopology() {
        if (!this.topology || !this.svg) return;
        
        const showLabels = document.getElementById('show-labels').checked;
        const showStatus = document.getElementById('show-status').checked;
        
        const nodes = this.topology.nodes;
        const links = this.topology.edges;
        
        // Update links
        const link = this.linksGroup.selectAll('.link')
            .data(links, d => d.id);
        
        link.exit().remove();
        
        const linkEnter = link.enter()
            .append('line')
            .attr('class', 'link');
        
        this.linkElements = linkEnter.merge(link);
        
        // Update nodes
        const node = this.nodesGroup.selectAll('.node')
            .data(nodes, d => d.id);
        
        node.exit().remove();
        
        const nodeEnter = node.enter()
            .append('g')
            .attr('class', d => `node node-${d.type} status-${d.status}`)
            .call(d3.drag()
                .on('start', (event, d) => this.dragStarted(event, d))
                .on('drag', (event, d) => this.dragged(event, d))
                .on('end', (event, d) => this.dragEnded(event, d)))
            .on('click', (event, d) => this.selectDevice(d))
            .on('dblclick', (event, d) => this.showDevicePanel(d));
        
        nodeEnter.append('circle')
            .attr('r', d => this.getNodeRadius(d));
        
        nodeEnter.append('text')
            .attr('class', 'node-label')
            .attr('dy', d => this.getNodeRadius(d) + 15);
        
        this.nodeElements = nodeEnter.merge(node);
        
        // Update node appearance
        this.nodeElements.select('circle')
            .attr('r', d => this.getNodeRadius(d));
        
        this.nodeElements.select('text')
            .text(d => showLabels ? (d.name || d.hostname || d.ip) : '')
            .attr('dy', d => this.getNodeRadius(d) + 15);
        
        this.nodeElements.attr('class', d => {
            let classes = `node node-${d.type}`;
            if (showStatus) classes += ` status-${d.status}`;
            if (this.selectedDevice && this.selectedDevice.id === d.id) classes += ' selected';
            return classes;
        });
        
        // Update simulation
        this.simulation.nodes(nodes);
        this.simulation.force('link').links(links);
        this.simulation.alpha(0.3).restart();
        
        this.simulation.on('tick', () => {
            this.linkElements
                .attr('x1', d => d.source.x)
                .attr('y1', d => d.source.y)
                .attr('x2', d => d.target.x)
                .attr('y2', d => d.target.y);
            
            this.nodeElements
                .attr('transform', d => `translate(${d.x}, ${d.y})`);
        });
    }
    
    getNodeRadius(d) {
        const sizes = {
            router: 25,
            switch: 22,
            server: 20,
            host: 15,
            unknown: 12
        };
        return sizes[d.type] || 15;
    }
    
    dragStarted(event, d) {
        if (!event.active) this.simulation.alphaTarget(0.3).restart();
        d.fx = d.x;
        d.fy = d.y;
    }
    
    dragged(event, d) {
        d.fx = event.x;
        d.fy = event.y;
    }
    
    async dragEnded(event, d) {
        if (!event.active) this.simulation.alphaTarget(0);
        d.fx = null;
        d.fy = null;
        
        // Save position
        try {
            await this.api(`/api/devices/${d.id}/position?x=${d.x}&y=${d.y}`, {
                method: 'PUT'
            });
        } catch (e) {
            console.error('Error saving position:', e);
        }
    }
    
    selectDevice(device) {
        this.selectedDevice = device;
        this.updateTopology();
    }
    
    async showDevicePanel(device) {
        const panel = document.getElementById('device-panel');
        const title = document.getElementById('panel-title');
        const content = document.getElementById('panel-content');
        
        title.textContent = device.name || device.hostname || device.ip;
        
        // Load full device data
        try {
            const fullDevice = await this.api(`/api/devices/${device.id}`);
            
            content.innerHTML = `
                <div class="panel-section">
                    <h4>Basic Info</h4>
                    <div class="panel-field">
                        <span class="panel-field-label">IP Address</span>
                        <span class="panel-field-value">${fullDevice.ip_address || 'N/A'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">MAC Address</span>
                        <span class="panel-field-value">${fullDevice.mac_address || 'N/A'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Hostname</span>
                        <span class="panel-field-value">${fullDevice.hostname || 'N/A'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Vendor</span>
                        <span class="panel-field-value">${fullDevice.vendor || 'Unknown'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Type</span>
                        <span class="panel-field-value">${fullDevice.device_type}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Status</span>
                        <span class="status-badge ${fullDevice.status}">${fullDevice.status}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">OS</span>
                        <span class="panel-field-value">${fullDevice.os_fingerprint || 'Unknown'}</span>
                    </div>
                </div>
                
                <div class="panel-section">
                    <h4>Open Ports</h4>
                    <div class="tags">
                        ${(fullDevice.open_ports || []).map(p => `<span class="tag">${p}</span>`).join('') || 'None'}
                    </div>
                </div>
                
                ${fullDevice.metadata ? `
                <div class="panel-section">
                    <h4>Metadata</h4>
                    <div class="panel-field">
                        <span class="panel-field-label">Name</span>
                        <span class="panel-field-value">${fullDevice.metadata.name || 'N/A'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Location</span>
                        <span class="panel-field-value">${fullDevice.metadata.location || 'N/A'}</span>
                    </div>
                    <div class="panel-field">
                        <span class="panel-field-label">Owner</span>
                        <span class="panel-field-value">${fullDevice.metadata.owner || 'N/A'}</span>
                    </div>
                    ${fullDevice.metadata.notes ? `
                    <div class="panel-field" style="flex-direction: column;">
                        <span class="panel-field-label">Notes</span>
                        <span class="panel-field-value">${fullDevice.metadata.notes}</span>
                    </div>
                    ` : ''}
                    ${fullDevice.metadata.tags && fullDevice.metadata.tags.length ? `
                    <div class="panel-field" style="flex-direction: column;">
                        <span class="panel-field-label">Tags</span>
                        <div class="tags">
                            ${fullDevice.metadata.tags.map(t => `<span class="tag">${t}</span>`).join('')}
                        </div>
                    </div>
                    ` : ''}
                </div>
                ` : ''}
                
                <div class="panel-section">
                    <h4>Actions</h4>
                    <div style="display: flex; flex-direction: column; gap: 0.5rem;">
                        <button class="btn" onclick="app.refreshDevice('${device.id}')">
                            🔄 Refresh
                        </button>
                        <button class="btn" onclick="app.pingDevice('${device.id}')">
                            📡 Ping
                        </button>
                        <button class="btn" onclick="app.editDeviceMetadata('${device.id}')">
                            ✏️ Edit Metadata
                        </button>
                        <button class="btn btn-danger" onclick="app.deleteDevice('${device.id}')">
                            🗑️ Delete
                        </button>
                    </div>
                </div>
            `;
            
            panel.classList.add('open');
        } catch (e) {
            console.error('Error loading device:', e);
            this.showToast('Error loading device details', 'error');
        }
    }
    
    zoomMap(factor) {
        this.svg.transition().duration(300).call(
            this.zoom.scaleBy, factor
        );
    }
    
    resetMapView() {
        this.svg.transition().duration(300).call(
            this.zoom.transform, d3.zoomIdentity
        );
    }
    
    applyLayout(layout) {
        const container = document.getElementById('network-map');
        const width = container.clientWidth;
        const height = container.clientHeight;
        
        if (layout === 'radial') {
            // Find center node (router)
            const center = this.topology.nodes.find(n => n.type === 'router') || this.topology.nodes[0];
            const others = this.topology.nodes.filter(n => n !== center);
            
            center.fx = width / 2;
            center.fy = height / 2;
            
            others.forEach((node, i) => {
                const angle = (2 * Math.PI * i) / others.length;
                const radius = Math.min(width, height) / 3;
                node.fx = width / 2 + radius * Math.cos(angle);
                node.fy = height / 2 + radius * Math.sin(angle);
            });
            
            this.simulation.alpha(0.3).restart();
            
            setTimeout(() => {
                this.topology.nodes.forEach(n => { n.fx = null; n.fy = null; });
            }, 1000);
            
        } else if (layout === 'grid') {
            const cols = Math.ceil(Math.sqrt(this.topology.nodes.length));
            const cellWidth = width / (cols + 1);
            const cellHeight = height / (Math.ceil(this.topology.nodes.length / cols) + 1);
            
            this.topology.nodes.forEach((node, i) => {
                node.fx = cellWidth * ((i % cols) + 1);
                node.fy = cellHeight * (Math.floor(i / cols) + 1);
            });
            
            this.simulation.alpha(0.3).restart();
            
            setTimeout(() => {
                this.topology.nodes.forEach(n => { n.fx = null; n.fy = null; });
            }, 1000);
            
        } else {
            // Force layout - release all fixed positions
            this.topology.nodes.forEach(n => { n.fx = null; n.fy = null; });
            this.simulation.alpha(1).restart();
        }
    }
    
    async discoverNetwork() {
        this.showToast('Starting network discovery...', 'info');
        
        try {
            const result = await this.api('/api/topology/discover', { method: 'POST' });
            this.showToast(`Discovered ${result.devices} devices`, 'success');
            await this.loadData();
        } catch (e) {
            console.error('Discovery error:', e);
            this.showToast('Discovery failed', 'error');
        }
    }
    
    async refreshDevice(deviceId) {
        try {
            await this.api(`/api/devices/${deviceId}/refresh`, { method: 'POST' });
            this.showToast('Device refreshed', 'success');
            await this.loadData();
        } catch (e) {
            this.showToast('Refresh failed', 'error');
        }
    }
    
    async pingDevice(deviceId) {
        try {
            const result = await this.api(`/api/monitoring/devices/${deviceId}`);
            const ping = result.ping;
            
            if (ping.status === 'up') {
                this.showToast(`Device is UP (${ping.latency?.toFixed(1) || '?'}ms)`, 'success');
            } else {
                this.showToast('Device is DOWN', 'error');
            }
        } catch (e) {
            this.showToast('Ping failed', 'error');
        }
    }
    
    async deleteDevice(deviceId) {
        if (!confirm('Are you sure you want to delete this device?')) return;
        
        try {
            await this.api(`/api/devices/${deviceId}`, { method: 'DELETE' });
            this.showToast('Device deleted', 'success');
            closePanel();
            await this.loadData();
        } catch (e) {
            this.showToast('Delete failed', 'error');
        }
    }
    
    editDeviceMetadata(deviceId) {
        const device = this.devices.find(d => d.id === deviceId);
        if (!device) return;
        
        showModal('Edit Device Metadata', `
            <form id="metadata-form">
                <div class="form-group">
                    <label>Name</label>
                    <input type="text" name="name" value="${device.name || ''}">
                </div>
                <div class="form-group">
                    <label>Location</label>
                    <input type="text" name="location" value="">
                </div>
                <div class="form-group">
                    <label>Owner</label>
                    <input type="text" name="owner" value="">
                </div>
                <div class="form-group">
                    <label>Notes</label>
                    <textarea name="notes"></textarea>
                </div>
                <div class="form-group">
                    <label>Tags (comma-separated)</label>
                    <input type="text" name="tags" value="">
                </div>
                <div class="form-group">
                    <label>Color</label>
                    <input type="color" name="color" value="#4CAF50">
                </div>
            </form>
        `, [
            { text: 'Cancel', action: closeModal },
            { text: 'Save', primary: true, action: () => this.saveMetadata(deviceId) }
        ]);
    }
    
    async saveMetadata(deviceId) {
        const form = document.getElementById('metadata-form');
        const formData = new FormData(form);
        
        const data = {
            name: formData.get('name') || null,
            location: formData.get('location') || null,
            owner: formData.get('owner') || null,
            notes: formData.get('notes') || null,
            tags: formData.get('tags') ? formData.get('tags').split(',').map(t => t.trim()) : [],
            color: formData.get('color') || null
        };
        
        try {
            await this.api(`/api/devices/${deviceId}/metadata`, {
                method: 'PUT',
                body: JSON.stringify(data)
            });
            this.showToast('Metadata saved', 'success');
            closeModal();
            await this.loadData();
        } catch (e) {
            this.showToast('Save failed', 'error');
        }
    }
    
    renderDevicesTable() {
        const container = document.getElementById('devices-table');
        
        container.innerHTML = `
            <table>
                <thead>
                    <tr>
                        <th>Status</th>
                        <th>Name/IP</th>
                        <th>MAC</th>
                        <th>Type</th>
                        <th>Vendor</th>
                        <th>Ports</th>
                        <th>Actions</th>
                    </tr>
                </thead>
                <tbody>
                    ${this.devices.map(d => `
                        <tr>
                            <td><span class="status-badge ${d.status}">${d.status}</span></td>
                            <td>
                                <strong>${d.name || d.hostname || d.ip}</strong>
                                ${d.hostname && d.ip !== d.hostname ? `<br><small>${d.ip}</small>` : ''}
                            </td>
                            <td><code>${d.mac || 'N/A'}</code></td>
                            <td>${d.type}</td>
                            <td>${d.vendor || 'Unknown'}</td>
                            <td>${(d.ports || []).slice(0, 5).join(', ') || 'None'}</td>
                            <td>
                                <button class="btn" onclick="app.showDevicePanel(app.devices.find(x => x.id === '${d.id}'))">
                                    View
                                </button>
                            </td>
                        </tr>
                    `).join('')}
                </tbody>
            </table>
        `;
    }
    
    filterDevices(query) {
        const rows = document.querySelectorAll('#devices-table tbody tr');
        const q = query.toLowerCase();
        
        rows.forEach(row => {
            const text = row.textContent.toLowerCase();
            row.style.display = text.includes(q) ? '' : 'none';
        });
    }
    
    showAddDeviceModal() {
        showModal('Add Device', `
            <form id="add-device-form">
                <div class="form-group">
                    <label>IP Address *</label>
                    <input type="text" name="ip_address" required placeholder="192.168.1.100">
                </div>
                <div class="form-group">
                    <label>Hostname</label>
                    <input type="text" name="hostname" placeholder="device.local">
                </div>
                <div class="form-group">
                    <label>MAC Address</label>
                    <input type="text" name="mac_address" placeholder="00:11:22:33:44:55">
                </div>
                <div class="form-group">
                    <label>Device Type</label>
                    <select name="device_type">
                        <option value="unknown">Unknown</option>
                        <option value="router">Router</option>
                        <option value="switch">Switch</option>
                        <option value="server">Server</option>
                        <option value="host">Host</option>
                        <option value="printer">Printer</option>
                        <option value="camera">Camera</option>
                        <option value="iot">IoT</option>
                        <option value="nas">NAS</option>
                    </select>
                </div>
            </form>
        `, [
            { text: 'Cancel', action: closeModal },
            { text: 'Add', primary: true, action: () => this.addDevice() }
        ]);
    }
    
    async addDevice() {
        const form = document.getElementById('add-device-form');
        const formData = new FormData(form);
        
        const data = {
            ip_address: formData.get('ip_address'),
            hostname: formData.get('hostname') || null,
            mac_address: formData.get('mac_address') || null,
            device_type: formData.get('device_type')
        };
        
        try {
            await this.api('/api/devices', {
                method: 'POST',
                body: JSON.stringify(data)
            });
            this.showToast('Device added', 'success');
            closeModal();
            await this.loadData();
        } catch (e) {
            this.showToast('Failed to add device', 'error');
        }
    }
    
    async loadMonitoringData() {
        try {
            const summary = await this.api('/api/monitoring/summary');
            
            // Health gauge
            const healthGauge = document.getElementById('health-gauge');
            healthGauge.innerHTML = `
                <div class="gauge-value" style="color: ${summary.health_score > 80 ? 'var(--success)' : summary.health_score > 50 ? 'var(--warning)' : 'var(--danger)'}">
                    ${summary.health_score.toFixed(0)}%
                </div>
            `;
            
            // Status chart
            const statusChart = document.getElementById('status-chart');
            statusChart.innerHTML = `
                <div class="list">
                    <div class="list-item">
                        <span>Up</span>
                        <span style="color: var(--success)">${summary.devices.up}</span>
                    </div>
                    <div class="list-item">
                        <span>Down</span>
                        <span style="color: var(--danger)">${summary.devices.down}</span>
                    </div>
                    <div class="list-item">
                        <span>Unknown</span>
                        <span style="color: var(--warning)">${summary.devices.unknown}</span>
                    </div>
                </div>
            `;
        } catch (e) {
            console.error('Error loading monitoring data:', e);
        }
    }
    
    async loadTrafficData() {
        try {
            const [summary, topTalkers, protocols] = await Promise.all([
                this.api('/api/traffic/summary'),
                this.api('/api/traffic/top-talkers?limit=10'),
                this.api('/api/traffic/protocols')
            ]);
            
            // Top talkers
            const topTalkersEl = document.getElementById('top-talkers');
            topTalkersEl.innerHTML = `
                <div class="list">
                    ${topTalkers.map(t => `
                        <div class="list-item">
                            <span>${t.ip}</span>
                            <span>${t.connections} conn</span>
                        </div>
                    `).join('') || '<div>No data</div>'}
                </div>
            `;
            
            // Protocol distribution
            const protocolChart = document.getElementById('protocol-chart');
            protocolChart.innerHTML = `
                <div class="list">
                    ${Object.entries(protocols).map(([proto, count]) => `
                        <div class="list-item">
                            <span>${proto}</span>
                            <span>${count}</span>
                        </div>
                    `).join('') || '<div>No data</div>'}
                </div>
            `;
            
            // Interface stats
            const interfaceStats = document.getElementById('interface-stats');
            interfaceStats.innerHTML = `
                <div class="list">
                    ${Object.entries(summary.interfaces || {}).map(([iface, stats]) => `
                        <div class="list-item" style="flex-direction: column; align-items: flex-start;">
                            <strong>${iface}</strong>
                            <small>RX: ${this.formatBytes(stats.rx_bytes)} | TX: ${this.formatBytes(stats.tx_bytes)}</small>
                        </div>
                    `).join('') || '<div>No interfaces</div>'}
                </div>
            `;
        } catch (e) {
            console.error('Error loading traffic data:', e);
        }
    }
    
    formatBytes(bytes) {
        if (bytes === 0) return '0 B';
        const k = 1024;
        const sizes = ['B', 'KB', 'MB', 'GB', 'TB'];
        const i = Math.floor(Math.log(bytes) / Math.log(k));
        return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
    }
    
    async startCapture() {
        const filter = document.getElementById('capture-filter').value;
        
        try {
            await this.api('/api/capture/start', {
                method: 'POST',
                body: JSON.stringify({
                    filter_expr: filter || null,
                    max_packets: 1000,
                    timeout: 30
                })
            });
            
            document.getElementById('start-capture').disabled = true;
            document.getElementById('stop-capture').disabled = false;
            
            this.showToast('Capture started', 'info');
            
            // Poll for results
            this.captureInterval = setInterval(() => this.updateCaptureResults(), 2000);
            
        } catch (e) {
            this.showToast('Failed to start capture', 'error');
        }
    }
    
    async stopCapture() {
        try {
            await this.api('/api/capture/stop', { method: 'POST' });
            
            document.getElementById('start-capture').disabled = false;
            document.getElementById('stop-capture').disabled = true;
            
            if (this.captureInterval) {
                clearInterval(this.captureInterval);
            }
            
            this.showToast('Capture stopped', 'info');
            await this.updateCaptureResults();
            
        } catch (e) {
            this.showToast('Failed to stop capture', 'error');
        }
    }
    
    async updateCaptureResults() {
        try {
            const stats = await this.api('/api/capture/stats');
            const results = document.getElementById('capture-results');
            
            results.innerHTML = `
                <div>Packets: ${stats.total} | Bytes: ${this.formatBytes(stats.total_bytes || 0)}</div>
                <div>Protocols: ${Object.entries(stats.protocols || {}).map(([p, c]) => `${p}: ${c}`).join(', ')}</div>
                <hr>
                <div>Top Sources:</div>
                ${Object.entries(stats.top_sources || {}).slice(0, 5).map(([ip, count]) => `<div>${ip}: ${count}</div>`).join('')}
            `;
        } catch (e) {
            console.error('Error updating capture results:', e);
        }
    }
    
    async loadTasks() {
        try {
            const tasks = await this.api('/api/tasks');
            const container = document.getElementById('tasks-list');
            
            container.innerHTML = tasks.map(task => `
                <div class="task-item">
                    <div class="task-info">
                        <div class="task-name">${task.name}</div>
                        <div class="task-meta">
                            ${task.trigger_type} | ${task.script_type}
                            ${task.device_id ? ' | Device-specific' : ''}
                            ${task.last_run ? ` | Last run: ${new Date(task.last_run).toLocaleString()}` : ''}
                        </div>
                    </div>
                    <div class="task-actions">
                        <button class="btn" onclick="app.runTask('${task.id}')" ${!task.enabled ? 'disabled' : ''}>
                            ▶ Run
                        </button>
                        <button class="btn" onclick="app.editTask('${task.id}')">
                            ✏️ Edit
                        </button>
                        <button class="btn btn-danger" onclick="app.deleteTask('${task.id}')">
                            🗑️
                        </button>
                    </div>
                </div>
            `).join('') || '<div class="text-muted">No tasks configured</div>';
        } catch (e) {
            console.error('Error loading tasks:', e);
        }
    }
    
    showAddTaskModal() {
        showModal('Create Automation Task', `
            <form id="add-task-form">
                <div class="form-group">
                    <label>Name *</label>
                    <input type="text" name="name" required placeholder="My Task">
                </div>
                <div class="form-group">
                    <label>Description</label>
                    <input type="text" name="description" placeholder="What this task does">
                </div>
                <div class="form-group">
                    <label>Trigger Type</label>
                    <select name="trigger_type">
                        <option value="manual">Manual</option>
                        <option value="schedule">Scheduled</option>
                        <option value="event">Event-based</option>
                    </select>
                </div>
                <div class="form-group">
                    <label>Script Type</label>
                    <select name="script_type">
                        <option value="shell">Shell (Bash)</option>
                        <option value="python">Python</option>
                    </select>
                </div>
                <div class="form-group">
                    <label>Script Content *</label>
                    <textarea name="script_content" required placeholder="#!/bin/bash
echo 'Hello World'"></textarea>
                </div>
            </form>
        `, [
            { text: 'Cancel', action: closeModal },
            { text: 'Create', primary: true, action: () => this.createTask() }
        ]);
    }
    
    async createTask() {
        const form = document.getElementById('add-task-form');
        const formData = new FormData(form);
        
        const data = {
            name: formData.get('name'),
            description: formData.get('description') || null,
            trigger_type: formData.get('trigger_type'),
            script_type: formData.get('script_type'),
            script_content: formData.get('script_content')
        };
        
        try {
            await this.api('/api/tasks', {
                method: 'POST',
                body: JSON.stringify(data)
            });
            this.showToast('Task created', 'success');
            closeModal();
            await this.loadTasks();
        } catch (e) {
            this.showToast('Failed to create task', 'error');
        }
    }
    
    async runTask(taskId) {
        try {
            const result = await this.api(`/api/tasks/${taskId}/run`, { method: 'POST' });
            
            if (result.success) {
                this.showToast('Task completed successfully', 'success');
            } else {
                this.showToast(`Task failed: ${result.error || 'Unknown error'}`, 'error');
            }
            
            // Show output
            if (result.stdout || result.stderr) {
                showModal('Task Output', `
                    <pre style="background: var(--darker); padding: 1rem; overflow: auto; max-height: 400px;">
${result.stdout || ''}
${result.stderr ? '\n--- STDERR ---\n' + result.stderr : ''}
                    </pre>
                `, [{ text: 'Close', action: closeModal }]);
            }
            
            await this.loadTasks();
        } catch (e) {
            this.showToast('Failed to run task', 'error');
        }
    }
    
    async deleteTask(taskId) {
        if (!confirm('Are you sure you want to delete this task?')) return;
        
        try {
            await this.api(`/api/tasks/${taskId}`, { method: 'DELETE' });
            this.showToast('Task deleted', 'success');
            await this.loadTasks();
        } catch (e) {
            this.showToast('Failed to delete task', 'error');
        }
    }
    
    showToast(message, type = 'info') {
        const container = document.getElementById('toast-container');
        const toast = document.createElement('div');
        toast.className = `toast ${type}`;
        toast.textContent = message;
        container.appendChild(toast);
        
        setTimeout(() => {
            toast.remove();
        }, 5000);
    }
}

// Modal functions
function showModal(title, content, buttons = []) {
    const modal = document.getElementById('modal');
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = content;
    
    const footer = document.getElementById('modal-footer');
    footer.innerHTML = buttons.map(btn => `
        <button class="btn ${btn.primary ? 'btn-primary' : ''}" onclick="${btn.action.name}()">
            ${btn.text}
        </button>
    `).join('');
    
    // Store button actions globally
    buttons.forEach(btn => {
        window[btn.action.name] = btn.action;
    });
    
    modal.classList.add('open');
}

function closeModal() {
    document.getElementById('modal').classList.remove('open');
}

function closePanel() {
    document.getElementById('device-panel').classList.remove('open');
}

// Initialize app
const app = new NetWatch();
