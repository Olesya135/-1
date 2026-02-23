import sqlite3
import secrets
import string
import os
from kivy.app import App
from kivy.lang import Builder
from kivy.uix.screenmanager import ScreenManager, Screen
from cryptography.fernet import Fernet

DB_NAME = "passwords.db"
KEY_FILE = "secret.key"

def load_or_create_key():
    if not os.path.exists(KEY_FILE):
        key = Fernet.generate_key()
        with open(KEY_FILE, "wb") as f:
            f.write(key)
    else:
        with open(KEY_FILE, "rb") as f:
            key = f.read()
    return key

key = load_or_create_key()
cipher = Fernet(key)

def init_db():
    conn = sqlite3.connect(DB_NAME)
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

def generate_password(length, use_lower, use_upper, use_digits, use_specials):
    chars = ""
    if use_lower:
        chars += string.ascii_lowercase
    if use_upper:
        chars += string.ascii_uppercase
    if use_digits:
        chars += string.digits
    if use_specials:
        chars += string.punctuation
    if not chars:
        raise ValueError("Выберите хотя бы один тип символов")
    return ''.join(secrets.choice(chars) for _ in range(length))

class MenuScreen(Screen):
    pass

class CreateScreen(Screen):
    def generate_and_save(self):
        service = self.ids.service_input.text
        try:
            length = int(self.ids.length_input.text)
            pwd = generate_password(
                length,
                self.ids.lowercase.active,
                self.ids.uppercase.active,
                self.ids.digits.active,
                self.ids.specials.active
            )
            encrypted = cipher.encrypt(pwd.encode()).decode()
            conn = sqlite3.connect(DB_NAME)
            cursor = conn.cursor()
            cursor.execute("INSERT INTO passwords (service, encrypted_password) VALUES (?, ?)", (service, encrypted))
            conn.commit()
            conn.close()
            self.ids.output_label.text = f"Сохранён: {pwd}"
        except Exception as e:
            self.ids.output_label.text = f"Ошибка: {str(e)}"

class PasswordApp(App):
    def build(self):
        init_db()
        return Builder.load_file("main.kv")

sm = ScreenManager()
sm.add_widget(MenuScreen(name='menu'))
sm.add_widget(CreateScreen(name='create'))

if __name__ == '__main__':
    PasswordApp().run()
