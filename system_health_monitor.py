#!/usr/bin/env python3
"""
=============================================================================
  SysHealth Monitor — Python System Health Monitoring Tool
  Author  : Marco (IT Support Engineer)
  Version : 1.0.0
  License : MIT
  Repo    : https://github.com/YOUR_USERNAME/syshealth-monitor
=============================================================================

  Cross-platform system health monitoring with:
  - CPU / Memory / Disk / Network stats
  - Top process tracking
  - Alert thresholds with colored CLI output
  - JSON + text log output
  - Email alerts (optional)
  - Cron-job and continuous-watch modes

Usage:
  python system_health_monitor.py              # Single snapshot
  python system_health_monitor.py --watch 30  # Loop every 30 seconds
  python system_health_monitor.py --report     # Save JSON report
  python system_health_monitor.py --help       # All options
"""

import argparse
import datetime
import json
import logging
import os
import platform
import smtplib
import socket
import sys
import time
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

try:
    import psutil
except ImportError:
    print("[ERROR] psutil is not installed. Run: pip install psutil")
    sys.exit(1)

# ─────────────────────────────────────────────────────────────────────────────
# CONFIGURATION  —  Edit this section to match your environment
# ─────────────────────────────────────────────────────────────────────────────
CONFIG = {
    # Alert thresholds (percent)
    "thresholds": {
        "cpu":    85,   # CPU usage %
        "memory": 80,   # RAM usage %
        "disk":   90,   # Disk usage %
        "swap":   60,   # Swap usage %
    },

    # Services to check (systemd/launchd names on Linux/macOS; display names on Windows)
    "services": [
        # "nginx", "ssh", "postgresql", "mysql", "docker",
    ],

    # Logging
    "log_dir":  "logs",          # Directory for log files
    "log_file": "syshealth.log", # Log file name

    # Email alerts (set enabled=True and fill in details)
    "email": {
        "enabled":   False,
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "username":  "your@gmail.com",
        "password":  "your_app_password",   # Use an App Password, not your real password
        "from_addr": "your@gmail.com",
        "to_addr":   "admin@yourdomain.com",
    },

    # Top N processes to display
    "top_processes": 5,
}

# ─────────────────────────────────────────────────────────────────────────────
# ANSI COLOR HELPERS
# ─────────────────────────────────────────────────────────────────────────────
def _supports_color() -> bool:
    """Return True when the terminal supports ANSI color codes."""
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleMode(kernel32.GetStdHandle(-11), 7)
            return True
        except Exception:
            return False
    return hasattr(sys.stdout, "isatty") and sys.stdout.isatty()


USE_COLOR = _supports_color()

COLORS = {
    "reset":  "\033[0m",
    "bold":   "\033[1m",
    "green":  "\033[92m",
    "yellow": "\033[93m",
    "red":    "\033[91m",
    "cyan":   "\033[96m",
    "white":  "\033[97m",
    "grey":   "\033[90m",
}


def c(text: str, color: str) -> str:
    """Wrap *text* in an ANSI color code if the terminal supports it."""
    if not USE_COLOR:
        return text
    return f"{COLORS.get(color, '')}{text}{COLORS['reset']}"


def status_color(value: float, warn: float, crit: float) -> str:
    """Return 'green', 'yellow', or 'red' based on thresholds."""
    if value >= crit:
        return "red"
    if value >= warn:
        return "yellow"
    return "green"


# ─────────────────────────────────────────────────────────────────────────────
# LOGGING SETUP
# ─────────────────────────────────────────────────────────────────────────────
def setup_logging(log_dir: str, log_file: str) -> logging.Logger:
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    log_path = os.path.join(log_dir, log_file)
    logger = logging.getLogger("syshealth")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        fh = logging.FileHandler(log_path, encoding="utf-8")
        fh.setFormatter(logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S"
        ))
        logger.addHandler(fh)
    return logger


# ─────────────────────────────────────────────────────────────────────────────
# DATA COLLECTORS
# ─────────────────────────────────────────────────────────────────────────────
def get_system_info() -> dict:
    """Collect basic OS / host information."""
    boot_time = datetime.datetime.fromtimestamp(psutil.boot_time())
    uptime_sec = (datetime.datetime.now() - boot_time).total_seconds()
    days, rem = divmod(int(uptime_sec), 86400)
    hours, rem = divmod(rem, 3600)
    minutes, seconds = divmod(rem, 60)

    return {
        "hostname":    socket.gethostname(),
        "platform":    platform.system(),
        "release":     platform.release(),
        "architecture": platform.machine(),
        "python":      platform.python_version(),
        "boot_time":   boot_time.strftime("%Y-%m-%d %H:%M:%S"),
        "uptime":      f"{days}d {hours}h {minutes}m {seconds}s",
    }


