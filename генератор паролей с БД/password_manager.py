import sqlite3
import secrets
import string
import json
import shutil
import pyperclip
from cryptography.fernet import Fernet
from datetime import datetime

# Универсальный ввод с поддержкой '0' (назад), 'b' (главное меню), чисел и минимальных значений
def ask_input(prompt, allow_back=True, allow_break=True, numeric=False, min_val=None):
    while True:
        val = input(prompt).strip().lower()
        if allow_break and val == "b":
            return "BREAK"
        if allow_back and val == "0":
            return None
        if numeric:
            if not val.isdigit():
                print("Ошибка: введите число.")
                continue
            val = int(val)
            if min_val is not None and val < min_val:
                print(f"Ошибка: число должно быть не меньше {min_val}.")
                continue
        return val

# Работа с ключом шифрования
def load_or_create_key():
    try:
        with open("secret.key", "rb") as key_file:
            return key_file.read()
    except FileNotFoundError:
        key = Fernet.generate_key()
        with open("secret.key", "wb") as key_file:
            key_file.write(key)
        return key

# Инициализация базы данных
def init_db():
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS passwords (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            service TEXT NOT NULL,
            encrypted_password TEXT NOT NULL,
            category TEXT,
            created_at TEXT
        )
    """)
    conn.commit()
    conn.close()

# Экспорт / импорт базы
def export_passwords(cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, service, encrypted_password, category, created_at FROM passwords")
    rows = cursor.fetchall()
    conn.close()

    data = []
    for r in rows:
        data.append({
            "id": r[0],
            "service": r[1],
            "password": cipher.decrypt(r[2].encode()).decode(),
            "category": r[3],
            "created_at": r[4]
        })

    with open("export.json", "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print("Пароли экспортированы в export.json")

def import_passwords(cipher):
    try:
        with open("export.json", "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        print("Файл export.json не найден.")
        return

    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    for item in data:
        encrypted = cipher.encrypt(item["password"].encode()).decode()
        cursor.execute(
            "INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
            (item["service"], encrypted, item.get("category"), item.get("created_at"))
        )
    conn.commit()
    conn.close()
    print("Пароли импортированы из export.json")

# Поиск по части названия
def search_passwords(term, cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute(
        "SELECT id, service, encrypted_password, category, created_at FROM passwords WHERE service LIKE ?",
        (f"%{term}%",)
    )
    rows = cursor.fetchall()
    conn.close()

    if rows:
        for r in rows:
            print(f"ID {r[0]} | {r[1]} | {cipher.decrypt(r[2].encode()).decode()} | Категория: {r[3]} | Дата: {r[4]}")
    else:
        print("Ничего не найдено.")

# Резервное копирование базы
def backup_db():
    shutil.copy("passwords.db", f"passwords_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db")
    print("Резервная копия базы создана.")

# Копирование в буфер
def copy_to_clipboard(text):
    try:
        pyperclip.copy(text)
        print("Пароль скопирован в буфер обмена!")
    except Exception as e:
        print("Не удалось скопировать в буфер:", e)

# Генерация пароля
def generate_password(length, use_lower, use_upper, use_digits, use_specials):
    chars = ""
    if use_lower: chars += string.ascii_lowercase
    if use_upper: chars += string.ascii_uppercase
    if use_digits: chars += string.digits
    if use_specials: chars += string.punctuation
    if not chars:
        raise ValueError("Нужно выбрать хотя бы один тип символов!")
    return ''.join(secrets.choice(chars) for _ in range(length))

# Сохранение пароля
def save_password(service, plain_password, cipher):
    encrypted = cipher.encrypt(plain_password.encode()).decode()
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    category = input("Введите категорию (например: Работа/Игры/Банк) или оставьте пустым: ").strip() or None
    created_at = datetime.now().isoformat()
    cursor.execute(
        "INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
        (service, encrypted, category, created_at)
    )
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    print(f"Пароль для {service} сохранён с ID {last_id}!")

# Получение паролей по сервису
def get_password_by_service(service, cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, encrypted_password FROM passwords WHERE service=?", (service,))
    rows = cursor.fetchall()
    conn.close()
    return [(r[0], cipher.decrypt(r[1].encode()).decode()) for r in rows]

# Получение пароля по ID
def get_password_by_id(id_, cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("SELECT service, encrypted_password FROM passwords WHERE id=?", (id_,))
    row = cursor.fetchone()
    conn.close()
    if row:
        return row[0], cipher.decrypt(row[1].encode()).decode()
    return None, None

# Обновление пароля по ID
def update_password_by_id(id_, new_password, cipher):
    encrypted = cipher.encrypt(new_password.encode()).decode()
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("UPDATE passwords SET encrypted_password=? WHERE id=?", (encrypted, id_))
    conn.commit()
    conn.close()
    print("Пароль обновлён.")

# Удаление пароля по ID
def delete_password_by_id(id_):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM passwords WHERE id=?", (id_,))
    conn.commit()
    conn.close()
    print("Удалено.")

# Удаление паролей по сервису
def delete_passwords_by_service(service):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM passwords WHERE service=?", (service,))
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    print(f"Удалено {deleted} записей.")

# Удаление всех паролей
def delete_all_passwords():
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM passwords")
    deleted = cursor.rowcount
    conn.commit()
    conn.close()
    print(f"Удалено {deleted} записей.")

# Основной интерфейс
def main():
    key = load_or_create_key()
    cipher = Fernet(key)
    init_db()

    while True:
        print("\n=== Меню управления паролями ===")
        print("1. Создать новый пароль")
        print("2. Показать пароли")
        print("3. Обновить пароль по ID")
        print("4. Удалить пароль")
        print("5. Экспорт паролей")
        print("6. Импорт паролей")
        print("7. Резервная копия БД")
        print("8. Поиск по названию")
        print("9. Завершить работу")
        choice = input("Выберите действие (1-9): ").strip()

        # Создание пароля
        if choice == "1":
            while True:
                service = ask_input("Введите название сервиса (0 - назад, b - меню): ")
                if service in (None, "BREAK"): break

                subchoice = ask_input("Ввести пароль (1) или сгенерировать (2)? (0 - назад, b - меню): ")
                if subchoice in (None, "BREAK"): break

                if subchoice == "1":
                    plain_password = ask_input("Введите свой пароль (0 - назад, b - меню): ")
                    if plain_password in (None, "BREAK"): break
                    save_password(service, plain_password, cipher)
                    break  # возвращаемся в главное меню после сохранения

                elif subchoice == "2":
                    length = ask_input("Длина пароля: ", numeric=True, min_val=4)
                    if length in (None, "BREAK"): break

                    def ask_bool(msg):
                        yes = ("y", "д")
                        no = ("n", "н")
                        while True:
                            ans = ask_input(msg + " (y/n, 0 - назад, b - меню): ")
                            if ans in (None, "BREAK"): return ans
                            if ans in yes: return True
                            if ans in no: return False
                            print("Введите y/д или n/н.")

                    use_lower = ask_bool("Использовать строчные?")
                    if use_lower in (None, "BREAK"): break
                    use_upper = ask_bool("Использовать ПРОПИСНЫЕ?")
                    if use_upper in (None, "BREAK"): break
                    use_digits = ask_bool("Использовать цифры?")
                    if use_digits in (None, "BREAK"): break
                    use_specials = ask_bool("Использовать спецсимволы?")
                    if use_specials in (None, "BREAK"): break

                    try:
                        password = generate_password(length, use_lower, use_upper, use_digits, use_specials)
                        print(f"Сгенерированный пароль: {password}")
                        save_password(service, password, cipher)
                        break  # возврат в главное меню после сохранения
                    except ValueError as ve:
                        print("Ошибка:", ve)
                        break

        # Показ паролей
        elif choice == "2":
            while True:
                print("\n=== Показать пароли ===")
                print("1. По сервису")
                print("2. По ID")
                print("3. Все пароли (по дате, последние сверху)")
                print("0. Назад")
                print("b. Меню")
                sub = input("Выберите: ").strip().lower()

                if sub == "b": break
                if sub == "0": continue

                if sub == "1":
                    service = ask_input("Введите сервис (0 - назад, b - меню): ")
                    if service in (None, "BREAK"): break
                    results = get_password_by_service(service, cipher)
                    if results:
                        for id_, pwd in results:
                            print(f"ID {id_}: {pwd}")
                            copy = input("Копировать пароль в буфер? (y/n): ").strip().lower()
                            if copy in ("y", "д"):
                                copy_to_clipboard(pwd)
                    else:
                        print("Паролей не найдено.")

                elif sub == "2":
                    id_input = ask_input("Введите ID (0 - назад, b - меню): ", numeric=True)
                    if id_input in (None, "BREAK"): break
                    service, pwd = get_password_by_id(id_input, cipher)
                    if pwd:
                        print(f"{service} (ID {id_input}): {pwd}")
                        copy = input("Копировать пароль в буфер? (y/n): ").strip().lower()
                        if copy in ("y", "д"):
                            copy_to_clipboard(pwd)
                    else:
                        print("Не найдено.")

                elif sub == "3":
                    conn = sqlite3.connect("passwords.db")
                    cursor = conn.cursor()
                    cursor.execute("SELECT id, service, encrypted_password, category, created_at FROM passwords ORDER BY created_at DESC")
                    rows = cursor.fetchall()
                    conn.close()
                    if rows:
                        grouped = {}
                        for id_, svc, enc, category, created_at in rows:
                            pwd = cipher.decrypt(enc.encode()).decode()
                            grouped.setdefault(svc, []).append((id_, pwd, category, created_at))
                        for svc, pwds in grouped.items():
                            print(f"\nСервис: {svc}")
                            for id_, pwd, category, created_at in pwds:
                                print(f"  ID {id_}: {pwd} | Категория: {category} | Дата: {created_at}")
                    else:
                        print("База данных пуста.")

        # Обновление пароля
        elif choice == "3":
            print("\n=== Обновление пароля ===")
            id_input = ask_input("Введите ID (0 - назад, b - меню): ", numeric=True)
            if id_input in (None, "BREAK"): continue

            subchoice = ask_input("Ввести свой пароль (1) или сгенерировать (2)? (0 - назад, b - меню): ")
            if subchoice in (None, "BREAK"): continue

            if subchoice == "1":
                new_password = ask_input("Введите новый пароль (0 - назад, b - меню): ")
                if new_password in (None, "BREAK"): continue
                update_password_by_id(id_input, new_password, cipher)

            elif subchoice == "2":
                length = ask_input("Длина пароля: ", numeric=True, min_val=4)
                if length in (None, "BREAK"): continue
                # можно спросить типы символов, но здесь быстрый вариант:
                new_password = generate_password(length, True, True, True, True)
                update_password_by_id(id_input, new_password, cipher)
                print(f"Пароль обновлён: {new_password}")

        # Удаление паролей
        elif choice == "4":
            while True:
                print("\n=== Удаление паролей ===")
                print("1. Удалить по ID")
                print("2. Удалить по сервису")
                print("3. Очистить все")
                print("0. Назад")
                print("b. Меню")
                subchoice = input("Выберите: ").strip()

                if subchoice == "b": break
                if subchoice == "0": continue

                if subchoice == "1":
                    id_input = ask_input("Введите ID: ", numeric=True)
                    if id_input in (None, "BREAK"): break
                    delete_password_by_id(id_input)

                elif subchoice == "2":
                    service = ask_input("Введите сервис: ")
                    if service in (None, "BREAK"): break
                    delete_passwords_by_service(service)

                elif subchoice == "3":
                    confirm = input("Вы точно хотите удалить все пароли? (y/n): ").lower()
                    if confirm in ("y", "д"):
                        delete_all_passwords()
                    else:
                        print("Отмена.")

        # Экспорт
        elif choice == "5":
            key = load_or_create_key()
            cipher = Fernet(key)
            export_passwords(cipher)

        # Импорт
        elif choice == "6":
            key = load_or_create_key()
            cipher = Fernet(key)
            import_passwords(cipher)

        # Резервная копия
        elif choice == "7":
            backup_db()

        # Поиск
        elif choice == "8":
            term = input("Введите часть названия для поиска (0 - назад, b - меню): ").strip()
            if term.lower() == "b": continue
            if term == "0": continue
            search_passwords(term, cipher)

        # Завершение работы
        elif choice == "9":
            print("Завершение работы")
            break

        else:
            print("Неверный выбор.")

if __name__ == "__main__":
    main()
