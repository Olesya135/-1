import os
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

# ---------------- Config ----------------
DB_FILE = "passwords.db"
META_FILE = "pm_meta.json"     # хранит соль
SALT_BYTES = 16
KDF_ITERS = 200_000            # разумный компромисс
APP_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------- Utilities / Crypto ----------------
def derive_key_from_password(password: str, salt: bytes) -> bytes:
    """PBKDF2 -> 32 bytes -> urlsafe_b64 -> Fernet key"""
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
    """Запрашивает/создаёт мастер-пароль и возвращает Fernet(cipher)."""
    meta = load_meta()
    if not meta.get("salt"):
        root = tk.Tk()
        root.withdraw()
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
        root = tk.Tk()
        root.withdraw()
        for _ in range(3):
            pw = simpledialog.askstring("Мастер-пароль", "Введите мастер-пароль:", show="*")
            if pw is None:
                raise SystemExit("Мастер-пароль не введён. Выход.")
            key = derive_key_from_password(pw, salt)
            try:
                # попытка создать Fernet — если ключ валиден, работаем
                Fernet(key)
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
    created_at = datetime.utcnow().strftime("%Y-%m-%d %H:%M")  # до минут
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
    """Ищет по id (точно), сервису (часть), категории (часть), времени (часть)."""
    conn = sqlite3.connect(DB_FILE)
    cur = conn.cursor()
    like_term = f"%{term}%"
    # если term целиком цифры — позволит поиск по ID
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
        if pwd is None: continue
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

# ---------------- UI helpers ----------------
def try_copy_to_clipboard(text: str):
    try:
        pyperclip.copy(text)
        return True
    except Exception:
        return False

