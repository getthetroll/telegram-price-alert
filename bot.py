"""
Telegram Price Alert Bot
Monitors crypto prices via CoinGecko and sends alerts when thresholds are crossed.
"""

import asyncio
import json
import logging
import os
from pathlib import Path

import aiohttp
from dotenv import load_dotenv
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes

load_dotenv()

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.getenv("BOT_TOKEN")
ALERTS_FILE = Path("alerts.json")
POLL_INTERVAL = 60  # seconds

TICKER_MAP = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "BNB": "binancecoin",
    "ADA": "cardano",
    "DOT": "polkadot",
    "MATIC": "matic-network",
    "AVAX": "avalanche-2",
    "LINK": "chainlink",
    "UNI": "uniswap",
}

COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price"


def load_alerts() -> dict:
    if ALERTS_FILE.exists():
        try:
            return json.loads(ALERTS_FILE.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def save_alerts(alerts: dict) -> None:
    ALERTS_FILE.write_text(json.dumps(alerts, indent=2))


async def fetch_prices(coin_ids: list[str]) -> dict:
    """Fetch current prices from CoinGecko for given coin IDs."""
    if not coin_ids:
        return {}
    ids_param = ",".join(set(coin_ids))
    params = {"ids": ids_param, "vs_currencies": "usd"}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                COINGECKO_URL, params=params, timeout=aiohttp.ClientTimeout(total=10)
            ) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    # data = {"bitcoin": {"usd": 95000}, ...}
                    return {k: v.get("usd", 0) for k, v in data.items()}
                else:
                    logger.warning(f"CoinGecko returned status {resp.status}")
                    return {}
    except Exception as e:
        logger.error(f"Error fetching prices: {e}")
        return {}


async def watch_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /watch TICKER PRICE command."""
    chat_id = str(update.effective_chat.id)
    args = context.args

    if len(args) != 2:
        await update.message.reply_text(
            "Usage: /watch <TICKER> <PRICE>\nExample: /watch BTC 95000"
        )
        return

    ticker = args[0].upper()
    if ticker not in TICKER_MAP:
        supported = ", ".join(TICKER_MAP.keys())
        await update.message.reply_text(
            f"Unsupported ticker: {ticker}\nSupported: {supported}"
        )
        return

    try:
        threshold = float(args[1].replace(",", ""))
    except ValueError:
        await update.message.reply_text("Invalid price. Example: /watch BTC 95000")
        return

    alerts = load_alerts()
    if chat_id not in alerts:
        alerts[chat_id] = {}

    alerts[chat_id][ticker] = {
        "coin_id": TICKER_MAP[ticker],
        "threshold": threshold,
        "triggered": False,
        "direction": None,  # will be set on first check
    }
    save_alerts(alerts)

    await update.message.reply_text(
        f"✅ Alert set: {ticker} @ ${threshold:,.2f}\n"
        f"You'll be notified when the price crosses this threshold."
    )


async def list_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /list command — show active alerts."""
    chat_id = str(update.effective_chat.id)
    alerts = load_alerts()
    user_alerts = alerts.get(chat_id, {})

    if not user_alerts:
        await update.message.reply_text("No active alerts. Use /watch BTC 95000 to add one.")
        return

    # Fetch current prices to show alongside alerts
    coin_ids = [v["coin_id"] for v in user_alerts.values()]
    prices = await fetch_prices(coin_ids)

    lines = ["📋 *Your Active Alerts:*\n"]
    for ticker, alert in user_alerts.items():
        coin_id = alert["coin_id"]
        threshold = alert["threshold"]
        current = prices.get(coin_id, 0)
        diff_pct = ((current - threshold) / threshold * 100) if threshold else 0
        status = "🔔 Active" if not alert.get("triggered") else "✅ Triggered"
        lines.append(
            f"• *{ticker}*: alert @ ${threshold:,.2f} | now ${current:,.2f} ({diff_pct:+.1f}%) {status}"
        )

    await update.message.reply_text("\n".join(lines), parse_mode="Markdown")


async def remove_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /remove TICKER command."""
    chat_id = str(update.effective_chat.id)
    args = context.args

    if not args:
        await update.message.reply_text("Usage: /remove <TICKER>\nExample: /remove BTC")
        return

    ticker = args[0].upper()
    alerts = load_alerts()
    user_alerts = alerts.get(chat_id, {})

    if ticker not in user_alerts:
        await update.message.reply_text(f"No alert found for {ticker}.")
        return

    del alerts[chat_id][ticker]
    if not alerts[chat_id]:
        del alerts[chat_id]
    save_alerts(alerts)

    await update.message.reply_text(f"🗑️ Alert for {ticker} removed.")


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /help command."""
    text = (
        "💹 *Crypto Price Alert Bot*\n\n"
        "/watch BTC 95000 — set alert when BTC crosses $95,000\n"
        "/list — view your active alerts\n"
        "/remove BTC — delete alert for BTC\n"
        "/help — show this message\n\n"
        f"Supported tickers: {', '.join(TICKER_MAP.keys())}"
    )
    await update.message.reply_text(text, parse_mode="Markdown")


async def price_polling_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """Background job: poll prices and fire alerts."""
    alerts = load_alerts()
    if not alerts:
        return

    # Collect all unique coin IDs across all users
    all_coin_ids = []
    for user_alerts in alerts.values():
        for alert in user_alerts.values():
            all_coin_ids.append(alert["coin_id"])

    if not all_coin_ids:
        return

    prices = await fetch_prices(all_coin_ids)
    if not prices:
        return

    alerts_changed = False

    for chat_id, user_alerts in alerts.items():
        for ticker, alert in user_alerts.items():
            coin_id = alert["coin_id"]
            threshold = alert["threshold"]
            current_price = prices.get(coin_id)

            if current_price is None:
                continue

            # Determine direction on first check
            if alert["direction"] is None:
                alert["direction"] = "above" if current_price >= threshold else "below"
                alerts_changed = True
                continue

            # Check if price crossed the threshold
            was_above = alert["direction"] == "above"
            is_above = current_price >= threshold

            if was_above != is_above:
                # Threshold crossed!
                direction_text = "📈 surpassed" if is_above else "📉 dropped below"
                message = (
                    f"🚨 *Price Alert: {ticker}*\n\n"
                    f"Price has {direction_text} your threshold!\n"
                    f"Threshold: ${threshold:,.2f}\n"
                    f"Current price: ${current_price:,.2f}\n\n"
                    f"Use /remove {ticker} to clear this alert."
                )
                try:
                    await context.bot.send_message(
                        chat_id=int(chat_id),
                        text=message,
                        parse_mode="Markdown",
                    )
                except Exception as e:
                    logger.error(f"Failed to send alert to {chat_id}: {e}")

                alert["direction"] = "above" if is_above else "below"
                alert["triggered"] = True
                alerts_changed = True

    if alerts_changed:
        save_alerts(alerts)


def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN not set in environment")

    app = Application.builder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("watch", watch_command))
    app.add_handler(CommandHandler("list", list_command))
    app.add_handler(CommandHandler("remove", remove_command))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("start", help_command))

    # Schedule price polling every 60 seconds
    app.job_queue.run_repeating(price_polling_job, interval=POLL_INTERVAL, first=10)

    logger.info("Bot started. Polling for updates...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
