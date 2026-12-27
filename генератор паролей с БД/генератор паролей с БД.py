import sqlite3
import secrets
import string
from cryptography.fernet import Fernet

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
            encrypted_password TEXT NOT NULL
        )
    """)
    conn.commit()
    conn.close()

# Генерация пароля

def generate_password(length, use_lower, use_upper, use_digits, use_specials):
    characters = ''
    if use_lower:
        characters += string.ascii_lowercase
    if use_upper:
        characters += string.ascii_uppercase
    if use_digits:
        characters += string.digits
    if use_specials:
        characters += string.punctuation

    if not characters:
        raise ValueError("Вы должны выбрать хотя бы один тип символов!")

    return ''.join(secrets.choice(characters) for _ in range(length))

# Сохранение пароля

def save_password(service, plain_password, cipher):
    encrypted = cipher.encrypt(plain_password.encode()).decode()
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("INSERT INTO passwords (service, encrypted_password) VALUES (?, ?)", (service, encrypted))
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    print(f" Пароль для {service} сохранён с ID {last_id}!")

# Получение пароля

def get_password_by_service(service, cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("SELECT id, encrypted_password FROM passwords WHERE service = ?", (service,))
    rows = cursor.fetchall()
    conn.close()
    if rows:
        results = []
        for row in rows:
            id_, encrypted = row
            decrypted = cipher.decrypt(encrypted.encode()).decode()
            results.append((id_, decrypted))
        return results
    else:
        return []


# Обновления пароля

def update_password_by_id(id_, new_password, cipher):
    conn = sqlite3.connect("passwords.db")
    encrypted = cipher.encrypt(new_password.encode()).decode()
    cursor = conn.cursor()
    cursor.execute("UPDATE passwords SET encrypted_password = ? WHERE id = ?", (encrypted, id_))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected > 0

# Получить пароль по ID

def get_password_by_id(id_, cipher):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("SELECT service, encrypted_password FROM passwords WHERE id = ?", (id_,))
    row = cursor.fetchone()
    conn.close()
    if row:
        service, encrypted = row
        decrypted = cipher.decrypt(encrypted.encode()).decode()
        return service, decrypted
    else:
        return None, None

# Удаление по ID

def delete_password_by_id(id_):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM passwords WHERE id = ?", (id_,))
    conn.commit()
    affected = cursor.rowcount # количество удалённых строк
    conn.close()
    return affected > 0

# Удаление по сервису

def delete_passwords_by_service(service):
    conn = sqlite3.connect("passwords.db")
    cursor = conn.cursor()
    cursor.execute("DELETE FROM passwords WHERE service = ?", (service,))
    conn.commit()
    affected = cursor.rowcount
    conn.close()
    return affected # количество удалённых строк

# Основной интерфейс

def main():
    key = load_or_create_key()
    cipher = Fernet(key)
    init_db()
    while True:
        print("\n=== Меню управления паролями ===")
        print("1. Создать и сохранить новый пароль")
        print("2. Получить пароль по названию сервиса")
        print("3. Получить пароль по ID")
        print("4. Обновить (перегенерировать) пароль по ID")
        print("5. Удалить существующий пароль")
        print("6. Завершить работу приложения")
        choice = input("Выберите действие (1/2/3/4/5/6): ").strip()

        if choice == "1":
            service = input("Введите название сервиса (Gmail, Github и тд.): ")
            length = int(input("Длина пароля: "))
            use_lower = input("Использовать строчные буквы? (y/n): ").lower() == 'y' or 'н'
            use_upper = input("Использовать ПРОПИСНЫЕ буквы? (y/n): ").lower() == 'y' or 'н'
            use_digits = input("Добавить цифры? (y/n): ").lower() == 'y' or 'н'
            use_specials = input("Добавить спецсимволы? (y/n): ").lower() == 'y' or 'н'

            try:
                password = generate_password(length, use_lower, use_upper, use_digits, use_specials)
                print(f" Сгенерированный пароль: {password}")
                save_password(service, password, cipher)
            except ValueError as ve:
                print(" Ошибка:", ve)


        elif choice == "2":
            service = input("Введите название сервиса: ")
            results = get_password_by_service(service, cipher)
            if results:
                print(f" Найдено {len(results)} паролей для сервиса '{service}':")

                for id_, pwd in results:
                    print(f"  ID {id_}: {pwd}")
            else:
                print(" Пароли для этого сервиса не найдены.")


        elif choice == "3":
            id_input = input("Введите ID: ")
            if id_input.isdigit():
                service, pwd = get_password_by_id(int(id_input), cipher)
                if pwd:
                    print(f" Пароль для {service} (ID {id_input}): {pwd}")
                else:
                    print(" Запись с таким ID не найдена.")
            else:
                print(" ID должно быть числом.")

        elif choice == "4":
            id_input = input("Введите ID пароля, который хотите обновить: ")
            if id_input.isdigit():
                id_ = int(id_input)
                print("Введите параметры нового пароля:")
                length = int(input("Длина пароля: "))
                use_lower = input("Использовать строчные буквы? (y/n): ").lower() == 'y' or 'н'
                use_upper = input("Использовать ПРОПИСНЫЕ буквы? (y/n): ").lower() == 'y' or 'н'
                use_digits = input("Добавить цифры? (y/n): ").lower() == 'y' or 'н'
                use_specials = input("Добавить спецсимволы? (y/n): ").lower() == 'y' or 'н'

                try:
                    new_password = generate_password(length, use_lower, use_upper, use_digits, use_specials)
                    success = update_password_by_id(id_, new_password, cipher)
                    if success:
                        print(f" Пароль для ID {id_} обновлён: {new_password}")
                    else:
                        print(" Не удалось найти запись с таким ID.")
                except ValueError as ve:
                    print(" Ошибка:", ve)
            else:
                print(" ID должно быть числом.")

        elif choice == "5":
            subchoice = input("Удалить по (1) ID или (2) названию сервиса? ").strip()
            if subchoice == "1":
                id_input = input("Введите ID: ")
                if id_input.isdigit():
                    success = delete_password_by_id(int(id_input))
                    if success:
                        print(" Пароль успешно удалён.")
                    else:
                        print(" Запись с таким ID не найдена.")
                else:
                    print(" ID должно быть числом.")

            elif subchoice == "2":
                service = input("Введите точное название сервиса: ")
                deleted = delete_passwords_by_service(service)
                if deleted > 0:
                    print(f" Удалено {deleted} запись(ей) для сервиса '{service}'.")
                else:
                    print(" Записей с таким названием сервиса не найдено.")

            else:
                print(" Неверный выбор.")

        elif choice == "6":
            print(" Завершение работы")
            break

        else:
            print(" Неверный выбор.")

if __name__ == "__main__":
    main()
