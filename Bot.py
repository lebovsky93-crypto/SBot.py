import os
from collections import deque
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters
)
from deep_translator import GoogleTranslator
from pydub import AudioSegment
import speech_recognition as sr
from gtts import gTTS

# ------------------ ТОКЕН ------------------
TOKEN = os.getenv("TOKEN")  # безопасно, не хранится в коде

# ------------------ ЯЗЫКИ ------------------
LANGUAGES = {
    "ru": "Русский",
    "en": "Английский",
    "fr": "Французский",
    "es": "Испанский",
    "de": "Немецкий",
    "uz": "Oʻzbek / Ўзбек",
    "it": "Итальянский",
    "ja": "Японский",
    "ko": "Корейский",
    "ar": "Арабский",
    "zh": "Китайский"
}

DEFAULT_LANG = "ru"
PER_PAGE = 5

user_texts = {}
user_last_langs = {}
user_history = {}
user_pages = {}
user_default_lang = {}

# ------------------ Кнопки ------------------
def create_language_buttons(user_id):
    keyboard = []
    if user_id in user_last_langs and user_last_langs[user_id]:
        last_buttons = [InlineKeyboardButton(LANGUAGES[code], callback_data=code)
                        for code in user_last_langs[user_id]]
        keyboard.append(last_buttons)
    all_buttons = [InlineKeyboardButton(name, callback_data=code) for code, name in LANGUAGES.items()]
    for i in range(0, len(all_buttons), 3):
        keyboard.append(all_buttons[i:i+3])
    return InlineKeyboardMarkup(keyboard)

def create_history_navigation(user_id):
    keyboard = []
    page = user_pages.get(user_id, 0)
    total_pages = (len(user_history.get(user_id, [])) - 1) // PER_PAGE
    nav_buttons = []
    if page > 0:
        nav_buttons.append(InlineKeyboardButton("← Назад", callback_data="prev_page"))
    if page < total_pages:
        nav_buttons.append(InlineKeyboardButton("Вперед →", callback_data="next_page"))
    if nav_buttons:
        keyboard.append(nav_buttons)
    keyboard.append([InlineKeyboardButton("Очистить историю", callback_data="clear_history")])
    return InlineKeyboardMarkup(keyboard)

# ------------------ КОМАНДЫ ------------------
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "Привет! Я супер-бот-переводчик.\n"
        "Вы можете писать текст или отправлять голосовые сообщения.\n"
        "Бот автоматически определяет язык и переводит на ваш язык по умолчанию.\n"
        "Чтобы изменить язык по умолчанию вручную, используйте команду /setlang.\n"
        "Для помощи используйте /help"
    )

async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "📌 Как пользоваться ботом:\n\n"
        "✍️ Напиши текст — я переведу\n"
        "🎤 Отправь голос — я переведу и озвучу\n"
        "🌍 Поддержка узбекского (лат + кир), русского, английского и других языков\n\n"
        "Просто попробуй 👇"
    )

