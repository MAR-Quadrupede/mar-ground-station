#!/usr/bin/env bash
# ==============================================================================
# M.A.R. — Ground Station Setup Script for DietPi (Raspberry Pi 3 / 4)
# Configures:
#   1. System packages & Python virtualenv
#   2. Hardware interfaces (SPI and Serial UART enabled)
#   3. Wi-Fi Access Point (SSID: MAR-GROUND-STATION, IP: 192.168.42.1)
#   4. systemd service for automatic launch on boot
# ==============================================================================

set -euo pipefail

echo "=========================================================="
echo "  M.A.R. Ground Station — Provisioning DietPi Node"
echo "=========================================================="

if [ "$(id -u)" -ne 0 ]; then
    echo "❌ Errore: Questo script deve essere eseguito come root (sudo ./setup_dietpi.sh)"
    exit 1
fi

INSTALL_DIR="/opt/mar-ground-station"

WPA_PASSPHRASE="${1:-mar_field_access}"

echo "📦 [1/6] Installazione pacchetti di sistema..."
apt-get update
apt-get install -y --no-install-recommends \
    python3 \
    python3-venv \
    python3-pip \
    python3-dev \
    git \
    hostapd \
    dnsmasq \
    iptables \
    wireless-tools \
    iw

echo "🔧 [2/6] Configurazione Hardware (SPI & UART)..."
# Enable SPI & Serial UART in /boot/config.txt if not already active
CONFIG_TXT="/boot/config.txt"
[ ! -f "$CONFIG_TXT" ] && CONFIG_TXT="/boot/firmware/config.txt"

if [ -f "$CONFIG_TXT" ]; then
    grep -q "^dtparam=spi=on" "$CONFIG_TXT" || echo "dtparam=spi=on" >> "$CONFIG_TXT"
    grep -q "^enable_uart=1" "$CONFIG_TXT" || echo "enable_uart=1" >> "$CONFIG_TXT"
    # Ensure serial console is disabled so /dev/ttyS0 is free for LoRa HAT
    sed -i 's/console=serial0,[0-9]* //g' /boot/cmdline.txt 2>/dev/null || true
    sed -i 's/console=serial0,[0-9]* //g' /boot/firmware/cmdline.txt 2>/dev/null || true
    systemctl disable --now serial-getty@ttyS0.service serial-getty@serial0.service serial-getty@ttyAMA0.service 2>/dev/null || true
    systemctl mask serial-getty@ttyS0.service serial-getty@serial0.service 2>/dev/null || true
    echo "✓ SPI e UART abilitati in $CONFIG_TXT"
fi

echo "📁 [3/6] Preparazione directory applicazione in $INSTALL_DIR..."
mkdir -p "$INSTALL_DIR"
if [ "$(pwd -P)" != "$(cd "$INSTALL_DIR" && pwd -P)" ]; then
    cp -r . "$INSTALL_DIR/"
fi

echo "🐍 [4/6] Creazione virtualenv Python e installazione dipendenze..."
python3 -m venv "$INSTALL_DIR/venv"
"$INSTALL_DIR/venv/bin/pip" install --upgrade pip
"$INSTALL_DIR/venv/bin/pip" install -r "$INSTALL_DIR/requirements.txt"
# Try installing spidev and RPi.GPIO on real Raspberry Pi hardware
"$INSTALL_DIR/venv/bin/pip" install spidev RPi.GPIO 2>/dev/null || true

echo "📡 [5/6] Configurazione Hotspot Wi-Fi Field AP (192.168.42.1)..."
systemctl unmask hostapd 2>/dev/null || true
cp "$INSTALL_DIR/systemd/hostapd-dietpi.conf" /etc/hostapd/hostapd.conf
sed -i 's|#DAEMON_CONF=""|DAEMON_CONF="/etc/hostapd/hostapd.conf"|' /etc/default/hostapd 2>/dev/null || true

# Remove conflicting DietPi DHCP wlan0.conf and configure static AP on wlan0
rm -f /etc/network/interfaces.d/wlan0.conf
cat << 'EOF' > /etc/network/interfaces.d/wlan0-ap
auto wlan0
iface wlan0 inet static
    address 192.168.42.1
    netmask 255.255.255.0
EOF

ifdown wlan0 2>/dev/null || true
ip link set wlan0 up 2>/dev/null || true
ifup wlan0 2>/dev/null || ip addr replace 192.168.42.1/24 dev wlan0 || true

cp "$INSTALL_DIR/systemd/dnsmasq-dietpi.conf" /etc/dnsmasq.d/mar-ap.conf

sed -i "s|^wpa_passphrase=.*|wpa_passphrase=${WPA_PASSPHRASE}|" /etc/hostapd/hostapd.conf

systemctl enable hostapd dnsmasq 2>/dev/null || true
systemctl restart hostapd || true
systemctl restart dnsmasq || true

echo "⚙️ [6/6] Installazione servizio systemd mar-ground-station..."
cp "$INSTALL_DIR/systemd/mar-ground-station.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable mar-ground-station.service
systemctl restart mar-ground-station.service

echo ""
echo "=========================================================="
echo "  ✅ M.A.R. Ground Station Installata e Attiva con Successo!"
echo "  SSID Wi-Fi:   MAR-GROUND-STATION [WPA: ${WPA_PASSPHRASE}]"
echo "  Cockpit Web:  http://192.168.42.1:8000"
echo "  WebSocket:    ws://192.168.42.1:8765"
echo "=========================================================="