def get_cpu_stats() -> dict:
    """Collect CPU utilisation and frequency metrics."""
    # First call returns 0; second call (interval=1) gives a real reading.
    psutil.cpu_percent(interval=None)
    time.sleep(0.2)
    per_core = psutil.cpu_percent(percpu=True, interval=1)
    total    = psutil.cpu_percent(interval=None)

    freq = psutil.cpu_freq()
    load = psutil.getloadavg() if hasattr(psutil, "getloadavg") else (0, 0, 0)

    return {
        "total_percent":    round(total, 1),
        "per_core_percent": [round(p, 1) for p in per_core],
        "physical_cores":   psutil.cpu_count(logical=False) or 0,
        "logical_cores":    psutil.cpu_count(logical=True)  or 0,
        "freq_current_mhz": round(freq.current, 1) if freq else None,
        "freq_max_mhz":     round(freq.max, 1)     if freq else None,
        "load_avg_1m":      round(load[0], 2),
        "load_avg_5m":      round(load[1], 2),
        "load_avg_15m":     round(load[2], 2),
    }


def get_memory_stats() -> dict:
    """Collect RAM and swap memory metrics."""
    vm   = psutil.virtual_memory()
    swap = psutil.swap_memory()
    gb   = 1024 ** 3

    return {
        "ram": {
            "total_gb":     round(vm.total   / gb, 2),
            "used_gb":      round(vm.used    / gb, 2),
            "available_gb": round(vm.available / gb, 2),
            "percent":      vm.percent,
        },
        "swap": {
            "total_gb": round(swap.total / gb, 2),
            "used_gb":  round(swap.used  / gb, 2),
            "percent":  swap.percent,
        },
    }


def get_disk_stats() -> list:
    """Collect disk usage for each mounted partition."""
    partitions = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            gb    = 1024 ** 3
            partitions.append({
                "device":     part.device,
                "mountpoint": part.mountpoint,
                "fstype":     part.fstype,
                "total_gb":   round(usage.total / gb, 2),
                "used_gb":    round(usage.used  / gb, 2),
                "free_gb":    round(usage.free  / gb, 2),
                "percent":    usage.percent,
            })
        except PermissionError:
            continue
    return partitions


def get_network_stats() -> dict:
    """Collect network I/O counters and active connections."""
    io = psutil.net_io_counters()
    mb = 1024 ** 2
    connections = len(psutil.net_connections(kind="inet"))

    return {
        "bytes_sent_mb":    round(io.bytes_sent  / mb, 2),
        "bytes_recv_mb":    round(io.bytes_recv  / mb, 2),
        "packets_sent":     io.packets_sent,
        "packets_recv":     io.packets_recv,
        "errors_in":        io.errin,
        "errors_out":       io.errout,
        "active_connections": connections,
    }


def get_top_processes(n: int = 5) -> list:
    """Return the top N processes sorted by CPU % then RAM %."""
    procs = []
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status"]):
        try:
            procs.append(proc.info)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    # Second cpu_percent pass to get real values (first is always 0)
    time.sleep(0.1)
    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "status"]):
        try:
            for p in procs:
                if p["pid"] == proc.info["pid"]:
                    p["cpu_percent"]    = round(proc.info["cpu_percent"] or 0, 1)
                    p["memory_percent"] = round(proc.info["memory_percent"] or 0, 2)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue

    return sorted(procs, key=lambda x: x.get("cpu_percent", 0), reverse=True)[:n]


def check_services(service_names: list) -> list:
    """Check whether named system services are running."""
    results = []
    for name in service_names:
        status = "unknown"
        try:
            if platform.system() == "Windows":
                svc = psutil.win_service_get(name)
                status = svc.status()
            else:
                # Linux / macOS — use systemctl / launchctl via subprocess
                import subprocess
                ret = subprocess.run(
                    ["systemctl", "is-active", "--quiet", name],
                    timeout=5, capture_output=True
                )
                status = "running" if ret.returncode == 0 else "stopped"
        except Exception as exc:
            status = f"error: {exc}"
        results.append({"service": name, "status": status})
    return results


