import threading
import hashlib
import time
import logging
import requests
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    CallbackQueryHandler,
    MessageHandler,
    ContextTypes,
    ConversationHandler,
    filters,
)

BOT_TOKEN = "8428456806:AAFcyYsBUQHVVWmHXkmLeHIa1K8RZgeEQeg"
CHANNEL_ID = "@wztz123"
CHECK_INTERVAL = 10  # 每10秒检查一次

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(message)s")

monitored_urls = []
url_states = {}
monitor_running = True
WAITING_FOR_URL = 1
MANAGE = 2
remove_index = {}


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("➕ 添加监控网站", callback_data="add_site")],
        [InlineKeyboardButton("📋 当前监控列表", callback_data="show_list")],
        [InlineKeyboardButton("❌ 删除监控网站", callback_data="remove_site")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("欢迎使用网站监控机器人", reply_markup=reply_markup)


async def handle_button(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if query.data == "add_site":
        await query.message.reply_text("请输入要监控的网址（包含 http 或 https）：")
        return WAITING_FOR_URL
    elif query.data == "show_list":
        if not monitored_urls:
            await query.message.reply_text("📭 当前没有任何监控网站。")
        else:
            text = "📋 当前监控列表：\n" + "\n".join([f"{i+1}. {url}" for i, url in enumerate(monitored_urls)])
            await query.message.reply_text(text)
        return ConversationHandler.END
    elif query.data == "remove_site":
        if not monitored_urls:
            await query.message.reply_text("⚠️ 当前没有可删除的监控网站。")
            return ConversationHandler.END
        remove_index[query.from_user.id] = monitored_urls.copy()
        text = "❌ 请输入要删除的网站编号（1 ~ N）：\n" + "\n".join([f"{i+1}. {url}" for i, url in enumerate(monitored_urls)])
        await query.message.reply_text(text)
        return MANAGE
    return ConversationHandler.END


async def receive_url(update: Update, context: ContextTypes.DEFAULT_TYPE):
    url = update.message.text.strip()
    if url.startswith("http://") or url.startswith("https://"):
        if url not in monitored_urls:
            monitored_urls.append(url)
            await update.message.reply_text(f"✅ 已添加监控: {url}")
        else:
            await update.message.reply_text("⚠️ 此网址已在监控中。")
    else:
        await update.message.reply_text("❌ 网址无效，请输入以 http 或 https 开头的网址")
    return ConversationHandler.END


async def remove_site_by_index(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    try:
        index = int(update.message.text.strip()) - 1
        if user_id not in remove_index or index < 0 or index >= len(remove_index[user_id]):
            raise ValueError
        url = remove_index[user_id][index]
        monitored_urls.remove(url)
        del remove_index[user_id]
        await update.message.reply_text(f"✅ 已移除监控网址：{url}")
    except Exception:
        await update.message.reply_text("❌ 无效编号，请重新点击按钮操作。")
    return ConversationHandler.END


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("操作已取消。")
    return ConversationHandler.END


def get_hash(content):
    return hashlib.md5(content.encode("utf-8")).hexdigest()


def check_site(url):
    try:
        response = requests.get(url, headers={
            "User-Agent": "Mozilla/5.0",
            "Cache-Control": "no-cache, no-store, must-revalidate"
        }, timeout=15)
        response.raise_for_status()
        html = response.text
        return get_hash(html)
    except Exception as e:
        logging.warning(f"[{url}] 检查失败: {e}")
        return None


def monitor_loop():
    while monitor_running:
        for url in monitored_urls:
            current_hash = check_site(url)
            if current_hash is None:
                continue

            last_hash = url_states.get(url)
            if last_hash and current_hash != last_hash:
                message = (
                    f"🚨 网站更新!\n"
                    f"🔗 {url}\n"
                    f"🔄 哈希变化: {last_hash[:8]}... → {current_hash[:8]}..."
                )
                try:
                    requests.post(
                        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                        json={"chat_id": CHANNEL_ID, "text": message}
                    )
                except Exception as e:
                    logging.warning(f"Telegram 通知失败: {e}")
            elif not last_hash:
                logging.info(f"[首次记录] {url} -> {current_hash[:8]}...")

            url_states[url] = current_hash
        time.sleep(CHECK_INTERVAL)


def start_bot():
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(handle_button)],
        states={
            WAITING_FOR_URL: [MessageHandler(filters.TEXT & ~filters.COMMAND, receive_url)],
            MANAGE: [MessageHandler(filters.TEXT & ~filters.COMMAND, remove_site_by_index)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv_handler)

    threading.Thread(target=monitor_loop, daemon=True).start()
    app.run_polling()


if __name__ == "__main__":
    start_bot()
