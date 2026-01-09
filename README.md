# X Profile Scraper

A Python tool to scrape tweets from any Twitter/X profile. Uses undetected Chrome to bypass bot detection.

## Features

- Scrapes tweets, replies, quotes, and retweets
- Automatic rate limit detection with smart backoff
- Resume capability - continues from where it stopped
- Thread detection (distinguishes self-replies from Q&A)
- Saves to JSONL format for easy processing
- Weekly date range scanning for comprehensive collection

## Requirements

- Python 3.9+
- Google Chrome browser

## Installation

1. **Clone the repository**
   ```bash
   git clone https://github.com/YOUR_USERNAME/x-profile-scraper.git
   cd x-profile-scraper
   ```

2. **Create virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure target profile**
   ```bash
   cp .env.example .env
   # Edit .env and set TARGET_USERNAME to the profile you want to scrape
   ```

## Usage

```bash
python run.py
```

The script will:
1. Open a Chrome browser window
2. Prompt you to log in to Twitter/X manually
3. Start scraping the target profile week by week
4. Save tweets to `data/tweets/tweets_YYYYMMDD_HHMMSS.jsonl`

### Resuming

If the script stops (rate limit, crash, manual stop), just run `python run.py` again. It will automatically continue from where it left off.

## Output Format

Each tweet is saved as a JSON line in the output file:

```json
{
  "tweet_id": "1234567890",
  "content": "Tweet text content...",
  "created_at": "2025-01-07T12:00:00",
  "likes": 150,
  "retweets": 20,
  "replies": 5,
  "url": "https://x.com/username/status/1234567890",
  "media_urls": [],
  "type": "original",
  "context": null
}
```

### Tweet Types

- `original` - Regular tweet
- `reply` - Reply to another user (includes Q&A context)
- `thread` - Reply to self (thread continuation)
- `quote` - Quote tweet

### Context Object

For replies and threads, the `context` field contains:

```json
{
  "type": "qa",
  "question": "Original tweet text...",
  "question_author": "@username"
}
```

Or for threads:

```json
{
  "type": "thread",
  "thread_parent": "Previous tweet in thread...",
  "thread_author": "@username"
}
```

## Rate Limiting

The scraper handles rate limits automatically:
- Detects rate limit responses
- Waits with exponential backoff (15min, 30min, 1hr)
- Sends desktop notification when rate limited
- Saves progress before waiting

## Project Structure

```
x-profile-scraper/
├── scraper/
│   ├── __init__.py
│   └── search_scraper.py    # Main scraper logic
├── data/
│   └── tweets/              # Output directory
├── run.py                   # Entry point
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## License

MIT License - feel free to use and modify.

## Disclaimer

This tool is for educational and research purposes. Respect Twitter/X's Terms of Service and rate limits. The author is not responsible for any misuse of this tool.