# ─────────────────────────────────────────────────────────────────────────────
# ALERTS
# ─────────────────────────────────────────────────────────────────────────────
def evaluate_alerts(cpu: dict, mem: dict, disks: list, cfg: dict) -> list:
    """Compare metrics against thresholds and return a list of alert messages."""
    alerts = []
    thr    = cfg["thresholds"]

    if cpu["total_percent"] >= thr["cpu"]:
        alerts.append(f"HIGH CPU: {cpu['total_percent']}% (threshold {thr['cpu']}%)")

    if mem["ram"]["percent"] >= thr["memory"]:
        alerts.append(f"HIGH MEMORY: {mem['ram']['percent']}% (threshold {thr['memory']}%)")

    if mem["swap"]["percent"] >= thr["swap"] and mem["swap"]["total_gb"] > 0:
        alerts.append(f"HIGH SWAP: {mem['swap']['percent']}% (threshold {thr['swap']}%)")

    for disk in disks:
        if disk["percent"] >= thr["disk"]:
            alerts.append(
                f"HIGH DISK ({disk['mountpoint']}): {disk['percent']}% "
                f"(threshold {thr['disk']}%)"
            )

    return alerts


def send_email_alert(alerts: list, cfg: dict, hostname: str):
    """Send an email alert if email notifications are enabled."""
    email_cfg = cfg["email"]
    if not email_cfg["enabled"] or not alerts:
        return

    body = "\n".join([
        f"SysHealth Alert — {hostname}",
        f"Time: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
        "⚠  The following thresholds were breached:",
        *[f"  • {a}" for a in alerts],
        "",
        "Please investigate immediately.",
    ])

    msg = MIMEMultipart()
    msg["From"]    = email_cfg["from_addr"]
    msg["To"]      = email_cfg["to_addr"]
    msg["Subject"] = f"[SysHealth ALERT] {hostname} — {len(alerts)} issue(s) detected"
    msg.attach(MIMEText(body, "plain"))

    try:
        with smtplib.SMTP(email_cfg["smtp_host"], email_cfg["smtp_port"]) as server:
            server.starttls()
            server.login(email_cfg["username"], email_cfg["password"])
            server.send_message(msg)
        print(c("  ✔ Email alert sent.", "green"))
    except Exception as exc:
        print(c(f"  ✘ Email alert failed: {exc}", "red"))


# ─────────────────────────────────────────────────────────────────────────────
# DISPLAY
# ─────────────────────────────────────────────────────────────────────────────
def bar(percent: float, width: int = 30, color: str = "green") -> str:
    """Render a colorful ASCII progress bar."""
    filled = int(width * percent / 100)
    bar_str = "█" * filled + "░" * (width - filled)
    return c(f"[{bar_str}]", color) + f" {percent:5.1f}%"


