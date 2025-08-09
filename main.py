import os
import asyncio
import random

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError
from telethon.tl.functions.messages import GetBotCallbackAnswerRequest

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, CommandHandler, MessageHandler, filters,
    ContextTypes, ConversationHandler, CallbackQueryHandler
)

api_id = 26562792
api_hash = '3e444af1377f77f7b8e34198b095124c'
bot_token = '7701738296:AAENmrw319_zO6WdQAnuwZWGdKJiVrvspnI'

PHONE, CODE, PASSWORD = range(3)

user_clients = {}  # user_id: {phone: TelegramClient}
user_tasks = {}    # user_id: {task_key: Task}

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [InlineKeyboardButton("➕ Akkaunt qo‘shish", callback_data="add_account")],
        [InlineKeyboardButton("📋 Akkauntlar ro‘yxati", callback_data="list_accounts")],
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    await update.message.reply_text("📍 Tanlang:", reply_markup=reply_markup)

async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    user_id = query.from_user.id
    data = query.data

    if data == "add_account":
        await query.message.reply_text("📱 Telefon raqamingizni kiriting (masalan: +9989XX...):")
        return PHONE

    elif data == "list_accounts":
        await load_sessions(user_id)
        clients = user_clients.get(user_id, {})
        if not clients:
            await query.message.reply_text("❌ Hech qanday ulangan akkaunt yo‘q.")
            return

        for phone, client in clients.items():
            try:
                me = await client.get_me()
                keyboard = [
                    [
                        InlineKeyboardButton("▶️ Start", callback_data=f"start:{phone}"),
                        InlineKeyboardButton("🛑 Stop", callback_data=f"stop:{phone}"),
                    ],
                    [
                        InlineKeyboardButton("▶️ Start Jasur", callback_data=f"start_jasur:{phone}"),
                        InlineKeyboardButton("🛑 Stop Jasur", callback_data=f"stop_jasur:{phone}"),
                    ]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.message.reply_text(
                    f"👤 {me.first_name} | 📞 {phone} | 🆔 {me.id}",
                    reply_markup=reply_markup
                )
            except Exception as e:
                await query.message.reply_text(f"⚠️ {phone} bilan muammo: {e}")

    elif data.startswith("start:"):
        phone = data.split(":")[1]
        await start_click_session(query, user_id, phone)

    elif data.startswith("stop:"):
        phone = data.split(":")[1]
        await stop_click_session(query, user_id, phone)

    elif data.startswith("start_jasur:"):
        phone = data.split(":")[1]
        await start_click_session_jasur(query, user_id, phone)

    elif data.startswith("stop_jasur:"):
        phone = data.split(":")[1]
        await stop_click_session_jasur(query, user_id, phone)


async def get_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    phone = update.message.text.strip()
    context.user_data['phone'] = phone
    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    try:
        await client.send_code_request(phone)
        context.user_data['client'] = client
        await update.message.reply_text("📩 Kodni kiriting:")
        return CODE
    except Exception as e:
        await update.message.reply_text(f"❌ Kod yuborishda xatolik: {e}")
        return ConversationHandler.END


async def get_code(update: Update, context: ContextTypes.DEFAULT_TYPE):
    code = update.message.text.strip()
    phone = context.user_data['phone']
    client = context.user_data['client']
    try:
        await client.sign_in(phone, code)
    except SessionPasswordNeededError:
        await update.message.reply_text("🔐 2FA parolini kiriting:")
        return PASSWORD
    except Exception as e:
        await update.message.reply_text(f"❌ Kod xato: {e}")
        return ConversationHandler.END

    await save_session(update.effective_user.id, phone, client)
    await update.message.reply_text("✅ Muvaffaqiyatli ulanildi! /start orqali menyuga qayting.")
    return ConversationHandler.END


async def get_password(update: Update, context: ContextTypes.DEFAULT_TYPE):
    password = update.message.text.strip()
    phone = context.user_data['phone']
    client = context.user_data['client']
    try:
        await client.sign_in(password=password)
    except Exception as e:
        await update.message.reply_text(f"❌ Parol xato: {e}")
        return ConversationHandler.END

    await save_session(update.effective_user.id, phone, client)
    await update.message.reply_text("🔐 Parol to‘g‘ri. ✅ Endi /start orqali menyuga qayting.")
    return ConversationHandler.END


async def save_session(user_id: int, phone: str, client: TelegramClient):
    os.makedirs("sessions", exist_ok=True)
    session_str = client.session.save()
    with open(f"sessions/{user_id}_{phone}.session", "w") as f:
        f.write(session_str)
    if user_id not in user_clients:
        user_clients[user_id] = {}
    user_clients[user_id][phone] = client


async def load_sessions(user_id: int):
    if user_id in user_clients and user_clients[user_id]:
        return
    user_clients[user_id] = {}
    if not os.path.exists("sessions"):
        return
    for filename in os.listdir("sessions"):
        if filename.startswith(f"{user_id}_") and filename.endswith(".session"):
            phone = filename.split("_", 1)[1].replace(".session", "")
            with open(f"sessions/{filename}", "r") as f:
                session_str = f.read()
            client = TelegramClient(StringSession(session_str), api_id, api_hash)
            await client.connect()
            if await client.is_user_authorized():
                user_clients[user_id][phone] = client


async def start_click_session(query, user_id, phone):
    if user_id not in user_clients or phone not in user_clients[user_id]:
        await query.message.reply_text(f"❌ Akkaunt topilmadi: {phone}")
        return
    if user_id not in user_tasks:
        user_tasks[user_id] = {}
    if phone in user_tasks[user_id]:
        await query.message.reply_text(f"⚠️ Allaqachon ishlayapti: {phone}")
        return
    task = asyncio.create_task(auto_click_loop(user_id, phone))
    user_tasks[user_id][phone] = task
    await query.message.reply_text(f"▶️ Auto Clicker ishga tushdi: {phone}")


async def stop_click_session(query, user_id, phone):
    if user_id in user_tasks and phone in user_tasks[user_id]:
        task = user_tasks[user_id][phone]
        task.cancel()
        del user_tasks[user_id][phone]
        await query.message.reply_text(f"🛑 To‘xtatildi: {phone}")
    else:
        await query.message.reply_text(f"❌ Ishlamayapti: {phone}")


async def start_click_session_jasur(query, user_id, phone):
    if user_id not in user_clients or phone not in user_clients[user_id]:
        await query.message.reply_text(f"❌ Akkaunt topilmadi: {phone}")
        return
    if user_id not in user_tasks:
        user_tasks[user_id] = {}
    task_key = f"jasur_{phone}"
    if task_key in user_tasks[user_id]:
        await query.message.reply_text(f"⚠️ Jasur clicker allaqachon ishlayapti: {phone}")
        return
    task = asyncio.create_task(auto_click_loop_jasur(user_id, phone))
    user_tasks[user_id][task_key] = task
    await query.message.reply_text(f"▶️ Jasur Gift Clicker ishga tushdi: {phone}")


async def stop_click_session_jasur(query, user_id, phone):
    task_key = f"jasur_{phone}"
    if user_id in user_tasks and task_key in user_tasks[user_id]:
        task = user_tasks[user_id][task_key]
        task.cancel()
        del user_tasks[user_id][task_key]
        await query.message.reply_text(f"🛑 Jasur Gift Clicker to‘xtatildi: {phone}")
    else:
        await query.message.reply_text(f"❌ Ishlamayapti: {phone}")


async def auto_click_loop(user_id, phone):
    client = user_clients[user_id][phone]
    async with client:
        while True:
            try:
                await client.send_message('@patrickstarsrobot', '/start')
                await asyncio.sleep(random.uniform(2, 4))
                async for msg in client.iter_messages('@patrickstarsrobot', limit=10):
                    if msg.buttons:
                        for row in msg.buttons:
                            for btn in row:
                                if 'Кликер' in btn.text:
                                    await btn.click()
                                    await asyncio.sleep(2)
                                    await asyncio.sleep(360)
            except Exception as e:
                print(f"Xatolik foydalanuvchi {user_id} ({phone}): {e}")
                await asyncio.sleep(10)


async def auto_click_loop_jasur(user_id, phone):
    client = user_clients[user_id][phone]
    bot_username = 'JasurGiftBot'
    delay = 300
    async with client:
        while True:
            try:
                await client.send_message(bot_username, "/start")
                await asyncio.sleep(1.8)
                found = False
                async for message in client.iter_messages(bot_username, limit=5):
                    if message.buttons:
                        for row in message.buttons:
                            for button in row:
                                if "Yulduz yigʻish ⭐️" in button.text:
                                    print(f"[{phone}] Jasur uchun bosilmoqda: {button.text}")
                                    await client(GetBotCallbackAnswerRequest(
                                        peer=bot_username,
                                        msg_id=message.id,
                                        data=button.data
                                    ))
                                    found = True
                                    break
                            if found:
                                break
                    if found:
                        break
                await asyncio.sleep(delay)
            except Exception as e:
                print(f"[Jasur Clicker Xatolik: {user_id} ({phone})] {e}")
                await asyncio.sleep(5)

async def main():
    app = Application.builder().token(bot_token).build()
    conv_handler = ConversationHandler(
        entry_points=[MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
        states={
            PHONE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_phone)],
            CODE: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_code)],
            PASSWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, get_password)],
        },
        fallbacks=[]
    )
    app.add_handler(conv_handler)
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(button_handler))
    await app.run_polling()

if __name__ == "__main__":
    import nest_asyncio
    nest_asyncio.apply()
    asyncio.get_event_loop().run_until_complete(main())
