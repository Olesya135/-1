import os
from PIL import Image, ImageTk
import tkinter as tk

APP_DIR = os.path.dirname(os.path.abspath(__file__))
logo_path = os.path.join(APP_DIR, "resources", "logo_light.jpg")

root = tk.Tk()
frame = tk.Frame(root)
frame.pack()

if os.path.isfile(logo_path):
    try:
        pil_image = Image.open(logo_path)
        pil_image = pil_image.resize((40, 40), Image.Resampling.LANCZOS)

        # сохраняем, чтобы GC не удалил
        logo_img = ImageTk.PhotoImage(pil_image)
        label = tk.Label(frame, image=logo_img)
        label.image = logo_img  # 🔑 дополнительная защита от удаления
        label.pack()
    except Exception as e:
        print(f"Ошибка загрузки логотипа: {e}")
else:
    print("Файл не найден:", logo_path)

root.mainloop()