def print_report(sys_info: dict, cpu: dict, mem: dict, disks: list,
                 net: dict, procs: list, services: list, alerts: list):
    """Pretty-print the full system health report to the terminal."""
    now  = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    thr  = CONFIG["thresholds"]
    sep  = c("─" * 66, "grey")

    print()
    print(c("╔══════════════════════════════════════════════════════════════════╗", "cyan"))
    print(c("║          SysHealth Monitor  ·  System Health Report             ║", "cyan"))
    print(c("╚══════════════════════════════════════════════════════════════════╝", "cyan"))
    print(f"  {c('Host:', 'grey')} {c(sys_info['hostname'], 'white')}   "
          f"{c('OS:', 'grey')} {sys_info['platform']} {sys_info['release']}   "
          f"{c('Arch:', 'grey')} {sys_info['architecture']}")
    print(f"  {c('Boot:', 'grey')} {sys_info['boot_time']}   "
          f"{c('Uptime:', 'grey')} {sys_info['uptime']}")
    print(f"  {c('Snapshot:', 'grey')} {now}")
    print(sep)

    # ── CPU ──────────────────────────────────────────────────────────────────
    cpu_col = status_color(cpu["total_percent"], thr["cpu"] * 0.7, thr["cpu"])
    print(c("  CPU", "bold"))
    print(f"    Total:    {bar(cpu['total_percent'], color=cpu_col)}")
    print(f"    Cores:    {cpu['physical_cores']} physical / "
          f"{cpu['logical_cores']} logical")
    if cpu["freq_current_mhz"]:
        print(f"    Freq:     {cpu['freq_current_mhz']} MHz  "
              f"(max {cpu['freq_max_mhz']} MHz)")
    print(f"    Load avg: {cpu['load_avg_1m']} (1m)  "
          f"{cpu['load_avg_5m']} (5m)  "
          f"{cpu['load_avg_15m']} (15m)")

    per_core_str = "  ".join(
        c(f"C{i}:{p}%", status_color(p, 70, 90))
        for i, p in enumerate(cpu["per_core_percent"])
    )
    print(f"    Per-core: {per_core_str}")
    print(sep)

    # ── MEMORY ───────────────────────────────────────────────────────────────
    ram  = mem["ram"]
    swap = mem["swap"]
    ram_col  = status_color(ram["percent"],  thr["memory"] * 0.75, thr["memory"])
    swap_col = status_color(swap["percent"], thr["swap"]   * 0.75, thr["swap"])
    print(c("  MEMORY", "bold"))
    print(f"    RAM:  {bar(ram['percent'], color=ram_col)}"
          f"   {ram['used_gb']} / {ram['total_gb']} GB")
    if swap["total_gb"] > 0:
        print(f"    Swap: {bar(swap['percent'], color=swap_col)}"
              f"   {swap['used_gb']} / {swap['total_gb']} GB")
    else:
        print(f"    Swap: {c('No swap configured', 'grey')}")
    print(sep)

    # ── DISK ─────────────────────────────────────────────────────────────────
    print(c("  DISK PARTITIONS", "bold"))
    for disk in disks:
        disk_col = status_color(disk["percent"], thr["disk"] * 0.8, thr["disk"])
        print(f"    {disk['mountpoint']:<14} {bar(disk['percent'], color=disk_col)}"
              f"   {disk['used_gb']} / {disk['total_gb']} GB  [{disk['fstype']}]")
    print(sep)

    # ── NETWORK ──────────────────────────────────────────────────────────────
    print(c("  NETWORK", "bold"))
    print(f"    Sent:        {net['bytes_sent_mb']:>10.2f} MB")
    print(f"    Received:    {net['bytes_recv_mb']:>10.2f} MB")
    print(f"    Packets out: {net['packets_sent']:>10,}")
    print(f"    Packets in:  {net['packets_recv']:>10,}")
    err_color = "red" if (net["errors_in"] + net["errors_out"]) > 0 else "green"
    print(f"    Errors:      {c(str(net['errors_in'] + net['errors_out']), err_color):>10}")
    print(f"    Connections: {net['active_connections']:>10}")
    print(sep)

    # ── TOP PROCESSES ─────────────────────────────────────────────────────────
    print(c(f"  TOP {len(procs)} PROCESSES  (by CPU)", "bold"))
    print(f"    {'PID':>7}  {'NAME':<22}  {'CPU%':>6}  {'MEM%':>6}  {'STATUS'}")
    for p in procs:
        cpu_p = p.get("cpu_percent", 0) or 0
        mem_p = p.get("memory_percent", 0) or 0
        cpu_c = status_color(cpu_p, 30, 70)
        print(f"    {p['pid']:>7}  {(p['name'] or '?')[:22]:<22}  "
              f"{c(f'{cpu_p:>5.1f}', cpu_c)}%  {mem_p:>5.2f}%  {p.get('status','?')}")
    print(sep)

    # ── SERVICES ──────────────────────────────────────────────────────────────
    if services:
        print(c("  SERVICES", "bold"))
        for svc in services:
            ok  = svc["status"] == "running"
            col = "green" if ok else "red"
            sym = "✔" if ok else "✘"
            print(f"    {c(sym, col)} {svc['service']:<25} {c(svc['status'], col)}")
        print(sep)

    # ── ALERTS ────────────────────────────────────────────────────────────────
    if alerts:
        print(c("  ⚠  ALERTS", "red"))
        for alert in alerts:
            print(c(f"    • {alert}", "red"))
    else:
        print(c("  ✔  All metrics within normal thresholds.", "green"))

    print()


# ─────────────────────────────────────────────────────────────────────────────
# REPORT SERIALISATION
# ─────────────────────────────────────────────────────────────────────────────
def save_json_report(data: dict, log_dir: str):
    """Write a timestamped JSON snapshot to disk."""
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    ts       = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = os.path.join(log_dir, f"report_{ts}.json")
    with open(filename, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, default=str)
    print(c(f"  ✔ JSON report saved: {filename}", "cyan"))
    return filename


