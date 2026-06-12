import telebot
from telebot import types
import sqlite3
import re
import threading
import os

# --- НАСТРОЙКИ ---
TOKEN = '8819743454:AAE61RNRf4lMiwjc2r1IVpeTLCIuh6EWHPo'
ADMIN_ID = 8644165935

bot = telebot.TeleBot(TOKEN)
db_lock = threading.Lock()

# --- ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ ---
def init_db():
    with db_lock:
        conn = sqlite3.connect('database.db', check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute('''CREATE TABLE IF NOT EXISTS users
                          (user_id INTEGER PRIMARY KEY, balance INTEGER DEFAULT 0, accs_count INTEGER DEFAULT 0, state TEXT DEFAULT 'main', current_phone_id INTEGER DEFAULT 0)''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS queue
                          (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, phone TEXT, status TEXT DEFAULT 'waiting')''')
        cursor.execute('''CREATE TABLE IF NOT EXISTS config
                          (key TEXT PRIMARY KEY, value TEXT)''')
        cursor.execute("INSERT OR IGNORE INTO config (key, value) VALUES ('status', 'работает')")
        conn.commit()
        conn.close()

init_db()

# --- ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ ---
def execute_db(query, args=(), fetchone=False, fetchall=False, commit=False):
    with db_lock:
        conn = sqlite3.connect('database.db', check_same_thread=False)
        cursor = conn.cursor()
        cursor.execute(query, args)
        res = None
        if fetchone: res = cursor.fetchone()
        if fetchall: res = cursor.fetchall()
        if commit: conn.commit()
        conn.close()
        return res

def get_user(user_id):
    user = execute_db("SELECT balance, accs_count, state, current_phone_id FROM users WHERE user_id = ?", (user_id,), fetchone=True)
    if not user:
        execute_db("INSERT INTO users (user_id) VALUES (?)", (user_id,), commit=True)
        return (0, 0, 'main', 0)
    return user

def update_state(user_id, state, phone_id=0):
    execute_db("UPDATE users SET state = ?, current_phone_id = ? WHERE user_id = ?", (state, phone_id, user_id), commit=True)

def format_phone(phone_str):
    digits = re.sub(r'\D', '', phone_str)
    if len(digits) == 11 and digits.startswith(('7', '8')):
        return '+7' + digits[1:]
    elif len(digits) == 10 and digits.startswith('9'):
        return '+7' + digits
    return None

# --- ГЛАВНОЕ МЕНЮ ---
@bot.message_handler(commands=['start'])
def start_command(message):
    user_id = message.chat.id
    get_user(user_id)
    update_state(user_id, 'main')
    send_main_menu(user_id)

def send_main_menu(user_id):
    bot_status = execute_db("SELECT value FROM config WHERE key = 'status'", fetchone=True)[0]
    status_emoji = "🟢" if bot_status == "работает" else "🔴"
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("🔴 Сдать MAX", callback_data="submit_max"),
        types.InlineKeyboardButton("🔴 Баланс", callback_data="balance"),
        types.InlineKeyboardButton("🔴 Вывести средства", callback_data="withdraw")
    )
    
    text = (f"🌟 *Добро пожаловать в РЦК мы скупаем аккаунты в MAX по актуальному прайсу 6$ = 1 аккаунт просьба не пропускать коды и ждать кода от оператора*\n\n"
            f"🤖 *На данный момент бот: {bot_status} {status_emoji}*")
    
    if os.path.exists('photo.jpg'):
        with open('photo.jpg', 'rb') as photo:
            bot.send_photo(user_id, photo, caption=text, reply_markup=markup, parse_mode='Markdown')
    else:
        bot.send_message(user_id, text, reply_markup=markup, parse_mode='Markdown')

