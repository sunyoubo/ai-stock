"""Install the MCP systemd unit and HTTPS location on the known Linux deployment.

Run with sudo after installing the isolated venv and provisioning a valid certificate.
Never prints credentials; preserves existing config and backs up the changed Nginx file.
"""
import argparse
from datetime import datetime
import os
from pathlib import Path
import pwd
import secrets
import shutil
import subprocess


def run(*args):
    subprocess.run(args, check=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["service", "https"], required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        parser.error("requires sudo")
    root = Path("/home/agentuser/ai-stock")
    account = pwd.getpwnam("agentuser")
    if Path(__file__).resolve().parents[1] != root:
        parser.error("deployment target mismatch")
    if args.stage == "service":
        config_dir = Path("/home/agentuser/.config/ai-stock")
        config_dir.mkdir(parents=True, exist_ok=True)
        os.chown(config_dir, account.pw_uid, account.pw_gid)
        config_dir.chmod(0o700)
        config = config_dir / "mcp.env"
        if not config.exists():
            fd = os.open(config, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write("MCP_API_KEY=" + secrets.token_hex(32) + "\n"
                    "MCP_HOST=127.0.0.1\nMCP_PORT=8001\n"
                    "MCP_ALLOWED_HOSTS=localhost,127.0.0.1,[::1],predictor.im\n"
                    "MCP_NEWS_ENABLED=true\nSQL_ECHO=false\n")
            os.chown(config, account.pw_uid, account.pw_gid)
        config.chmod(0o600)
        unit = Path("/etc/systemd/system/ai-stock-mcp.service")
        source = """[Unit]
Description=AI Stock read-only MCP server
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=agentuser
Group=agentuser
WorkingDirectory=/home/agentuser/ai-stock
EnvironmentFile=/home/agentuser/.config/ai-stock/mcp.env
Environment=PYTHONUNBUFFERED=1
ExecStart=/home/agentuser/ai-stock-mcp-venv/bin/python -m app.mcp_server --transport streamable-http
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=read-only

[Install]
WantedBy=multi-user.target
"""
        if unit.exists() and unit.read_text() != source:
            raise RuntimeError("existing differing MCP unit: inspect before replacing")
        unit.write_text(source)
        unit.chmod(0o644)
        run("systemctl", "daemon-reload")
        run("systemctl", "enable", "--now", "ai-stock-mcp.service")
        print("MCP_SERVICE_INSTALLED KEY_FILE=/home/agentuser/.config/ai-stock/mcp.env")
    else:
        cert = Path("/etc/letsencrypt/live/predictor.im/fullchain.pem")
        key = cert.with_name("privkey.pem")
        if not cert.exists() or not key.exists():
            raise RuntimeError("verified predictor.im certificate required")
        run("openssl", "x509", "-in", str(cert), "-noout", "-checkhost", "predictor.im")
        target = Path("/etc/nginx/sites-available/predictor.im")
        original = target.read_text()
        marker = "# ai-stock-mcp managed HTTPS"
        if marker in original:
            print("MCP_HTTPS_ALREADY_CONFIGURED")
            return
        if "listen 443" in original or "location = /mcp" in original:
            raise RuntimeError("existing HTTPS/MCP configuration: inspect before editing")
        assert "server_name predictor.im www.predictor.im;" in original
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = Path("/var/backups/ai-stock-mcp")
        backup.mkdir(mode=0o700, exist_ok=True)
        backup.chmod(0o700)
        saved = backup / f"predictor.im.{stamp}.conf"
        shutil.copy2(target, saved)
        addition = """
    # ai-stock-mcp managed HTTPS
    listen 443 ssl;
    ssl_certificate /etc/letsencrypt/live/predictor.im/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/predictor.im/privkey.pem;
    location = /mcp {
        if ($scheme != https) { return 426; }
        proxy_pass http://127.0.0.1:8001;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header Authorization $http_authorization;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;
        proxy_read_timeout 180s;
        client_max_body_size 16k;
    }
"""
        updated = original.replace("server_name predictor.im www.predictor.im;",
                                   "server_name predictor.im www.predictor.im;" + addition, 1)
        target.write_text(updated)
        try:
            run("nginx", "-t")
        except subprocess.CalledProcessError:
            target.write_text(original)
            raise
        run("systemctl", "reload", "nginx")
        print("MCP_HTTPS_CONFIGURED BACKUP=" + str(saved))


if __name__ == "__main__":
    main()
