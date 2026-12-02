# SysHealth Monitor

A Python-based system health monitoring tool that collects and displays important system performance metrics.

Monitor CPU, RAM, disk usage, network activity, and top processes with configurable alerts, logging, and JSON report generation.

**Original Author:** Marco Doctor  
**Technology Stack:** Python 3, psutil  
**Tested Platform:** Windows 11

---

## âœ¨ Features

| Feature | Description |
|---|---|
| CPU Monitoring | CPU usage, per-core usage and frequency |
| Memory Monitoring | RAM and swap utilization |
| Disk Monitoring | Disk partitions and usage |
| Network Monitoring | Data sent/received, packets, errors and connections |
| Process Monitoring | Displays top processes by CPU usage |
| Alert System | Configurable CPU, memory and disk thresholds |
| Logging | Saves monitoring information to log files |
| JSON Reports | Generates timestamped JSON reports |
| Watch Mode | Continuously monitors system performance |
| Command-Line Options | Supports custom thresholds and process limits |

---

## ðŸ› ï¸ Technologies Used

- Python 3
- psutil
- JSON
- Logging
- Python Standard Libraries

---

## ðŸš€ Installation and Setup

### 1. Download the Project

Download or clone the project repository.

### 2. Install Dependencies

Open PowerShell inside the project folder and execute:

```powershell
python -m pip install -r requirements.txt
```

### 3. Run the Application

```powershell
python system_health_monitor.py
```

---

## ðŸ“– Available Commands

| Command | Description |
|---|---|
| `python system_health_monitor.py` | Displays a system health report |
| `python system_health_monitor.py --help` | Displays available commands |
| `python system_health_monitor.py --version` | Displays application version |
| `python system_health_monitor.py --watch 30` | Refreshes monitoring every 30 seconds |
| `python system_health_monitor.py --report` | Generates a JSON report |
| `python system_health_monitor.py --top 3` | Displays top 3 processes |
| `python system_health_monitor.py --cpu-threshold 90` | Changes CPU alert threshold |
| `python system_health_monitor.py --mem-threshold 90` | Changes memory alert threshold |
| `python
