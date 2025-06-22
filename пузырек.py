a=input('введи числа через прбел: ')

#преобразование строки в числа
b = [int(x) for x in a.split()]

def bubble(b):
    n = len(b)
    for i in range(n):
        for j in range(0, n - 1 - i):
            if b[j] > b[j + 1]:
                b[j], b[j + 1] = b[j + 1], b[j]

# сортировка по возрастанию
bubble(b)
print(b)