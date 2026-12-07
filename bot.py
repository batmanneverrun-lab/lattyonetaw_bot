import os
import re
import time
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import telebot
from telebot import types
import yt_dlp

BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN environment variable is missing!")

bot = telebot.TeleBot(BOT_TOKEN)

TIKTOK_URL_PATTERN = re.compile(
    r"https?://(?:www\.|vm\.|vt\.|m\.)?tiktok\.com/[^\s<>\"']+",
    re.IGNORECASE,
)


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"OK")

    def log_message(self, format, *args):
        return


def start_health_server():
    port = int(os.environ.get("PORT", 10000))
    server = HTTPServer(("0.0.0.0", port), HealthHandler)
    server.serve_forever()


def extract_tiktok_urls(text: str) -> list[str]:
    if not text:
        return []
    raw_urls = TIKTOK_URL_PATTERN.findall(text)
    cleaned = []
    seen = set()
    for url in raw_urls:
        u = url.rstrip(".,!?)];'\"")
        if u not in seen:
            seen.add(u)
            cleaned.append(u)
    return cleaned


def download_tiktok_video(url: str, output_dir: str) -> str:
    ydl_opts = {
        "outtmpl": os.path.join(output_dir, "%(id)s.%(ext)s"),
        "format": "mp4/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "socket_timeout": 30,
    }
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url, download=True)
        filepath = ydl.prepare_filename(info)
        if not os.path.exists(filepath):
            base, _ = os.path.splitext(filepath)
            for ext in (".mp4", ".webm", ".mkv"):
                if os.path.exists(base + ext):
                    return base + ext
        return filepath


@bot.message_handler(commands=["start"])
def handle_start(message):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    btn_start = types.KeyboardButton("Start")
    markup.add(btn_start)

    bot.send_message(
        message.chat.id,
        "မင်္ဂလာပါ! TikTok Video Downloader Bot မှ ကြိုဆိုပါတယ်။\n\n"
        "အောက်ပါ 'Start' ခလုတ်ကို နှိပ်ပါ သို့မဟုတ် TikTok link များကို တစ်ကြောင်းချင်း (သို့) "
        "အများကြီး တစ်ပြိုင်နက် ပို့ပေးပါ။ တစ်ခုချင်းစီ download ဆွဲပြီး ပြန်ပို့ပေးပါမယ်။",
        reply_markup=markup,
    )


@bot.message_handler(func=lambda m: m.text and m.text.strip() == "Start")
def handle_start_button(message):
    bot.send_message(
        message.chat.id,
        "စတင်အသုံးပြုနိုင်ပါပြီ! Download ဆွဲချင်တဲ့ TikTok link တွေကို ပို့ပေးပါ။",
    )


@bot.message_handler(func=lambda m: True)
def handle_message(message):
    urls = extract_tiktok_urls(message.text or "")
    if not urls:
        bot.send_message(
            message.chat.id,
            "TikTok link မတွေ့ပါ။ မှန်ကန်သော TikTok link ပို့ပေးပါ။",
        )
        return

    status_msg = bot.send_message(
        message.chat.id,
        f"Link {len(urls)} ခု တွေ့ရှိပါသည်။ တစ်ခုချင်းစီ ဆွဲနေပါတယ်...",
    )

    for idx, url in enumerate(urls, start=1):
        try:
            bot.edit_message_text(
                f"({idx}/{len(urls)}) ဆွဲနေပါတယ်...\n{url}",
                chat_id=message.chat.id,
                message_id=status_msg.message_id,
            )
        except Exception:
            pass

        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                video_path = download_tiktok_video(url, tmpdir)
                if not video_path or not os.path.exists(video_path):
                    raise RuntimeError("Video file not found after download")

                file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
                if file_size_mb > 50:
                    bot.send_message(
                        message.chat.id,
                        f"❌ ဆွဲမရပါ (File size {file_size_mb:.1f} MB ရှိပြီး Telegram Bot 50MB limit ကျော်နေပါတယ်):\n{url}",
                    )
                    continue

                with open(video_path, "rb") as vid_file:
                    bot.send_video(
                        message.chat.id,
                        vid_file,
                        caption=f"✅ ({idx}/{len(urls)}) Download ပြီးပါပြီ။",
                    )

            except Exception as e:
                short_err = str(e).splitlines()[0] if str(e) else "Unknown error"
                bot.send_message(
                    message.chat.id,
                    f"❌ ဒီ link ကို ဆွဲမရပါ:\n{url}\nအကြောင်းရင်း: {short_err[:120]}",
                )

        time.sleep(1)

    try:
        bot.edit_message_text(
            f"ပြီးဆုံးပါပြီ! စုစုပေါင်း link {len(urls)} ခုကို စစ်ဆေးပြီးပါပြီ။",
            chat_id=message.chat.id,
            message_id=status_msg.message_id,
        )
    except Exception:
        pass


if __name__ == "__main__":
    threading.Thread(target=start_health_server, daemon=True).start()
    print("Bot is running...")
    bot.infinity_polling(skip_pending=True, timeout=30, long_polling_timeout=30)