# --- ОБРАБОТКА КНОПОК ПОЛЬЗОВАТЕЛЯ ---
@bot.callback_query_handler(func=lambda call: call.data in ["submit_max", "balance", "withdraw", "confirm_withdraw", "cancel_withdraw"])
def user_callbacks(call):
    user_id = call.message.chat.id
    
    if call.data == "submit_max":
        bot_status = execute_db("SELECT value FROM config WHERE key = 'status'", fetchone=True)[0]
        if bot_status == 'не работает':
            bot.answer_callback_query(call.id, "Бот в данный момент не работает!", show_alert=True)
            return

        update_state(user_id, 'waiting_phone')
        text = ("📱 *ВВОД НОМЕРА*\n\n"
                "📝 *Вы можете отправить несколько номеров сразу (максимум 5 за раз), каждый с новой строки!*\n\n"
                "📌 *Формат:*\n"
                "*8 (999) 123-45-67*\n"
                "*+7 999 123 45 67*\n"
                "*9991234567*\n\n"
                "⚠️ *Бот автоматически отформатирует любой российский номер! И надо указать обязательно номер на +7*")
        bot.send_message(user_id, text, parse_mode='Markdown')
        bot.answer_callback_query(call.id)
        
    elif call.data == "balance":
        balance, accs, _, _ = get_user(user_id)
        text = f"💳 *Ваш текущий баланс: {balance}$*\n📊 *Сдано номеров: {accs}*"
        bot.send_message(user_id, text, parse_mode='Markdown')
        bot.answer_callback_query(call.id)
        
    elif call.data == "withdraw":
        markup = types.InlineKeyboardMarkup(row_width=2)
        markup.add(
            types.InlineKeyboardButton("🔴 Подтвердить", callback_data="confirm_withdraw"),
            types.InlineKeyboardButton("🔴 Нет", callback_data="cancel_withdraw")
        )
        bot.send_message(user_id, "💸 *Вы действительно хотите вывести ваш баланс?*", reply_markup=markup, parse_mode='Markdown')
        bot.answer_callback_query(call.id)
        
    elif call.data == "confirm_withdraw":
        balance, _, _, _ = get_user(user_id)
        if balance > 0:
            execute_db("UPDATE users SET balance = 0 WHERE user_id = ?", (user_id,), commit=True)
            bot.edit_message_text("✅ *Успешно! Ожидайте выплату среднее ожидание 10-100 часов*", chat_id=user_id, message_id=call.message.message_id, parse_mode='Markdown')
        else:
            bot.edit_message_text("❌ *Ваш баланс пуст!*", chat_id=user_id, message_id=call.message.message_id, parse_mode='Markdown')
            
    elif call.data == "cancel_withdraw":
        bot.delete_message(user_id, call.message.message_id)
        send_main_menu(user_id)

# --- АДМИН ПАНЕЛЬ ---
@bot.message_handler(commands=['adminownerorkssss17732'])
def admin_panel(message):
    if message.chat.id != ADMIN_ID:
        return
    
    markup = types.InlineKeyboardMarkup(row_width=1)
    markup.add(
        types.InlineKeyboardButton("🔴 Номера (Ожидают кода)", callback_data="admin_numbers"),
        types.InlineKeyboardButton("🔴 Изменить статус работы", callback_data="admin_toggle_status")
    )
    
    bot_status = execute_db("SELECT value FROM config WHERE key = 'status'", fetchone=True)[0]
    bot.send_message(ADMIN_ID, f"👑 *Админ панель*\nТекущий статус: *{bot_status}*", reply_markup=markup, parse_mode='Markdown')

@bot.callback_query_handler(func=lambda call: call.data.startswith("admin_"))
def admin_callbacks(call):
    if call.message.chat.id != ADMIN_ID:
        return
        
    if call.data == "admin_toggle_status":
        current = execute_db("SELECT value FROM config WHERE key = 'status'", fetchone=True)[0]
        new_status = "не работает" if current == "работает" else "работает"
        execute_db("UPDATE config SET value = ? WHERE key = 'status'", (new_status,), commit=True)
        bot.answer_callback_query(call.id, f"Статус изменен на: {new_status}", show_alert=True)
        
    elif call.data == "admin_numbers":
        numbers = execute_db("SELECT id, phone FROM queue WHERE status = 'waiting' LIMIT 15", fetchall=True)
        if not numbers:
            bot.answer_callback_query(call.id, "Нет номеров в ожидании.", show_alert=True)
            return
            
        markup = types.InlineKeyboardMarkup(row_width=1)
        for num_id, phone in numbers:
            markup.add(types.InlineKeyboardButton(f"🔴 Взять: {phone}", callback_data=f"take_{num_id}"))
        bot.send_message(ADMIN_ID, "📋 *Выберите номер для обработки:*", reply_markup=markup, parse_mode='Markdown')