# ─────────────────────────────────────────────────────────────────────────────
# MAIN COLLECTION + OUTPUT PIPELINE
# ─────────────────────────────────────────────────────────────────────────────
def collect_and_display(cfg: dict, logger: logging.Logger,
                        save_report: bool = False) -> dict:
    """Run all collectors, display, log, and optionally alert."""
    sys_info = get_system_info()
    cpu      = get_cpu_stats()
    mem      = get_memory_stats()
    disks    = get_disk_stats()
    net      = get_network_stats()
    procs    = get_top_processes(cfg["top_processes"])
    services = check_services(cfg["services"])
    alerts   = evaluate_alerts(cpu, mem, disks, cfg)

    print_report(sys_info, cpu, mem, disks, net, procs, services, alerts)

    # Log summary
    logger.info(
        "SNAPSHOT host=%s cpu=%.1f%% ram=%.1f%% alerts=%d",
        sys_info["hostname"], cpu["total_percent"], mem["ram"]["percent"], len(alerts)
    )
    for alert in alerts:
        logger.warning("ALERT: %s", alert)

    # Assemble full data dict
    snapshot = {
        "timestamp": datetime.datetime.now().isoformat(),
        "system":    sys_info,
        "cpu":       cpu,
        "memory":    mem,
        "disks":     disks,
        "network":   net,
        "processes": procs,
        "services":  services,
        "alerts":    alerts,
    }

    if save_report:
        save_json_report(snapshot, cfg["log_dir"])

    if alerts and cfg["email"]["enabled"]:
        send_email_alert(alerts, cfg, sys_info["hostname"])

    return snapshot


# ─────────────────────────────────────────────────────────────────────────────
# CLI ENTRY POINT
# ─────────────────────────────────────────────────────────────────────────────
def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="syshealth",
        description="SysHealth Monitor — Python system health monitoring tool",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python system_health_monitor.py                   # One-time snapshot
  python system_health_monitor.py --watch 60        # Refresh every 60 s
  python system_health_monitor.py --report          # Save JSON snapshot
  python system_health_monitor.py --watch 30 --report  # Loop + save each run

Cron job (every 15 minutes):
  */15 * * * * /usr/bin/python3 /opt/syshealth/system_health_monitor.py --report >> /var/log/syshealth.log 2>&1
        """
    )
    parser.add_argument(
        "--watch", "-w", type=int, metavar="SECONDS",
        help="Run continuously, refreshing every N seconds"
    )
    parser.add_argument(
        "--report", "-r", action="store_true",
        help="Save a JSON report for each run"
    )
    parser.add_argument(
        "--log-dir", default=CONFIG["log_dir"],
        help=f"Directory for logs (default: {CONFIG['log_dir']})"
    )
    parser.add_argument(
        "--cpu-threshold", type=int, default=CONFIG["thresholds"]["cpu"],
        help=f"CPU alert threshold %% (default: {CONFIG['thresholds']['cpu']})"
    )
    parser.add_argument(
        "--mem-threshold", type=int, default=CONFIG["thresholds"]["memory"],
        help=f"Memory alert threshold %% (default: {CONFIG['thresholds']['memory']})"
    )
    parser.add_argument(
        "--disk-threshold", type=int, default=CONFIG["thresholds"]["disk"],
        help=f"Disk alert threshold %% (default: {CONFIG['thresholds']['disk']})"
    )
    parser.add_argument(
        "--top", type=int, default=CONFIG["top_processes"],
        help=f"Number of top processes to show (default: {CONFIG['top_processes']})"
    )
    parser.add_argument(
        "--version", "-v", action="version", version="SysHealth Monitor 1.0.0"
    )
    return parser.parse_args()


def main():
    args = parse_args()

    # Override config with CLI args
    CONFIG["log_dir"] = args.log_dir
    CONFIG["thresholds"]["cpu"]    = args.cpu_threshold
    CONFIG["thresholds"]["memory"] = args.mem_threshold
    CONFIG["thresholds"]["disk"]   = args.disk_threshold
    CONFIG["top_processes"]        = args.top

    logger = setup_logging(CONFIG["log_dir"], CONFIG["log_file"])
    logger.info("SysHealth Monitor started (pid=%d)", os.getpid())

    if args.watch:
        print(c(f"\n  Watching system — refresh every {args.watch}s  "
                f"(Ctrl+C to stop)\n", "cyan"))
        try:
            while True:
                collect_and_display(CONFIG, logger, save_report=args.report)
                time.sleep(args.watch)
        except KeyboardInterrupt:
            print(c("\n  Monitor stopped by user.\n", "yellow"))
    else:
        collect_and_display(CONFIG, logger, save_report=args.report)


if __name__ == "__main__":
    main()
