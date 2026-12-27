import random
import string
from tkinter import *
from tkinter.messagebox import showinfo, showerror
def generate():
    # Собираем все возможные символы в один список
    characters = []
    if include_lowercase.get():
        characters.extend(string.ascii_lowercase)  # Все буквы в нижнем регистре
    if include_uppercase.get():
        characters.extend(string.ascii_uppercase)  # Все буквы в верхнем регистре
    if include_numbers.get():
        characters.extend(string.digits)  # Все цифры
    if include_special.get():
        # Расширенный набор спецсимволов
        special_chars = '!@#$%^&*()_+-=[]{}|;:,.<>?'
        characters.extend(special_chars)
    # Проверяем, что хоть один пункт выбран
    if not characters:
        showerror("Ошибка", "Пожалуйста, выберите хотя бы один тип символов!")
        return
    # Проверяем корректность длины пароля
    try:
        length = passlen.get()
        if length <= 0:
            showerror("Ошибка", "Длина пароля должна быть положительным числом!")
            return
    except TclError:
        showerror("Ошибка", "Введите корректное число для длины пароля!")
        return
    # Генерируем пароль
    password = ''.join(random.choice(characters) for _ in range(length))
    passstr.set(password)
def copy_to_clipboard():
    # Копируем пароль в буфер обмена
    root.clipboard_clear()
    root.clipboard_append(passstr.get())
    showinfo("Успех", "Пароль скопирован в буфер обмена!")
# Создаем главное окно
root = Tk()
root.geometry("450x450")
root.title("Генератор паролей")
root.resizable(False, False)  # Запрещаем изменение размера

# Переменные для хранения данных
passstr = StringVar()
passlen = IntVar(value=8)  # Устанавливаем длину по умолчанию
include_lowercase = BooleanVar(value=True)
include_uppercase = BooleanVar(value=True)
include_numbers = BooleanVar(value=True)
include_special = BooleanVar(value=True)

# Создаем и размещаем виджеты
Label(root, text="Генератор паролей", font="calibri 20 bold").pack(pady=15)

# Поле для ввода длины пароля
length_frame = Frame(root)
length_frame.pack(pady=5)
Label(length_frame, text="Длина пароля:").pack(side=LEFT)
Entry(length_frame, textvariable=passlen, width=5).pack(side=LEFT, padx=5)

# Фрейм для чекбоксов с отступами
check_frame = Frame(root)
check_frame.pack(pady=10, padx=20, fill='x')

Checkbutton(check_frame, text="Включить строчные буквы (a-z)",
            variable=include_lowercase).pack(anchor=W, pady=2)
Checkbutton(check_frame, text="Включить заглавные буквы (A-Z)",
            variable=include_uppercase).pack(anchor=W, pady=2)
Checkbutton(check_frame, text="Включить цифры (0-9)",
            variable=include_numbers).pack(anchor=W, pady=2)
Checkbutton(check_frame, text="Включить спецсимволы (!@#$% и др.)",
            variable=include_special).pack(anchor=W, pady=2)

# Кнопка генерации
Button(root, text="Сгенерировать пароль", command=generate,
       bg='#4CAF50', fg='white', font=('Arial', 10, 'bold')).pack(pady=15)

# Поле с паролем и кнопка копирования
result_frame = Frame(root)
result_frame.pack(pady=10)

Entry(result_frame, textvariable=passstr, width=30, font=('Arial', 12),
      state='readonly', readonlybackground='white').pack(side=LEFT, padx=5)
Button(result_frame, text="Копировать", command=copy_to_clipboard,
       bg='#2196F3', fg='white').pack(side=LEFT, padx=5)

root.mainloop()