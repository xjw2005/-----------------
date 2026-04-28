# JD Milk Powder Reviews RPA

Python + Playwright script for the certification case: search JD for milk powder, sort by sales, open the top 2 product pages, collect product title/link and the first 10 reviews, then save the result to `result.json`.

## Files

- `jd_milk_reviews.py`: main RPA script
- `requirements.txt`: Python dependency list
- `result.json`: output file
- `.gitignore`: excludes cache and temporary files

## Install

```bash
pip install -r requirements.txt
python -m playwright install chromium
```

## Important: use local browser data

To reduce login and anti-bot blocking, this script uses Playwright `launch_persistent_context` instead of a fresh browser context.

On Windows it uses Google Chrome by default:

- executable: `C:\Program Files\Google\Chrome\Application\chrome.exe`
- CDP user data: `chrome-cdp-profile` under this project folder

Start Chrome with CDP first:

```bat
start_chrome_cdp.bat
```

Or run the command manually:

```bat
"C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="C:\Users\12909\Documents\New project\chrome-cdp-profile" --profile-directory="Default"
```

Then run:

```bash
python jd_milk_reviews.py
```

Chrome 136+ blocks CDP on the default Chrome data directory for security, so do not use `%LOCALAPPDATA%\Google\Chrome\User Data` for CDP.

The first time Chrome opens with `chrome-cdp-profile`, log in to JD manually. Later runs reuse this dedicated profile, including JD cookies and local session data.

If port `9222` is already used by another debugging Chrome, close that debugging Chrome first.

## Manual profile options

The script uses CDP mode by default:

```bash
python jd_milk_reviews.py --browser-mode cdp --cdp-url http://127.0.0.1:9222
```

Persistent mode is kept as a fallback, but CDP mode is recommended for this case:

```bash
python jd_milk_reviews.py --browser-mode persistent --browser-channel chrome --browser-executable "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

Use a custom CDP profile explicitly:

```bash
start "" "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="D:\jd-rpa-chrome-profile" --profile-directory="Default"
```

Specify a Chrome executable manually:

```bash
python jd_milk_reviews.py --browser-executable "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

Specify a non-default Chrome/Edge profile:

```bash
python jd_milk_reviews.py --profile-directory "Profile 1"
```

Skip the manual login wait if the local profile is already logged in:

```bash
python jd_milk_reviews.py --login-wait 0
```

## Common run command for demo

```bash
python jd_milk_reviews.py --products 2 --reviews 10 --login-wait 20 --output result.json
```

## Output format

```json
[
  {
    "product_title": "product title 1",
    "product_url": "https://item.jd.com/xxxx.html",
    "reviews": [
      {
        "user": "nickname",
        "content": "review text",
        "stars": 5
      }
    ]
  }
]
```

## Notes

- JD page structure and risk-control behavior may change. The script includes explicit waits, popup closing, scrolling, and fallback selectors.
- If QR login, SMS verification, slider verification, or other checks appear, handle them manually in the opened browser window.
- For the required 3 AI interaction screenshots, capture: the original prompt, the generated code/plan, and the check/fix/run instructions.
