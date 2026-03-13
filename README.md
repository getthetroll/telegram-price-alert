# Telegram Crypto Price Alert Bot

A Telegram bot that monitors cryptocurrency prices via the CoinGecko free API and sends alerts when prices cross user-defined thresholds.

## Features

- `/watch BTC 95000` — set an alert when BTC crosses $95,000
- `/list` — view all active alerts with current prices
- `/remove BTC` — delete a specific alert
- Polls CoinGecko every 60 seconds
- Alerts persist in `alerts.json` (survives restarts)
- Supports: BTC, ETH, SOL, BNB, ADA, DOT, MATIC, AVAX, LINK, UNI

## Setup

1. **Create a Telegram bot** via [@BotFather](https://t.me/BotFather) and get your token.

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment:**
   ```bash
   cp .env.example .env
   # Edit .env and add your BOT_TOKEN
   ```

4. **Run:**
   ```bash
   python bot.py
   ```

## How It Works

- On `/watch`, the bot records your current threshold and notes whether the price is above or below it.
- Every 60 seconds, it fetches live prices from CoinGecko.
- When the price crosses the threshold (from above to below, or below to above), a Telegram message is sent.
- All alerts stored in `alerts.json` indexed by chat ID.

## Data Files

- `alerts.json` — auto-created, stores all user alerts

## Deployment

For 24/7 uptime, run as a systemd service or on a VPS:

```bash
# systemd example
[Unit]
Description=Telegram Price Alert Bot

[Service]
WorkingDirectory=/path/to/bot
ExecStart=/usr/bin/python3 bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

## API

Uses [CoinGecko Free API](https://www.coingecko.com/en/api) — no key required.
Rate limit: ~30 req/min on free tier.
