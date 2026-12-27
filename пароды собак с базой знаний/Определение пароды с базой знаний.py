import sqlite3

conn = sqlite3.connect("dogs.db")
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS dogs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    breed TEXT,
    size TEXT,
    wool TEXT,
    color TEXT,
    ears TEXT
)
""")
conn.commit()
def add_dog():
    breed = input('название породы').strip()
    size= input('размер').strip().lower()
    wool= input('шерсть').strip().lower()
    color = input('окрас').strip().lower()
    ears = input('уши').strip().lower()

    cursor.execute("""
    INSERT INTO dogs (breed, size, wool, color, ears)
    VALUES (?, ?, ?, ?, ?)
    """, (breed, size, wool, color, ears))
    conn.commit()
    print('порода успешно добавлена')

def show_dogs():
    cursor.execute("SELECT * FROM dogs")
    for dog in cursor.fetchall():
        print(*dog, sep=" | ")

def find_dog():
    size = input("Размер: ").strip().lower()
    wool = input("Шерсть: ").strip().lower()
    color = input("Окрас: ").strip().lower()
    ears = input("Уши: ").strip().lower()
    cursor.execute("SELECT * FROM dogs")
    dogs = cursor.fetchall()
    results = []
    for dog in dogs:
        score = 0
        if size and size== dog[2]:
            score +=1
        if wool and wool == dog[3]:
            score += 1
        if color and color == dog[4]:
            score += 1
        if ears and ears == dog[5]:
            score += 1
        if score>0:
            results.append((dog[1],score))
    results.sort(key=lambda x: x[1], reverse=True)
    if results:
        print("\nРезультаты поиска:")
        for breed, score in results:
            print(f"{breed} — совпадений: {score}")
    else:
        print("Совпадений не найдено.")
while True:
    print("\n=== Определение породы собаки ===")
    print("1. Добавить породу")
    print("2. Найти породу")
    print("3. Показать базу знаний")
    print("0. Выход")
    choice=input("выберите действие:")
    if choice == "1":
        add_dog()
    elif choice == "2":
        find_dog()
    elif choice == "3":
        show_dogs()
    elif choice == "0":
        break
    else:
        print("Неверный выбор!")
conn.close()

