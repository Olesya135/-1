import os
import sys
import sqlite3
import secrets
import string
import json
import shutil
import pyperclip
import base64
import webbrowser
from datetime import datetime
from typing import Optional, List, Dict, Any
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives import hashes
import tkinter as tk
from tkinter import simpledialog, messagebox, ttk, filedialog
from PIL import Image, ImageTk

# ---------------- Config ----------------
DB_FILE = "passwords.db"
META_FILE = "pm_meta.json"
SALT_BYTES = 16
KDF_ITERS = 200_000
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------- Utilities / Crypto ----------------
def derive_key_from_password(password: str, salt: bytes) -> bytes:
    pw = password.encode("utf-8")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=KDF_ITERS,
    )
    return base64.urlsafe_b64encode(kdf.derive(pw))

def load_meta() -> Dict[str, Any]:
    if not os.path.exists(META_FILE):
        return {}
    with open(META_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def save_meta(d: Dict[str, Any]) -> None:
    with open(META_FILE, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
    try:
        os.chmod(META_FILE, 0o600)
    except Exception:
        pass

def setup_master_password_flow() -> Fernet:
    meta = load_meta()
    root = tk.Tk()
    root.withdraw()
    if not meta.get("salt"):
        messagebox.showinfo("Первый запуск", "Необходимо задать мастер-пароль.")
        while True:
            pw = simpledialog.askstring("Мастер-пароль", "Введите мастер-пароль:", show="*")
            if pw is None:
                raise SystemExit("Мастер-пароль не задан. Выход.")
            pw2 = simpledialog.askstring("Подтвердите", "Подтвердите мастер-пароль:", show="*")
            if pw != pw2:
                messagebox.showerror("Ошибка", "Пароли не совпадают — попробуйте ещё.")
                continue
            salt = secrets.token_bytes(SALT_BYTES)
            key = derive_key_from_password(pw, salt)
            meta = {"salt": base64.b64encode(salt).decode("ascii")}
            save_meta(meta)
            return Fernet(key)
    else:
        salt = base64.b64decode(meta["salt"].encode("ascii"))
        for _ in range(3):
            pw = simpledialog.askstring("Мастер-пароль", "Введите мастер-пароль:", show="*")
            if pw is None:
                raise SystemExit("Мастер-пароль не введён. Выход.")
            key = derive_key_from_password(pw, salt)
            try:
                # Если ключ некорректный, шифратор бросит ошибку при использовании — здесь просто создаём объект
                return Fernet(key)
            except Exception:
                messagebox.showerror("Ошибка", "Неверный мастер-пароль.")
        raise SystemExit("Слишком много неверных попыток. Выход.")

# ---------------- Database ----------------
def init_db():
    conn = sqlite3.connect(DB_FILE)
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
    try:
        os.chmod(DB_FILE, 0o600)
    except Exception:
        pass

# ---------------- Core operations ----------------
def generate_password(length=16, use_lower=True, use_upper=True, use_digits=True, use_specials=True) -> str:
    chars = ""
    if use_lower: chars += string.ascii_lowercase
    if use_upper: chars += string.ascii_uppercase
    if use_digits: chars += string.digits
    if use_specials: chars += string.punctuation
    if not chars:
        raise ValueError("Нужно выбрать хотя бы один тип символов")
    return ''.join(secrets.choice(chars) for _ in range(length))

def save_password(service: str, plain_password: str, cipher: Fernet, category: Optional[str]=None) -> int:
    encrypted = cipher.encrypt(plain_password.encode()).decode()
    created_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M")
    conn = sqlite3.connect(DB_FILE)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
        (service, encrypted, category, created_at)
    )
    conn.commit()
    last_id = cursor.lastrowid
    conn.close()
    return last_id

def get_all_passwords(cipher: Fernet, order_desc=True) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    order = "DESC" if order_desc else "ASC"
    cur.execute(f"SELECT id, service, encrypted_password, category, created_at FROM passwords ORDER BY created_at {order}")
    rows = cur.fetchall()
    conn.close()
    out = []
    for r in rows:
        try:
            pwd = cipher.decrypt(r[2].encode()).decode()
        except Exception:
            pwd = "<расшифровать не удалось>"
        out.append({"id": r[0], "service": r[1], "password": pwd, "category": r[3], "created_at": r[4]})
    return out

def get_by_query(term: str, cipher: Fernet) -> List[Dict[str, Any]]:
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    like_term = f"%{term}%"
    try:
        _id = int(term)
    except Exception:
        _id = None
    if _id is not None:
        cur.execute("""SELECT id, service, encrypted_password, category, created_at 
                       FROM passwords WHERE id = ? OR service LIKE ? OR category LIKE ? OR created_at LIKE ?""",
                    (_id, like_term, like_term, like_term))
    else:
        cur.execute("""SELECT id, service, encrypted_password, category, created_at 
                       FROM passwords WHERE service LIKE ? OR category LIKE ? OR created_at LIKE ?""",
                    (like_term, like_term, like_term))
    rows = cur.fetchall()
    conn.close()
    res = []
    for r in rows:
        try:
            pwd = cipher.decrypt(r[2].encode()).decode()
        except Exception:
            pwd = "<ошибка дешифрования>"
        res.append({"id": r[0], "service": r[1], "password": pwd, "category": r[3], "created_at": r[4]})
    return res

def get_by_id(id_: int, cipher: Fernet):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT service, encrypted_password FROM passwords WHERE id=?", (id_,))
    row = cur.fetchone()
    conn.close()
    if row:
        return row[0], cipher.decrypt(row[1].encode()).decode()
    return None, None

def update_password_by_id(id_: int, new_password: str, cipher: Fernet):
    encrypted = cipher.encrypt(new_password.encode()).decode()
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("UPDATE passwords SET encrypted_password=? WHERE id=?", (encrypted, id_))
    conn.commit()
    conn.close()

def delete_password_by_id(id_: int):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM passwords WHERE id=?", (id_,))
    conn.commit()
    conn.close()

def delete_passwords_by_service(service: str):
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM passwords WHERE service=?", (service,))
    conn.commit()
    conn.close()

def delete_all_passwords(confirm_dialog=True):
    if confirm_dialog and not messagebox.askyesno("Очистка", "Вы уверены, что хотите удалить все записи?"):
        return False
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("DELETE FROM passwords")
    conn.commit()
    conn.close()
    if confirm_dialog:
        messagebox.showinfo("Очистка", "Все записи удалены.")
    return True

def try_copy_to_clipboard(text: str):
    try:
        pyperclip.copy(text)
        return True
    except Exception:
        return False

def export_passwords_to_file(cipher: Fernet, filepath: str):
    data = get_all_passwords(cipher, order_desc=False)
    with open(filepath, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    messagebox.showinfo("Экспорт", f"Экспорт завершён: {os.path.abspath(filepath)}")

def import_passwords_from_file(cipher: Fernet, filepath: str):
    with open(filepath, "r", encoding="utf-8") as f:
        data = json.load(f)
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    for item in data:
        pwd = item.get("password")
        if pwd is None:
            continue
        enc = cipher.encrypt(pwd.encode()).decode()
        cur.execute("INSERT INTO passwords (service, encrypted_password, category, created_at) VALUES (?, ?, ?, ?)",
                    (item.get("service"), enc, item.get("category"), item.get("created_at")))
    conn.commit()
    conn.close()
    messagebox.showinfo("Импорт", f"Импорт завершён: {os.path.abspath(filepath)}")

def backup_db_file() -> str:
    app_dir = APP_DIR
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = os.path.join(app_dir, f"passwords_backup_{stamp}.db")
    shutil.copy(DB_FILE, target)
    messagebox.showinfo("Бэкап", f"Создан файл: {target}")
    return target

def reencrypt_all_passwords(old_cipher: Fernet) -> Optional[Fernet]:
    """Смена мастер-пароля с пере-шифрованием всех записей."""
    # запрос нового пароля
    new_pw = simpledialog.askstring("Новый мастер-пароль", "Введите новый мастер-пароль:", show="*")
    if not new_pw:
        return None
    new_pw2 = simpledialog.askstring("Подтверждение", "Повторите новый мастер-пароль:", show="*")
    if new_pw != new_pw2:
        messagebox.showerror("Ошибка", "Пароли не совпадают.")
        return None

    # собираем все пароли в памяти
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    cur.execute("SELECT id, encrypted_password FROM passwords")
    rows = cur.fetchall()

    plain_by_id = {}
    for id_, enc in rows:
        try:
            plain_by_id[id_] = old_cipher.decrypt(enc.encode()).decode()
        except Exception:
            messagebox.showerror("Ошибка", f"Не удалось расшифровать запись id={id_}. Операция отменена.")
            conn.close()
            return None

    # генерируем новый salt и ключ
    salt = secrets.token_bytes(SALT_BYTES)
    new_key = derive_key_from_password(new_pw, salt)
    new_cipher = Fernet(new_key)

    # перешифровываем
    for id_, plain in plain_by_id.items():
        new_enc = new_cipher.encrypt(plain.encode()).decode()
        cur.execute("UPDATE passwords SET encrypted_password=? WHERE id=?", (new_enc, id_))
    conn.commit()
    conn.close()

    # сохраняем новый salt
    meta = load_meta()
    meta["salt"] = base64.b64encode(salt).decode("ascii")
    save_meta(meta)

    messagebox.showinfo("Готово", "Мастер-пароль обновлён, все записи перешифрованы.")
    return new_cipher

# ---------------- GUI ----------------
class PasswordManagerApp(tk.Tk):
    def __init__(self, cipher):
        super().__init__()
        self.cipher = cipher

        # Инициализация темы
        self.theme = load_meta().get("theme", "light")
        self.set_colors()

        self.sort_column = None
        self.sort_reverse = False

        self.title("Password Manager")
        self.geometry("950x650")

        init_db()
        self.create_widgets()
        self.apply_theme()
        self.refresh_list()

    def set_colors(self):

        if self.theme == "light":
            self.colors = {
                "bg": "#ebf3ff",
                "fg": "#212121",
                "panel": "#ffffff",
                "entry": "#e9e9ef",
                "btn_bg": "#e7eaf0",
                "btn_fg": "#222",
                "btn_active": "#2196f3",
                "border": "#2196f3",
                "link": "#0645AD",
                "table_bg": "#f3f3fa",
                "table_fg": "#222",
                "sel_bg": "#b2cdfd"
            }
        else:
            self.colors = {
                "bg": "#121212",
                "fg": "#eaeaea",
                "panel": "#222222",
                "entry": "#2b2b2b",
                "btn_bg": "#303030",
                "btn_fg": "#eaeaea",
                "btn_active": "#64B5F6",
                "border": "#64B5F6",
                "link": "#64B5F6",
                "table_bg": "#3d3d3d",
                "table_fg": "#eaeaea",
                "sel_bg": "#404bb2"
            }

    def apply_theme(self):
        self.configure(bg=self.colors["bg"])
        for widget in [self.top_frame, self.search_frame, self.buttons_frame, self.table_frame, self.bottom_frame,
                       self.footer_frame]:
            widget.configure(bg=self.colors["bg"])

        self.title_label.configure(bg=self.colors["bg"], fg=self.colors["fg"])
        self.search_entry.configure(bg=self.colors["entry"], fg=self.colors["fg"], insertbackground=self.colors["fg"])

        for btn in [self.theme_btn, self.search_btn, self.cancel_btn,
                    self.refresh_btn, self.clear_btn, *self.func_buttons]:
            btn.configure(bg=self.colors["btn_bg"], fg=self.colors["btn_fg"],
                          activebackground=self.colors["btn_active"],
                          relief=tk.RAISED, bd=1)

        style = ttk.Style()
        style.theme_use('clam')
        style.configure("Treeview",
                        background=self.colors["table_bg"],
                        fieldbackground=self.colors["table_bg"],
                        foreground=self.colors["table_fg"],
                        bordercolor=self.colors["border"],
                        borderwidth=1)
        style.configure("Treeview.Heading",
                        background=self.colors["btn_bg"],
                        foreground=self.colors["btn_fg"],
                        relief="flat")
        style.map("Treeview",
                  background=[('selected', self.colors["sel_bg"])],
                  foreground=[('selected', self.colors["table_fg"])])

        self.tree.configure(style="Treeview")

        self.footer_label.configure(bg=self.colors["bg"], fg=self.colors["fg"])
        self.link.configure(bg=self.colors["bg"], fg=self.colors["link"])

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        meta = load_meta()
        meta["theme"] = self.theme
        save_meta(meta)
        self.set_colors()
        self.apply_theme()
        self.theme_btn.config(text="🌙" if self.theme == "light" else "☀️")

    def create_widgets(self):
        self.top_frame = tk.Frame(self, bg=self.colors["bg"])
        self.top_frame.pack(fill=tk.X, pady=5, padx=8)

        # Логотип
        if getattr(sys, 'frozen', False):
            APP_DIR = sys._MEIPASS  # когда работает как exe
        else:
            APP_DIR = os.path.dirname(os.path.abspath(__file__))

        self.logo_label = tk.Label(self.top_frame, bg=self.colors["bg"], fg=self.colors["fg"])
        self.logo_label.pack(side=tk.LEFT, padx=(0, 6))
        self.logo_light_path = os.path.join(APP_DIR, "resources", "logo_light.jpg")
        self.logo_dark_path = os.path.join(APP_DIR, "resources", "logo_dark.jpg")

        self.logo_light_img = None
        self.logo_dark_img = None

        try:
            if self.theme == "light" and self.logo_dark_img is not None:
                self.logo_label.config(image=self.logo_light_img, text="")
                self.logo_label.image = self.logo_light_img
                self.logo_label.config(image='', text="🔑", font=("Segoe UI", 18))
            elif self.theme == "dark" and self.logo_dark_img is not None:
                self.logo_label.config(image=self.logo_dark_img, text="")
                self.logo_label.image = self.logo_dark_img
                self.logo_label.config(image='', text="🔑", font=("Segoe UI", 18))
            else:
                self.logo_label.config(image='', text="🔑", font=("Segoe UI", 18))
                if hasattr(self.logo_label, 'image'):
                    del self.logo_label.image
        except Exception as e:
            print(f"Ошибка загрузки логотипов: {e}")


        self.title_label = tk.Label(self.top_frame, text="Password Manager", font=("Segoe UI", 16, "bold"),
                                    bg=self.colors["bg"], fg=self.colors["fg"])
        self.title_label.pack(side=tk.LEFT)

        self.theme_btn = tk.Button(self.top_frame,
                                   text="🌙" if self.theme == "light" else "☀️",
                                   command=self.toggle_theme,
                                   bg=self.colors["btn_bg"], fg=self.colors["btn_fg"],
                                   activebackground=self.colors["btn_active"],
                                   relief=tk.RAISED, bd=1,
                                   highlightbackground="#ffe799",
                                   highlightcolor="#ffe799",
                                   highlightthickness=2)
        self.theme_btn.pack(side=tk.RIGHT, padx=10)

        # Поиск
        self.search_frame = tk.Frame(self, bg=self.colors["bg"])
        self.search_frame.pack(fill=tk.X, padx=8, pady=5)

        self.search_var = tk.StringVar()
        self.search_entry = tk.Entry(self.search_frame, textvariable=self.search_var,
                                     bg=self.colors["entry"], fg=self.colors["fg"], insertbackground=self.colors["fg"])
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(5, 0))
        self.search_entry.bind("<Return>", lambda e: self.search())

        self.search_btn = tk.Button(self.search_frame, text="поиск", command=self.search,
                                    bg=self.colors["btn_bg"], fg=self.colors["btn_fg"],
                                    activebackground=self.colors["btn_active"])
        self.search_btn.pack(side=tk.LEFT, padx=4)

        # Исправляем кнопку Cancel чтобы очищала поле и обновляла список
        self.cancel_btn = tk.Button(self.search_frame, text="Cancel",
                                    command=lambda: (self.search_var.set(""), self.refresh_list()),
                                    bg=self.colors["btn_bg"], fg="#2196f3", relief=tk.FLAT, bd=0, activebackground=self.colors["btn_active"], highlightthickness=0, cursor="hand2")
        self.cancel_btn.pack(side=tk.LEFT, padx=5)

        # Функциональные кнопки под строкой поиска (включая кнопку "+ добавить")
        self.buttons_frame = tk.Frame(self, bg=self.colors["bg"])
        self.buttons_frame.pack(fill=tk.X, padx=8, pady=5)

        self.func_buttons = []

        def make_btn(text, cmd, highlight_bg="#65b4f5", highlight_color="#65b4f5"):
            b = tk.Button(self.buttons_frame, text=text, width=12, command=cmd,
                          bg=self.colors["btn_bg"], fg=self.colors["btn_fg"],
                          activebackground=self.colors["btn_active"],
                          relief=tk.RAISED, bd=1,
                          highlightbackground=highlight_bg,
                          highlightcolor=highlight_color,
                          highlightthickness=2)
            b.pack(side=tk.LEFT, padx=5)
            self.func_buttons.append(b)
            return b

        btn_bg = "#1564bf"
        btn_color = "#1564bf"

        make_btn("➕\nДобавить", self.add_choice, "#82c785", "#82c785")
        make_btn("🚀\nПоделиться", lambda: self.share_import_choice(default_action="export"), btn_bg, btn_color)
        make_btn("📥\nПолучить", lambda: self.share_import_choice(default_action="import"), btn_bg, btn_color)
        make_btn("💾\nБэкап", backup_db_file, btn_bg, btn_color)
        make_btn("🔒\nМастер пароль", self.change_master_password, btn_bg, btn_color)

        # --- Table ---
        self.table_frame = tk.Frame(self, bg=self.colors["bg"])
        self.table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=5)

        cols = ("id", "service", "category", "created_at")
        self.tree = ttk.Treeview(self.table_frame, columns=cols, show="headings", height=15, style="Treeview")
        headings = {
            "id": "ID",
            "service": "Сервис",
            "category": "Категория",
            "created_at": "Дата"
        }
        for col in cols:
            self.tree.heading(col, text=headings[col], command=lambda c=col: self.sort_by(c))
            # ширины по умолчанию
            width = 80 if col == "id" else (220 if col in ("service", "category") else 150)
            self.tree.column(col, width=width, anchor=tk.W)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        vsb = ttk.Scrollbar(self.table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vsb.set)

        # контекстное меню
        self.action_menu = tk.Menu(self, tearoff=0)
        self.action_menu.add_command(label="Показать", command=self.show_selected_password)
        self.action_menu.add_command(label="Копировать", command=self.copy_selected_password)
        self.action_menu.add_command(label="Изменить", command=self.update_selected)
        self.action_menu.add_command(label="Удалить", command=self.delete_selected)
        self.tree.bind("<Button-3>", self.tree_dropdown)

        # двойной клик / Enter = показать
        self.tree.bind("<Double-1>", lambda e: self.show_selected_password())
        self.tree.bind("<Return>", lambda e: self.show_selected_password())

        # --- Bottom bar ---
        self.bottom_frame = tk.Frame(self, bg=self.colors["bg"])
        self.bottom_frame.pack(fill=tk.X, padx=8, pady=(5,12))

        self.refresh_btn = tk.Button(self.bottom_frame, text="🔄 Обновить", width=15, command=self.refresh_list)
        self.refresh_btn.pack(side=tk.LEFT)

        self.clear_btn = tk.Button(self.bottom_frame, text="Очистить всё", width=15,
                                   command=lambda: (delete_all_passwords(confirm_dialog=True), self.refresh_list()))
        self.clear_btn.pack(side=tk.RIGHT)

        # --- Footer ---
        self.footer_frame = tk.Frame(self, bg=self.colors["bg"])
        self.footer_frame.pack(fill=tk.X, side=tk.BOTTOM, anchor="se", padx=10, pady=(0, 5))

        self.link = tk.Label(self.footer_frame, text="напишите нам", font=("Segoe UI", 8, "underline"),
                             fg=self.colors["link"], cursor="hand2", bg=self.colors["bg"])
        self.link.bind("<Button-1>", lambda e: webbrowser.open_new("https://t.me/Olesya939"))
        self.link.pack(side=tk.RIGHT)

        self.footer_label = tk.Label(self.footer_frame, text="Сделано для души\nЕсли возникли какие-то неудобства ",
                                     font=("Segoe UI", 8), fg=self.colors["fg"], bg=self.colors["bg"],
                                     justify="right", anchor="e")
        self.footer_label.pack(side=tk.RIGHT)

    # ------- Actions -------
    def tree_dropdown(self, event):
        item_id = self.tree.identify_row(event.y)
        if item_id:
            self.tree.selection_set(item_id)
            try:
                self.action_menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.action_menu.grab_release()

    def add_choice(self):
        choice = messagebox.askyesno("Добавить", "Добавить вручную? (Да — вручную, Нет — сгенерировать)")
        if choice:
            self.add_manual()
        else:
            self.add_generate()

    def add_manual(self):
        svc = simpledialog.askstring("Сервис", "Название сервиса:")
        if not svc:
            return
        pwd = simpledialog.askstring("Пароль", "Введите пароль:", show="*")
        if not pwd:
            return
        cat = simpledialog.askstring("Категория", "Категория (опционально):")
        save_password(svc, pwd, self.cipher, category=cat)
        messagebox.showinfo("Сохранено", "Пароль сохранён.")
        self.refresh_list()

    def add_generate(self):
        svc = simpledialog.askstring("Сервис", "Название сервиса:")
        if not svc:
            return
        length = simpledialog.askinteger("Длина", "Длина пароля:", initialvalue=16, minvalue=4, maxvalue=256)
        if not length:
            return
        use_lower = messagebox.askyesno("Опции", "Использовать строчные буквы?")
        use_upper = messagebox.askyesno("Опции", "Использовать ПРОПИСНЫЕ буквы?")
        use_digits = messagebox.askyesno("Опции", "Добавить цифры?")
        use_specials = messagebox.askyesno("Опции", "Добавить спецсимволы?")
        if not any([use_lower, use_upper, use_digits, use_specials]):
            messagebox.showerror("Ошибка", "Нужно выбрать хотя бы один тип символов.")
            return
        pwd = generate_password(length, use_lower, use_upper, use_digits, use_specials)
        save_password(svc, pwd, self.cipher)
        messagebox.showinfo("Сгенерировано", f"Пароль для {svc}:\n{pwd}")
        self.refresh_list()

    def show_selected_password(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        svc, pwd = get_by_id(id_, self.cipher)
        if svc is None:
            messagebox.showerror("Ошибка", "Не удалось получить пароль")
            return
        messagebox.showinfo(svc, f"Пароль: {pwd}")

    def copy_selected_password(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        svc, pwd = get_by_id(id_, self.cipher)
        if svc is None:
            messagebox.showerror("Ошибка", "Не удалось получить пароль")
            return
        if try_copy_to_clipboard(pwd):
            messagebox.showinfo("Скопировано", "Пароль скопирован в буфер обмена.")
        else:
            messagebox.showwarning("Буфер обмена", "Не удалось скопировать пароль.")

    def update_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        new_pwd = simpledialog.askstring("Новый пароль", "Введите новый пароль:", show="*")
        if new_pwd:
            update_password_by_id(id_, new_pwd, self.cipher)
            self.refresh_list()

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            return
        id_ = self.tree.item(sel[0])["values"][0]
        if messagebox.askyesno("Удаление", "Удалить выбранный пароль?"):
            delete_password_by_id(id_)
            self.refresh_list()

    def sort_by(self, col):
        # переключатель порядка
        self.sort_reverse = not self.sort_reverse if self.sort_column == col else False
        self.sort_column = col
        self.refresh_list()

    def refresh_list(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        # Базовый порядок по дате зависит только от sort_reverse,
        # при сортировке по столбцам уже пересортируем в памяти
        data = get_all_passwords(self.cipher, order_desc=not self.sort_reverse)
        if self.sort_column:
            # сортируем по выбранному столбцу
            keyfunc = (lambda x: x["id"]) if self.sort_column == "id" else (lambda x: (x.get(self.sort_column) or ""))
            data.sort(key=keyfunc, reverse=self.sort_reverse)
        for row in data:
            self.tree.insert("", "end", values=(row["id"], row["service"], row["category"] or "", row["created_at"]))

    def search(self):
        term = self.search_var.get().strip()
        if not term:
            self.refresh_list()
            return
        data = get_by_query(term, self.cipher)
        for i in self.tree.get_children():
            self.tree.delete(i)
        for row in data:
            self.tree.insert("", "end", values=(row["id"], row["service"], row["category"] or "", row["created_at"]))

    def share_import_choice(self, default_action: Optional[str]=None):

        def do_export():
            fp = filedialog.asksaveasfilename(defaultextension=".json",
                                              filetypes=[("JSON files","*.json")],
                                              initialdir=APP_DIR)
            if fp:
                export_passwords_to_file(self.cipher, fp)

        def do_import():
            fp = filedialog.askopenfilename(filetypes=[("JSON files","*.json")],
                                            initialdir=APP_DIR)
            if fp:
                import_passwords_from_file(self.cipher, fp)
                self.refresh_list()

        if default_action == "export":
            do_export()
            return
        if default_action == "import":
            do_import()
            return

        # если действие не задано — спросим
        yes_export = messagebox.askyesno("Экспорт или импорт",
                                         "Вы хотите ЭКСПОРТИРОВАТЬ? (Да — экспорт, Нет — импорт)")
        if yes_export:
            do_export()
        else:
            do_import()

    def change_master_password(self):
        new_cipher = reencrypt_all_passwords(self.cipher)
        if new_cipher is not None:
            self.cipher = new_cipher

# Запуск приложения
def main():
    cipher = setup_master_password_flow()
    app = PasswordManagerApp(cipher)
    app.mainloop()

if __name__ == "__main__":
    main()