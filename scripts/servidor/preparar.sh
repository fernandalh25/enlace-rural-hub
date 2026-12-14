#!/usr/bin/env bash
# Prepara un servidor Ubuntu 24.04 nuevo (Lightsail). Se ejecuta una vez, como root:
#   sudo bash scripts/servidor/preparar.sh
set -euo pipefail

# Memoria de intercambio: la compilación del frontend necesita más de 2 GB a ratos.
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi

export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl ufw unattended-upgrades fail2ban

# Docker oficial.
if ! command -v docker >/dev/null; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
usermod -aG docker ubuntu

# Actualizaciones de seguridad automáticas.
dpkg-reconfigure -f noninteractive unattended-upgrades

# SSH solo con llave.
sed -i 's/^#\?PasswordAuthentication .*/PasswordAuthentication no/' /etc/ssh/sshd_config
systemctl reload ssh

# Firewall: solo SSH y web (Lightsail tiene además su propio firewall).
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp
ufw allow 80/tcp
ufw allow 443
ufw --force enable

# Fail2ban bloquea IPs que intentan adivinar el acceso SSH.
systemctl enable --now fail2ban

echo "Servidor listo. Cierra la sesión SSH y vuelve a entrar para usar docker sin sudo."
