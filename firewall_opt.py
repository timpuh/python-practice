import random, time

# перевод ip-адреса в число и обратно через сдвиги
def ip_to_int(s):
    a, b, c, d = (int(x) for x in s.split("."))
    return (a << 24) | (b << 16) | (c << 8) | d

def int_to_ip(n):
    return ".".join(str((n >> s) & 255) for s in (24, 16, 8, 0))

def mask(prefix):
    return (0xFFFFFFFF << (32 - prefix)) & 0xFFFFFFFF if prefix else 0

# правила сеть префикс протокол порт действие
def make_rule(ip, prefix, proto, port, action):
    return (ip & mask(prefix), prefix, proto, port, action)

def covers(a, b):
# правило a целиком покрывает адреса правила b (протокол и порт =)"
    return a[2] == b[2] and a[3] == b[3] and a[1] <= b[1] and (b[0] & mask(a[1])) == a[0]

def overlap(a, b):
# когда одна подсеть лежит в другой
    if a[2] != b[2] or a[3] != b[3]:
        return False
    p = min(a[1], b[1])
    return (a[0] & mask(p)) == (b[0] & mask(p))

# решение firewall первое подходящее правило а то deny 
def decide(rules, ip, proto, port):
    for net, pre, pr, po, act in rules:
        if pr == proto and po == port and (ip & mask(pre)) == net:
            return act
    return "deny"

# сама оптимзация
def remove_unreachable(rules):
# удаляем правила которые целиком под крышой 
    out, redundant, shadowed = [], 0, 0
    for r in rules:
        cover = next((q for q in out if covers(q, r)), None)
        if cover is None:
            out.append(r)
        elif cover[4] == r[4]:
            redundant += 1      # лишнее 
        else:
            shadowed += 1       # затенено
    return out, redundant, shadowed

def merge_pass(rules):
# если безопасно то cклеиваем два правила отличающихся одним битом по XOR
    for i in range(len(rules)):
        for j in range(i + 1, len(rules)):
            a, b = rules[i], rules[j]
            if a[1] != b[1] or a[1] == 0 or a[2:] != b[2:]:
                continue
            if (a[0] ^ b[0]) != (1 << (32 - a[1])):   # отличаются ли ровно одним битом???
                continue
            # между ними НЕ ДОЛЖНО быть правила с другим действием пересекающегося с b
            if any(m[4] != a[4] and overlap(m, b) for m in rules[i + 1:j]):
                continue
            new = make_rule(a[0], a[1] - 1, a[2], a[3], a[4])
            return rules[:i] + [new] + rules[i + 1:j] + rules[j + 1:], True
    return rules, False

def optimize(rules):
    rules, red, sh = remove_unreachable(rules)
    merges = 0
    while True:
        rules, ok = merge_pass(rules)
        if not ok:
            break
        merges += 1
        rules, r2, s2 = remove_unreachable(rules)
        red += r2; sh += s2
    return rules, red, sh, merges

# test data
def generate(seed=42):
    rnd = random.Random(seed)
    base = ip_to_int("10.0.0.0")
    rules = []
    for port in (22, 80, 443):   # разрешающие правила /24 есть повторы и соседи
        for _ in range(110):
            rules.append(make_rule(base | (rnd.randrange(256) << 8), 24, "TCP", port, "allow"))
    for _ in range(80):      # одиночные адреса внутри подсетей
        rules.append(make_rule(base | (rnd.randrange(256) << 8) | rnd.randrange(256), 32,
                               "TCP", rnd.choice((22, 80, 443)), "allow"))
    top = [make_rule(base | (rnd.randrange(256) << 8), 24, "TCP", 22, "deny") for _ in range(30)]
    rnd.shuffle(rules)
    return top + rules   # запреты вверху

if __name__ == "__main__":
    rules = generate()
    t0 = time.perf_counter()
    new, red, sh, merges = optimize(rules)
    opt_time = time.perf_counter() - t0

    rnd = random.Random(7)
    N = 100_000
    packets = [(ip_to_int("10.0.0.0") | rnd.randrange(256 * 256),
                "TCP", rnd.choice((22, 80, 443))) for _ in range(N)]

    t0 = time.perf_counter(); d_old = [decide(rules, *p) for p in packets]; t_old = time.perf_counter() - t0
    t0 = time.perf_counter(); d_new = [decide(new, *p) for p in packets];   t_new = time.perf_counter() - t0
    diff = sum(1 for x, y in zip(d_old, d_new) if x != y)

    print(f"Правил до: {len(rules)}, после: {len(new)}, меньше на {100*(len(rules)-len(new))/len(rules):.1f}%")
    print(f"Лишних (повторы): {red}, затенённых: {sh}, склеек: {merges}")
    print(f"Время {N} пакетов: исходный {t_old:.2f} с, сокращённый {t_new:.2f} с")
    print(f"Расхождений в решениях: {diff} из {N}")
    print(f"Разрешено в исходном: {d_old.count('allow')}, в сокращённом: {d_new.count('allow')}")