async def set_language(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [[InlineKeyboardButton(name, callback_data=f"default_{code}")]
                for code, name in LANGUAGES.items()]
    await update.message.reply_text("Выберите язык по умолчанию:", reply_markup=InlineKeyboardMarkup(keyboard))

# ------------------ ГОЛОС В ТЕКСТ ------------------
def voice_to_text(file_path, lang="ru-RU"):
    audio = AudioSegment.from_file(file_path, format="ogg")
    wav_path = file_path.replace(".ogg", ".wav")
    audio.export(wav_path, format="wav")
    r = sr.Recognizer()
    with sr.AudioFile(wav_path) as source:
        audio_data = r.record(source)
        text = r.recognize_google(audio_data, language="auto")  # авто-язык
    os.remove(wav_path)
    return text

# ------------------ ТЕКСТ В ГОЛОС ------------------
def text_to_speech(text, lang="ru"):
    tts = gTTS(text=text, lang=lang)
    file_path = f"tts_output_{os.getpid()}.mp3"
    tts.save(file_path)
    return file_path

# ------------------ ОБРАБОТКА СООБЩЕНИЙ ------------------
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.message.from_user.id

    # Голосовое сообщение
    if update.message.voice:
        file = await update.message.voice.get_file()
        file_path = f"voice_{user_id}.ogg"
        await file.download_to_drive(file_path)
        try:
            text = voice_to_text(file_path)
            os.remove(file_path)
        except Exception as e:
            await update.message.reply_text(f"Ошибка распознавания речи: {e}")
            return
    else:
        text = update.message.text

    user_texts[user_id] = text
    user_pages[user_id] = 0
    if user_id not in user_last_langs:
        user_last_langs[user_id] = deque(maxlen=3)
    if user_id not in user_history:
        user_history[user_id] = []

    try:
        target_lang = user_default_lang.get(user_id, DEFAULT_LANG)
        translated = GoogleTranslator(source='auto', target=target_lang).translate(text)

        # История
        user_history[user_id].append(f"Перевод на {LANGUAGES[target_lang]}:\n{translated}")
        user_pages[user_id] = (len(user_history[user_id]) - 1) // PER_PAGE

        # TTS
        tts_file = text_to_speech(translated, lang=target_lang)

        # Отправляем текст + голос
        page = user_pages[user_id]
        history = user_history[user_id]
        start_idx = page * PER_PAGE
        end_idx = start_idx + PER_PAGE
        page_text = "\n\n".join(history[start_idx:end_idx])
        reply_markup = create_language_buttons(user_id)

        await update.message.reply_text(
            f"Перевод (страница {page+1}):\n\n{page_text}\n\nВыберите язык для одноразового перевода:",
            reply_markup=reply_markup
        )

        with open(tts_file, "rb") as audio:
            await update.message.reply_voice(voice=audio)
        os.remove(tts_file)

    except Exception as e:
        await update.message.reply_text(f"Ошибка перевода: {e}")

# ------------------ ОБРАБОТКА КНОПОК ------------------
async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if data == "clear_history":
        user_texts.pop(user_id, None)
        user_last_langs.pop(user_id, None)
        user_history.pop(user_id, None)
        user_pages.pop(user_id, None)
        await query.edit_message_text("История очищена. Напишите новый текст или голосовое сообщение.")
        return

    if data in ["prev_page", "next_page"]:
        page = user_pages.get(user_id, 0)
        total_pages = (len(user_history.get(user_id, [])) - 1) // PER_PAGE
        if data == "prev_page":
            user_pages[user_id] = max(page - 1, 0)
        else:
            user_pages[user_id] = min(page + 1, total_pages)
        page = user_pages[user_id]
        history = user_history.get(user_id, [])
        start_idx = page * PER_PAGE
        end_idx = start_idx + PER_PAGE
        page_text = "\n\n".join(history[start_idx:end_idx])
        reply_markup = create_history_navigation(user_id)
        await query.edit_message_text(f"История переводов (страница {page + 1}):\n\n{page_text}",
                                      reply_markup=reply_markup)
        return

    if data.startswith("default_"):
        lang_code = data.split("_")[1]
        user_default_lang[user_id] = lang_code
        await query.edit_message_text(f"Ваш язык по умолчанию установлен: {LANGUAGES[lang_code]}")
        return

    if data in LANGUAGES and user_id in user_texts:
        text = user_texts[user_id]
        target_lang = data
        try:
            translated = GoogleTranslator(source='auto', target=target_lang).translate(text)

            if user_id not in user_last_langs:
                user_last_langs[user_id] = deque(maxlen=3)
            if target_lang not in user_last_langs[user_id]:
                user_last_langs[user_id].appendleft(target_lang)
            if user_id not in user_history:
                user_history[user_id] = []
            user_history[user_id].append(f"Перевод на {LANGUAGES[target_lang]}:\n{translated}")
            user_pages[user_id] = (len(user_history[user_id]) - 1) // PER_PAGE

            # TTS
            tts_file = text_to_speech(translated, lang=target_lang)
            with open(tts_file, "rb") as audio:
                await update.callback_query.message.reply_voice(voice=audio)
            os.remove(tts_file)

            page = user_pages[user_id]
            history = user_history[user_id]
            start_idx = page * PER_PAGE
            end_idx = start_idx + PER_PAGE
            page_text = "\n\n".join(history[start_idx:end_idx])
            reply_markup = create_history_navigation(user_id)
            await query.edit_message_text(f"История переводов (страница {page + 1}):\n\n{page_text}",
                                          reply_markup=reply_markup)
        except Exception as e:
            await query.edit_message_text(f"Ошибка перевода: {e}")

# ------------------ ЗАПУСК ------------------
app = ApplicationBuilder().token(TOKEN).build()
app.add_handler(CommandHandler("start", start))
app.add_handler(CommandHandler("setlang", set_language))
app.add_handler(CommandHandler("help", help_command))  # <-- команда /help
app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
app.add_handler(MessageHandler(filters.VOICE, handle_message))
app.add_handler(CallbackQueryHandler(button_callback))

print("Супер-бот полностью готов с авто-языком, голосовым переводом и TTS!")
app.run_polling()