# ---------------- The GUI App ----------------
class PasswordManagerApp(tk.Tk):
    def __init__(self, cipher: Fernet):
        super().__init__()
        self.title("Password Manager")
        self.geometry("900x650")
        self.cipher = cipher
        self.sort_column = None
        self.sort_reverse = False

        # стиль — добавляем тёмную тему (опционально)
        self.style = ttk.Style(self)
        self._setup_themes()

        init_db()
        self.create_widgets()
        self.refresh_list()

    def _setup_themes(self):
        # Простая "тёмная" палитра для ttk (не все виджеты могут точно принять)
        try:
            self.style.theme_use('clam')
        except Exception:
            pass
        # Пара кастомных цветов
        DARK_BG = "#2b2b2b"
        DARK_FG = "#eaeaea"
        ACCENT = "#4aa3ff"
        self.configure(bg=DARK_BG)
        self.style.configure("TFrame", background=DARK_BG)
        self.style.configure("TLabel", background=DARK_BG, foreground=DARK_FG)
        self.style.configure("TButton", background=DARK_BG, foreground=DARK_FG)
        self.style.configure("Treeview", background="#1f1f1f", foreground=DARK_FG, fieldbackground="#1f1f1f")
        self.style.map("TButton", background=[('active', ACCENT)])
        # entry
        self.style.configure("TEntry", fieldbackground="#3a3a3a", foreground=DARK_FG)

    def create_widgets(self):
        # top frame
        container = ttk.Frame(self)
        container.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # header row with emoji buttons (top-right), title left
        header = ttk.Frame(container)
        header.pack(fill=tk.X)

        title = ttk.Label(header, text="Password Manager", font=("Segoe UI", 16, "bold"))
        title.pack(side=tk.LEFT, anchor=tk.W)

        # icons row (right)
        icons_frame = ttk.Frame(header)
        icons_frame.pack(side=tk.RIGHT, anchor=tk.E)
        icon_buttons = [
            ("➕\nДобавить", self.add_choice),
            ("🗂\nКатегории", self._dummy),
            ("🔐\nШифрование", self._dummy),
            ("📤\nЭкспорт", lambda: self.share_import_choice(default_action="export")),
            ("📥\nИмпорт", lambda: self.share_import_choice(default_action="import")),
            ("💾\nБэкап", backup_db_file),
        ]
        for (label, cmd) in icon_buttons:
            b = ttk.Button(icons_frame, text=label, width=10, command=cmd)
            b.pack(side=tk.LEFT, padx=3)

        # Add button before search (left) as requested
        add_row = ttk.Frame(container)
        add_row.pack(fill=tk.X, pady=(8, 0))
        add_btn = ttk.Button(add_row, text="➕ Добавить", command=self.add_choice)
        add_btn.pack(side=tk.LEFT, padx=(0, 6))

        # Search area (after add button)
        search_fr = ttk.Frame(add_row)
        search_fr.pack(side=tk.LEFT, fill=tk.X, expand=True)
        # placeholder icon
        lbl_icon = ttk.Label(search_fr, text="🔍")
        lbl_icon.pack(side=tk.LEFT, padx=(0,4))
        # Combobox for autocomplete (services + categories)
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(search_fr, textvariable=self.search_var)
        self.search_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.search_entry.bind("<Return>", lambda e: self.search())
        # Clear button — крестик внутри search area
        clear_btn = ttk.Button(search_fr, text="❌", width=3, command=self._clear_search)
        clear_btn.pack(side=tk.LEFT, padx=(4,0))
        # Filters: category combobox, date filter, sort order
        filt_fr = ttk.Frame(add_row)
        filt_fr.pack(side=tk.RIGHT, padx=(8,0))
        self.category_filter = ttk.Combobox(filt_fr, values=["(все)"], state="readonly", width=14)
        self.category_filter.set("(все)")
        self.category_filter.pack(side=tk.LEFT, padx=(0,4))
        self.category_filter.bind("<<ComboboxSelected>>", lambda e: self.apply_filters())

        self.sort_filter = ttk.Combobox(filt_fr, values=["По дате ↓","По дате ↑","По сервису A→Z","По сервису Z→A"], state="readonly", width=16)
        self.sort_filter.set("По дате ↓")
        self.sort_filter.pack(side=tk.LEFT, padx=(4,0))
        self.sort_filter.bind("<<ComboboxSelected>>", lambda e: self.apply_filters())

        # Table area
        table_frame = ttk.Frame(container)
        table_frame.pack(fill=tk.BOTH, expand=True, pady=(8,0))

        cols = ("id","service","category","created")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings")
        # headings with click sortable
        self.tree.heading("id", text="ID", command=lambda: self.sort_by("id"))
        self.tree.heading("service", text="Сервис", command=lambda: self.sort_by("service"))
        self.tree.heading("category", text="Категория", command=lambda: self.sort_by("category"))
        self.tree.heading("created", text="Создано (UTC)", command=lambda: self.sort_by("created"))
        self.tree.column("id", width=60, anchor=tk.CENTER)
        self.tree.column("service", width=330)
        self.tree.column("category", width=160)
        self.tree.column("created", width=150)
        self.tree.bind("<Double-1>", self.on_tree_double)

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(table_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        table_frame.grid_rowconfigure(0, weight=1)
        table_frame.grid_columnconfigure(0, weight=1)

        # Right vertical buttons area (moved to top region but keep them here stacked)
        right_frame = ttk.Frame(container)
        right_frame.pack(fill=tk.X, pady=(8,0))
        btns = [
            ("Показать пароль", self.show_selected_password),
            ("Копировать пароль", self.copy_selected_password),
            ("Обновить пароль", self.update_selected),
            ("Удалить", self.delete_selected),
            ("Очистить всё", lambda: delete_all_passwords(confirm_dialog=True)),
            ("Поделиться/Получить", self.share_import_choice),
            ("Резервная копия", backup_db_file),
        ]
        for txt, cmd in btns:
            ttk.Button(right_frame, text=txt, command=cmd).pack(side=tk.LEFT, padx=4, pady=4)

        # Bottom area: update button full width
        bottom = ttk.Frame(container)
        bottom.pack(fill=tk.X, pady=(12,4))
        ttk.Button(bottom, text="Обновить список", command=self.refresh_list).pack(side=tk.LEFT)

        # footer
        footer = ttk.Frame(self)
        footer.pack(side=tk.BOTTOM, fill=tk.X)
        footer_label = ttk.Label(footer, text="Сделано для души — напишите нам: ", font=("Segoe UI", 8))
        footer_label.pack(side=tk.RIGHT)
        tg_link = tk.Label(footer, text="написать", fg="#4aa3ff", cursor="hand2", font=("Segoe UI", 8, "underline"))
        tg_link.pack(side=tk.RIGHT, padx=(0,8))
        tg_link.bind("<Button-1>", lambda e: webbrowser.open_new("https://t.me/Olesya939"))

    # ------------- Add / Update / Delete -------------
    def add_choice(self):
        choice = messagebox.askquestion("Добавить", "Добавить вручную (Yes) или сгенерировать (No)?")
        if choice == "yes":
            self.add_manual()
        else:
            self.add_generate()

    def add_manual(self):
        svc = simpledialog.askstring("Сервис", "Название сервиса:")
        if not svc:
            return
        pwd = simpledialog.askstring("Пароль", "Введите пароль (пусто — отмена):", show="*")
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
        cat = simpledialog.askstring("Категория", "Категория (опционально):")
        save_password(svc, pwd, self.cipher, category=cat)
        if messagebox.askyesno("Сгенерировано", f"Пароль: {pwd}\n\nСкопировать в буфер?"):
            if not try_copy_to_clipboard(pwd):
                messagebox.showwarning("Буфер", "Не удалось скопировать в буфер.")
        self.refresh_list()

    def update_selected(self):
        sid = self.get_selected_id()
        if sid is None:
            messagebox.showinfo("Выбор", "Выберите запись.")
            return
        choice = messagebox.askquestion("Обновить", "Обновить вручную (Yes) или сгенерировать (No)?")
        if choice == "yes":
            new = simpledialog.askstring("Новый пароль", "Введите новый пароль:", show="*")
            if not new:
                return
        else:
            # спрашиваем те же параметры как при создании
            length = simpledialog.askinteger("Длина", "Длина пароля:", initialvalue=16, minvalue=4, maxvalue=256)
            if not length:
                return
            use_lower = messagebox.askyesno("Опции", "Использовать строчные буквы?")
            use_upper = messagebox.askyesno("Опции", "Использовать ПРОПИСНЫЕ буквы?")
            use_digits = messagebox.askyesno("Опции", "Добавить цифры?")
            use_specials = messagebox.askyesno("Опции", "Добавить спецсимволы?")
            new = generate_password(length, use_lower, use_upper, use_digits, use_specials)
            if messagebox.askyesno("Сгенерировано", f"Новый пароль: {new}\n\nСкопировать в буфер?"):
                if not try_copy_to_clipboard(new):
                    messagebox.showwarning("Буфер", "Не удалось скопировать в буфер.")
        update_password_by_id(sid, new, self.cipher)
        messagebox.showinfo("Готово", "Пароль обновлён.")
        self.refresh_list()

    def delete_selected(self):
        sid = self.get_selected_id()
        if sid is None:
            messagebox.showinfo("Выбор", "Выберите запись.")
            return
        if not messagebox.askyesno("Удаление", f"Удалить запись ID {sid}?"):
            return
        delete_password_by_id(sid)
        self.refresh_list()

    # ------------- show / copy -------------
    def show_selected_password(self):
        sid = self.get_selected_id()
        if sid is None:
            messagebox.showinfo("Выбор", "Выберите запись.")
            return
        svc, pwd = get_by_id(sid, self.cipher)
        if pwd is None:
            messagebox.showerror("Ошибка", "Не найдено.")
            return
        messagebox.showinfo("Пароль", f"{svc}\n\n{pwd}")

    def copy_selected_password(self):
        sid = self.get_selected_id()
        if sid is None:
            messagebox.showinfo("Выбор", "Выберите запись.")
            return
        svc, pwd = get_by_id(sid, self.cipher)
        if pwd is None:
            messagebox.showerror("Ошибка", "Не найдено.")
            return
        if try_copy_to_clipboard(pwd):
            messagebox.showinfo("Скопировано", "Пароль скопирован в буфер обмена.")
        else:
            messagebox.showwarning("Буфер", "Не удалось скопировать в буфер обмена.")

    # ------------- Export / Import / Share -------------
    def share_import_choice(self, default_action: Optional[str]=None):
        """Объединённая кнопка: экспорт/импорт."""
        if default_action == "export":
            fp = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                export_passwords_to_file(self.cipher, fp)
            return
        if default_action == "import":
            fp = filedialog.askopenfilename(filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                import_passwords_from_file(self.cipher, fp)
                self.refresh_list()
            return

        choice = messagebox.askquestion("Действие", "Экспорт (Yes) или импорт (No)?")
        if choice == "yes":
            fp = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                export_passwords_to_file(self.cipher, fp)
        else:
            fp = filedialog.askopenfilename(filetypes=[("JSON files","*.json")], initialdir=APP_DIR)
            if fp:
                import_passwords_from_file(self.cipher, fp)
                self.refresh_list()

    # ------------- Search / Filters / Refresh -------------
    def _clear_search(self):
        self.search_var.set("")
        self.category_filter.set("(все)")
        self.sort_filter.set("По дате ↓")
        self.refresh_list()

    def get_selected_id(self) -> Optional[int]:
        sel = self.tree.selection()
        if not sel:
            return None
        vals = self.tree.item(sel[0], "values")
        try:
            return int(vals[0])
        except Exception:
            return None

    def search(self):
        term = self.search_var.get().strip()
        if not term:
            self.refresh_list()
            return
        results = get_by_query(term, self.cipher)
        # размещаем найденные вверху: сначала удаляем все и вставляем найденные, затем остальные
        all_rows = get_all_passwords(self.cipher, order_desc=True)
        matched_ids = {r["id"] for r in results}
        others = [r for r in all_rows if r["id"] not in matched_ids]
        rows = results + others
        self._fill_tree(rows)

    def apply_filters(self):
        # Соберём базовый список и применим фильтры локально
        rows = get_all_passwords(self.cipher, order_desc=True)
        cat = self.category_filter.get()
        if cat and cat != "(все)":
            rows = [r for r in rows if r["category"] and r["category"].lower() == cat.lower()]
        # сортировка по combobox
        s = self.sort_filter.get()
        if s == "По дате ↑":
            rows.sort(key=lambda r: r["created_at"] or "", reverse=False)
        elif s == "По дате ↓":
            rows.sort(key=lambda r: r["created_at"] or "", reverse=True)
        elif s == "По сервису A→Z":
            rows.sort(key=lambda r: (r["service"] or "").lower())
        elif s == "По сервису Z→A":
            rows.sort(key=lambda r: (r["service"] or "").lower(), reverse=True)
        self._fill_tree(rows)

    def refresh_list(self):
        # обновить доп. данные (autocomplete sources)
        rows = get_all_passwords(self.cipher, order_desc=True)
        # обновляем список категорий для фильтра/autocomplete
        cats = sorted({r["category"] for r in rows if r.get("category")})
        self.category_filter['values'] = ["(все)"] + cats
        # наполняем tree
        self._fill_tree(rows)

    def _fill_tree(self, rows: List[Dict[str, Any]]):
        self.tree.delete(*self.tree.get_children())
        for r in rows:
            created = (r["created_at"] or "")[:16]  # до минут
            self.tree.insert("", tk.END, values=(r["id"], r["service"], r["category"] or "", created))

    # ------------- Sort by clicking heading -------------
    def sort_by(self, col: str):
        # Получаем текущие строки, сортируем и переставляем
        items = [(self.tree.set(k, col), k) for k in self.tree.get_children("")]
        # определяем тип: целое или строка
        try:
            items.sort(key=lambda t: int(t[0]) if t[0] != "" else -1, reverse=self.sort_column==col and not self.sort_reverse)
        except Exception:
            items.sort(key=lambda t: t[0].lower() if isinstance(t[0], str) else t[0],
                       reverse=self.sort_column==col and not self.sort_reverse)
        for index, (_, k) in enumerate(items):
            self.tree.move(k, '', index)
        if self.sort_column == col:
            self.sort_reverse = not self.sort_reverse
        else:
            self.sort_column = col
            self.sort_reverse = False

    def on_tree_double(self, event):
        self.show_selected_password()

    def _dummy(self):
        messagebox.showinfo("Инфо", "Функция временно не реализована в макете.")

# ---------------- Run ----------------
def main():
    init_db()
    cipher = setup_master_password_flow()
    app = PasswordManagerApp(cipher)
    app.mainloop()

if __name__ == "__main__":
    main()
