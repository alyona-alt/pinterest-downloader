# Pinterest Batch Downloader

![Python](https://img.shields.io/badge/Python-3.10+-blue) ![Selenium](https://img.shields.io/badge/Selenium-Automation-green) ![Requests](https://img.shields.io/badge/Requests-Image%20Download-lightgrey) ![License](https://img.shields.io/badge/License-MIT-lightgrey)

> Download high-quality Pinterest images from multiple boards automatically.

---

## ✨ Overview
This script automates image collection from Pinterest boards or collections.  
It reads URLs from `links.txt`, logs into Pinterest once (optional), scrolls each page to load all pins, extracts high-resolution image links, and downloads them into organized folders inside `./output/`.

---

## 🧩 Key Features
- 🧠 **Smart login flow** (optional) via Selenium  
- 🔍 **Automatic scrolling** until content ends or limit reached  
- 🖼️ **Extracts original-size** (`/originals/`) image versions  
- 🧾 **Batch mode** — all links from `links.txt` processed in one run  
- 📁 **Structured saving** under `output/<board-subpath>/`  
- 💾 **Resumable** — skips files already downloaded  
- 🧱 **Debug snapshots** (HTML + PNG) for troubleshooting login or loading issues

---

## ⚙️ Configuration
Edit these variables at the top of `pinterest_batch_downloader.py`:
```python
EMAIL = "your_email@example.com"   # Optional
PASSWORD = "your_password"
LIMIT = 180                        # 0 = no limit
HEADLESS = True                    # Run browser in background
MAX_SCROLLS = 220
STAGNATION_STOP = 10