# --- ЛОГИКА ОБРАБОТКИ НОМЕРА АДМИНОМ ---
@bot.callback_query_handler(func=lambda call: call.data.startswith(("take_", "ready_", "correct_", "wrong_")))
def admin_process_number(call):
    if call.message.chat.id != ADMIN_ID:
        return
        
    action, num_id = call.data.split('_')
    num_id = int(num_id)
    
    req = execute_db("SELECT user_id, phone FROM queue WHERE id = ?", (num_id,), fetchone=True)
    if not req:
        bot.answer_callback_query(call.id, "Номер не найден или уже обработан.")
        return
    client_id, phone = req

    if action == "take":
        execute_db("UPDATE queue SET status = 'processing' WHERE id = ?", (num_id,), commit=True)
        bot.send_message(client_id, "👨‍💻 *Здраствуйте оператор сейчас вам вышлет код ожидайте 2-20 минут мы стараемся как можно быстрее*", parse_mode='Markdown')
        
        markup = types.InlineKeyboardMarkup()
        markup.add(types.InlineKeyboardButton("🔴 Готово", callback_data=f"ready_{num_id}"))
        bot.send_message(ADMIN_ID, f"📱 *Вы взяли номер {phone}.*\nНажмите 'Готово', когда отправите СМС.", reply_markup=markup, parse_mode='Markdown')
        
    elif action == "ready":
        execute_db("UPDATE queue SET status = 'waiting_code' WHERE id = ?", (num_id,), commit=True)
        update_state(client_id, 'waiting_code', num_id)
        bot.send_message(client_id, "📩 *Укажите код из смс у вас есть 1 минута 30 секунд если на аккаунте есть пароль напишите так*\n*Код пароль*", parse_mode='Markdown')
        bot.edit_message_text(f"⏳ *Запрос кода отправлен пользователю для {phone}. Ожидайте.*", chat_id=ADMIN_ID, message_id=call.message.message_id, parse_mode='Markdown')

    elif action == "correct":
        execute_db("UPDATE users SET balance = balance + 6, accs_count = accs_count + 1 WHERE user_id = ?", (client_id,), commit=True)
        execute_db("DELETE FROM queue WHERE id = ?", (num_id,), commit=True)
        update_state(client_id, 'main')
        bot.send_message(client_id, "🎉 *Номер успешно подтвержден ваш баланс пополнен на 6$*", parse_mode='Markdown')
        bot.edit_message_text(f"✅ *Номер {phone} успешно оплачен.*", chat_id=ADMIN_ID, message_id=call.message.message_id, parse_mode='Markdown')

    elif action == "wrong":
        bot.send_message(client_id, "❌ *Вы ввели не верный код попробуйте заного*", parse_mode='Markdown')
        bot.answer_callback_query(call.id, "Пользователь уведомлен об ошибке", show_alert=False)

# --- ОБРАБОТКА ТЕКСТА ОТ ПОЛЬЗОВАТЕЛЯ ---
@bot.message_handler(content_types=['text'])
def handle_text(message):
    user_id = message.chat.id
    _, _, state, phone_id = get_user(user_id)
    text = message.text
    
    if state == 'waiting_phone':
        lines = text.split('\n')[:5] 
        valid_phones = []
        
        for line in lines:
            phone = format_phone(line)
            if phone:
                valid_phones.append(phone)
                execute_db("INSERT INTO queue (user_id, phone) VALUES (?, ?)", (user_id, phone), commit=True)
        
        if valid_phones:
            phones_str = "\n".join(valid_phones)
            bot.send_message(user_id, f"✅ *Здраствуйте вы успешно указали номер(а):*\n*{phones_str}*\n⏳ *Ожидайте оператора который вышлет код*", parse_mode='Markdown')
        else:
            bot.send_message(user_id, "❌ *Ни один номер не был распознан. Попробуйте еще раз по формату +7...*", parse_mode='Markdown')
            
        update_state(user_id, 'main')
        
    elif state == 'waiting_code':
        req = execute_db("SELECT phone FROM queue WHERE id = ?", (phone_id,), fetchone=True)
        if req:
            phone = req[0]
            markup = types.InlineKeyboardMarkup(row_width=2)
            markup.add(
                types.InlineKeyboardButton("🔴 Подошло", callback_data=f"correct_{phone_id}"),
                types.InlineKeyboardButton("🔴 Код не верный", callback_data=f"wrong_{phone_id}")
            )
            bot.send_message(ADMIN_ID, f"📩 *Код от пользователя (номер {phone}):*\n\n`{text}`", reply_markup=markup, parse_mode='Markdown')
            bot.send_message(user_id, "🔄 *Данные отправлены оператору на проверку.*", parse_mode='Markdown')

if __name__ == '__main__':
    print("Бот запущен...")
    bot.infinity_polling()