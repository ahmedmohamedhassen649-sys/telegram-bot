import os
import re
import sqlite3
import string
import random
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
import yt_dlp
import static_ffmpeg
static_ffmpeg.add_paths()

# === الإعدادات الأساسية ===
BOT_TOKEN = "8864146158:AAF9QeN_lWo2sI9peTl_2XhbwEmU9QylGC8"
ADMIN_ID = 8082693637  # ID الأدمن الخاص بك

# تم زيادة المهلة لـ 10 دقائق (600 ثانية) لتجنب أخطاء Connection aborted
bot = telebot.TeleBot(BOT_TOKEN)
DB_NAME = "bot_database.db"
user_links = {}

# === 1. إعداد قاعدة البيانات ===
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    # جدول المستخدمين
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            is_vip INTEGER DEFAULT 0
        )
    ''')
    
    # جدول الكروت
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS keys (
            key_code TEXT PRIMARY KEY,
            is_used INTEGER DEFAULT 0,
            used_by INTEGER DEFAULT NULL
        )
    ''')
    
    conn.commit()
    conn.close()

init_db()

# === دوال قاعدة البيانات ===

def is_user_vip(user_id):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("SELECT is_vip FROM users WHERE user_id = ?", (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] == 1 if result else False

def generate_key_code(length=12):
    chars = string.ascii_uppercase + string.digits
    return "VIP-" + ''.join(random.choice(chars) for _ in range(length))

def create_keys_in_db(count=1):
    generated_keys = []
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    for _ in range(count):
        key = generate_key_code()
        cursor.execute("INSERT INTO keys (key_code) VALUES (?)", (key,))
        generated_keys.append(key)
    conn.commit()
    conn.close()
    return generated_keys

def redeem_key_for_user(user_id, key_code):
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    
    cursor.execute("SELECT is_used FROM keys WHERE key_code = ?", (key_code,))
    key_data = cursor.fetchone()
    
    if not key_data:
        conn.close()
        return "NOT_FOUND"
        
    if key_data[0] == 1:
        conn.close()
        return "USED"
        
    cursor.execute("UPDATE keys SET is_used = 1, used_by = ? WHERE key_code = ?", (user_id, key_code))
    cursor.execute("INSERT OR REPLACE INTO users (user_id, is_vip) VALUES (?, 1)", (user_id,))
    
    conn.commit()
    conn.close()
    return "SUCCESS"

# === 2. أوامر الأدمن ===

@bot.message_handler(commands=['genkey'])
def admin_generate_key(message):
    if message.from_user.id != ADMIN_ID:
        return
        
    try:
        args = message.text.split()
        count = int(args[1]) if len(args) > 1 else 1
        keys = create_keys_in_db(count)
        
        response = f"🔑 **تم إنشاء {len(keys)} كروت تفعيل جديدة:**\n\n"
        for k in keys:
            response += f"`{k}`\n"
            
        bot.reply_to(message, response, parse_mode="Markdown")
    except Exception as e:
        bot.reply_to(message, f"حدث خطأ: {str(e)}")

# === 3. أوامر المستخدمين والتحميل ===

@bot.message_handler(commands=['activate'])
def activate_key(message):
    try:
        args = message.text.split()
        if len(args) < 2:
            bot.reply_to(message, "⚠️ يرجى كتابة الأمر مع مفتاح التفعيل:\n`/activate VIP-XXXXXX`", parse_mode="Markdown")
            return
            
        key_code = args[1].strip()
        status = redeem_key_for_user(message.from_user.id, key_code)
        
        if status == "SUCCESS":
            bot.reply_to(message, "🎉 تم تفعيل حسابك بنجاح! يمكنك الآن تحميل جودة 1080p وما فوق.")
        elif status == "USED":
            bot.reply_to(message, "❌ هذا الكارت تم استخدامه من قبل.")
        else:
            bot.reply_to(message, "❌ مفتاح التفعيل غير صحيح.")
            
    except Exception as e:
        bot.reply_to(message, f"حدث خطأ أثناء التفعيل: {str(e)}")

def is_youtube_url(url):
    youtube_regex = r'(https?://)?(www\.)?(youtube|youtu|youtube-nocookie)\.(com|be)/(watch\?v=|embed/|v/|.+\?v=)?([^&=%\?]{11})'
    return re.match(youtube_regex, url)

@bot.message_handler(func=lambda message: is_youtube_url(message.text))
def handle_youtube_link(message):
    user_links[message.chat.id] = message.text
    
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("360p (مجاني)", callback_data="q_360"),
        InlineKeyboardButton("480p (مجاني)", callback_data="q_480")
    )
    markup.row(
        InlineKeyboardButton("720p (مجاني)", callback_data="q_720"),
        InlineKeyboardButton("1080p (مدفوع 👑)", callback_data="q_1080")
    )
    
    bot.reply_to(message, "اختر الجودة المطلوبة للتحميل:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith("q_"))
def handle_quality_selection(call):
    chat_id = call.message.chat.id
    user_id = call.from_user.id
    quality = call.data.split("_")[1]
    
    # فحص صلاحية الجودة المدفوعة
    if quality == "1080" and not is_user_vip(user_id):
        bot.answer_callback_query(call.id, "جودة 1080p تتطلب تفعيل كارت VIP!", show_alert=True)
        bot.send_message(chat_id, "🔑 للاشتراك، ادخل كارت التفعيل عبر الأمر:\n`/activate المفتاح`", parse_mode="Markdown")
        return

    url = user_links.get(chat_id)
    if not url:
        bot.send_message(chat_id, "حدث خطأ، يرجى إرسال الرابط من جديد.")
        return

    bot.answer_callback_query(call.id, f"جاري بدء تحميل جودة {quality}p...")
    status_msg = bot.send_message(chat_id, "⏳ جاري تحميل ومعالجة الفيديو على السيرفر...")

    output_filename = f"video_{chat_id}.mp4"

    try:
        # إعدادات yt-dlp مع إضافة خيار أقصى حجم لتفادي حدود رفع تليجرام
        ydl_opts = {
            'format': f'bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]/best[height<={quality}][ext=mp4]/best',
            'outtmpl': output_filename,
            'merge_output_format': 'mp4',
            'max_filesize': 48 * 1024 * 1024,  # أقصى حجم 48 ميجابايت لمناسبة تليجرام
            'quiet': True,
        }

        # التحميل المباشر
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            ydl.download([url])

        bot.edit_message_text("⬆️ جاري رفع الفيديو إلى تليجرام...", chat_id, status_msg.message_id)
        
        # إضافة timeout لعملية الإرسال
        with open(output_filename, 'rb') as video_file:
            bot.send_video(chat_id, video_file, caption=f"تم التحميل بجودة {quality}p بنجاح!", timeout=600)
            
        bot.delete_message(chat_id, status_msg.message_id)

    except Exception as e:
        bot.send_message(chat_id, f"حدث خطأ أثناء التحميل: {str(e)}")

    finally:
        # مسح الفيديو فوراً بعد الإرسال لتوفير المساحة
        if os.path.exists(output_filename):
            os.remove(output_filename)

print("Bot is running...")
bot.infinity_polling(timeout=60, long_polling_timeout=60)