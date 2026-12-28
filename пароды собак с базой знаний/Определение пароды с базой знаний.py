import sqlite3

conn = sqlite3.connect("diagnoses.db")
cursor = conn.cursor()
cursor.execute("""
CREATE TABLE IF NOT EXISTS diagnoses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    disease TEXT,
    symptom1 TEXT,
    symptom2 TEXT,
    symptom3 TEXT,
    symptom4 TEXT
)
""")
conn.commit()

def add_diagnosis():
    disease = input("Название диагноза: ").strip()
    symptom1 = input("Температура: ").strip().lower()
    symptom2 = input("Кашель: ").strip().lower()
    symptom3 = input("Усталость: ").strip().lower()
    symptom4 = input("Насморк: ").strip().lower()

    cursor.execute("""
    INSERT INTO diagnoses (disease, symptom1, symptom2, symptom3, symptom4)
    VALUES (?, ?, ?, ?, ?)
    """, (disease, symptom1, symptom2, symptom3, symptom4))
    conn.commit()
    print("Диагноз успешно добавлен")

def show_diagnoses():
    cursor.execute("SELECT * FROM diagnoses")
    for diagnosis in cursor.fetchall():
        print(*diagnosis, sep=" | ")

def find_diagnosis():
    print("Введите до 4 симптомов. Если симптомов меньше, оставьте поля пустыми.")
    symptom1 = input("Температура: ").strip().lower()
    symptom2 = input("Кашель: ").strip().lower()
    symptom3 = input("Усталость: ").strip().lower()
    symptom4 = input("Насморк: ").strip().lower()

    cursor.execute("SELECT * FROM diagnoses")
    diagnoses = cursor.fetchall()

    results = []
    for diagnosis in diagnoses:
        score = 0

        if symptom1 and symptom1 == diagnosis[2]:
            score += 1
        if symptom2 and symptom2 == diagnosis[3]:
            score += 1
        if symptom3 and symptom3 == diagnosis[4]:
            score += 1
        if symptom4 and symptom4 == diagnosis[5]:
            score += 1
        if score > 0:
            results.append((diagnosis[1], score))

    results.sort(key=lambda x: x[1], reverse=True)

    if results:
        print("\nВероятные диагнозы:")
        for disease, score in results:
            print(f"{disease} — совпадений: {score}")
    else:
        print("Совпадений не найдено.")

while True:
    print("\n=== Подбор вероятных диагнозов ===")
    print("1. Добавить диагноз")
    print("2. Найти диагноз по симптомам")
    print("3. Показать базу знаний")
    print("0. Выход")

    choice = input("Выберите действие: ")

    if choice == "1":
        add_diagnosis()
    elif choice == "2":
        find_diagnosis()
    elif choice == "3":
        show_diagnoses()
    elif choice == "0":
        break
    else:
        print("Неверный выбор!")

conn.close()
