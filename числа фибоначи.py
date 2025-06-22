a, b = 1, 1
for i in range(1, 101):
    print(f"F({i}) = {a}")
    a, b = b, a + b
