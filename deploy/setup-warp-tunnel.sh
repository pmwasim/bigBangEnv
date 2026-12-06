#!/usr/bin/env bash
# Idempotent Zero-Subdomain Cloudflare WARP Private Network + Remote Phone IDE setup for VM 300.
# Publishes ONLY private CIDR (e.g. 192.168.1.111/32) via Cloudflare Zero Trust WARP — ZERO public DNS records.
set -euo pipefail

TUNNEL_NAME="${BIGBANG_WARP_TUNNEL:-bigbang-vm300}"
PRIVATE_CIDR="${BIGBANG_PRIVATE_CIDR:-192.168.1.111/32}"
INSTALL_CODE_SERVER="${BIGBANG_INSTALL_CODE_SERVER:-1}"

if ! command -v cloudflared >/dev/null 2>&1; then
  echo "[*] Installing cloudflared..."
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg | sudo tee /usr/share/keyrings/cloudflare-main.gpg >/dev/null
  echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared bookworm main" | \
    sudo tee /etc/apt/sources.list.d/cloudflared.list >/dev/null
  sudo apt-get update -qq
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq cloudflared
fi

echo "[*] cloudflared version: $(cloudflared --version)"

if [[ -n "${CLOUDFLARE_TUNNEL_TOKEN:-}" ]]; then
  echo "[*] Installing cloudflared service from CLOUDFLARE_TUNNEL_TOKEN..."
  sudo cloudflared service install "${CLOUDFLARE_TUNNEL_TOKEN}" || true
  sudo systemctl enable --now cloudflared
else
  echo "[!] CLOUDFLARE_TUNNEL_TOKEN not set."
  echo "    To configure manually via Cloudflare CLI / Zero Trust:"
  echo "      cloudflared tunnel login"
  echo "      cloudflared tunnel create ${TUNNEL_NAME}"
  echo "      cloudflared tunnel route ip add ${PRIVATE_CIDR} ${TUNNEL_NAME}"
  echo "    Ensure ~/.cloudflared/config.yml sets: warp-routing: { enabled: true }"
fi

if [[ "${INSTALL_CODE_SERVER}" == "1" ]] && ! command -v code-server >/dev/null 2>&1; then
  echo "[*] Installing code-server (bound to local/private interface on :8443)..."
  curl -fsSL https://code-server.dev/install.sh | sh
  sudo systemctl enable --now "code-server@${USER}"
  echo "[*] Configure ~/.config/code-server/config.yaml to bind-addr: 0.0.0.0:8443 (reachable ONLY over WARP/LAN)."
fi

echo "[✓] Zero-subdomain WARP private setup script finished."
