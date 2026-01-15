#!/bin/bash
# NetWatch Installation Script for Ubuntu/Debian
# Run with: curl -sSL <url>/install.sh | bash
# Or: wget -qO- <url>/install.sh | bash

set -e

echo "=========================================="
echo "  NetWatch Network Monitor Installer"
echo "=========================================="
echo ""

# Colors for output
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# Check if running as root for system dependencies
check_root() {
    if [ "$EUID" -ne 0 ]; then
        echo -e "${YELLOW}Note: Some system dependencies require sudo.${NC}"
        SUDO="sudo"
    else
        SUDO=""
    fi
}

# Install system dependencies
install_system_deps() {
    echo -e "${GREEN}[1/5] Installing system dependencies...${NC}"
    
    if command -v apt-get &> /dev/null; then
        $SUDO apt-get update -qq
        $SUDO apt-get install -y -qq python3 python3-pip python3-venv \
            arp-scan tcpdump snmp net-tools iputils-ping curl
    elif command -v yum &> /dev/null; then
        $SUDO yum install -y python3 python3-pip \
            arp-scan tcpdump net-snmp-utils net-tools iputils curl
    elif command -v dnf &> /dev/null; then
        $SUDO dnf install -y python3 python3-pip \
            arp-scan tcpdump net-snmp-utils net-tools iputils curl
    else
        echo -e "${RED}Unsupported package manager. Please install dependencies manually.${NC}"
        exit 1
    fi
    
    echo -e "${GREEN}✓ System dependencies installed${NC}"
}

# Create installation directory
setup_directory() {
    echo -e "${GREEN}[2/5] Setting up installation directory...${NC}"
    
    INSTALL_DIR="${HOME}/netwatch"
    mkdir -p "$INSTALL_DIR"
    cd "$INSTALL_DIR"
    
    echo -e "${GREEN}✓ Directory created: $INSTALL_DIR${NC}"
}

# Create virtual environment
setup_venv() {
    echo -e "${GREEN}[3/5] Creating Python virtual environment...${NC}"
    
    python3 -m venv venv
    source venv/bin/activate
    pip install --upgrade pip -q
    
    echo -e "${GREEN}✓ Virtual environment created${NC}"
}

# Install NetWatch
install_netwatch() {
    echo -e "${GREEN}[4/5] Installing NetWatch...${NC}"
    
    # Install Python dependencies
    pip install fastapi uvicorn pydantic websockets -q
    
    # Check if we're installing from local source or need to download
    if [ -f "pyproject.toml" ] && [ -d "netwatch" ]; then
        echo "Installing from local source..."
        pip install -e . -q
    else
        echo -e "${YELLOW}Please copy the NetWatch source files to $INSTALL_DIR${NC}"
        echo "Then run: source venv/bin/activate && pip install -e ."
    fi
    
    echo -e "${GREEN}✓ NetWatch installed${NC}"
}

# Create launcher script
create_launcher() {
    echo -e "${GREEN}[5/5] Creating launcher script...${NC}"
    
    cat > "$INSTALL_DIR/start-netwatch.sh" << 'EOF'
#!/bin/bash
cd "$(dirname "$0")"
source venv/bin/activate
exec netwatch "$@"
EOF
    chmod +x "$INSTALL_DIR/start-netwatch.sh"
    
    # Create systemd service file (optional)
    cat > "$INSTALL_DIR/netwatch.service" << EOF
[Unit]
Description=NetWatch Network Monitor
After=network.target

[Service]
Type=simple
User=$USER
WorkingDirectory=$INSTALL_DIR
ExecStart=$INSTALL_DIR/venv/bin/netwatch --host 0.0.0.0 --port 12000
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF
    
    echo -e "${GREEN}✓ Launcher script created${NC}"
}

# Print completion message
print_complete() {
    echo ""
    echo "=========================================="
    echo -e "${GREEN}  NetWatch Installation Complete!${NC}"
    echo "=========================================="
    echo ""
    echo "Installation directory: $INSTALL_DIR"
    echo ""
    echo "To start NetWatch:"
    echo "  cd $INSTALL_DIR"
    echo "  ./start-netwatch.sh"
    echo ""
    echo "Or manually:"
    echo "  cd $INSTALL_DIR"
    echo "  source venv/bin/activate"
    echo "  netwatch --host 0.0.0.0 --port 12000"
    echo ""
    echo "Then open: http://localhost:12000"
    echo ""
    echo "To install as a system service:"
    echo "  sudo cp $INSTALL_DIR/netwatch.service /etc/systemd/system/"
    echo "  sudo systemctl daemon-reload"
    echo "  sudo systemctl enable netwatch"
    echo "  sudo systemctl start netwatch"
    echo ""
    echo -e "${YELLOW}Note: Run with sudo for full network scanning capabilities${NC}"
    echo ""
}

# Main installation
main() {
    check_root
    install_system_deps
    setup_directory
    setup_venv
    install_netwatch
    create_launcher
    print_complete
}

# Run main function
main
