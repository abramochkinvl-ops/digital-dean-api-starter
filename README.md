# Цифровий деканат. Практичні роботи 1–8

Підсумкова версія 0.8.0. Локальний стенд на Python 3.14.3. Усі дані для демонстрацій синтетичні. Звіти до робіт №3 та №5–8 зі знімками результатів перевірок доступні у [Word і PDF](docs/reports/).

## Запуск у Windows

1. Виконайте `setup.cmd` у каталозі проєкту. Скрипт створює середовище, встановлює залежності й запускає перевірки. Для повторного тестування є `verify.cmd`.
2. Виконайте `run.cmd`. Він ініціалізує локальну базу, застосує міграції та запустить один процес на 127.0.0.1. Якщо змінну DEAN_JWT_SECRET_HEX не задано, створюється випадковий тимчасовий ключ на один запуск. Перезапуск із новим ключем робить старі токени недійсними.
3. В іншій консолі за потреби створіть синтетичний обліковий запис. Пароль вводиться приховано під час виконання.

```powershell
.venv/Scripts/python -m app.practice06.bootstrap create --name Demo --login demo_admin --email demo_admin@example.com --role admin
```

Схема доступна за адресою http://127.0.0.1:8000/docs. Не використовуйте реальні дані. Конфігурація одного процесу непридатна для публічного розгортання.

## Версії робіт

| Тег | Результат |
|---|---|
| practice-01 | Студенти, рік вступу, перевірка даних |
| practice-02 | Захищені примітки та категорії |
| [practice-03](https://github.com/abramochkinvl-ops/digital-dean-api-starter/tree/practice-03) · [PDF](docs/reports/practice-03.pdf) · [Word](docs/reports/practice-03.docx) | Асиметричне шифрування, фільтр payload_bytes, 130 вимірювань |
| practice-04 | Хешування цілих повідомлень і блоків |
| [practice-05](https://github.com/abramochkinvl-ops/digital-dean-api-starter/tree/practice-05) · [PDF](docs/reports/practice-05.pdf) · [Word](docs/reports/practice-05.docx) | SQLite, реєстрація, блокування та перевірка пароля |
| [practice-06](https://github.com/abramochkinvl-ops/digital-dean-api-starter/tree/practice-06) · [PDF](docs/reports/practice-06.pdf) · [Word](docs/reports/practice-06.docx) | JWT, ролі й перевірка власника оцінки |
| [practice-07](https://github.com/abramochkinvl-ops/digital-dean-api-starter/tree/practice-07) · [PDF](docs/reports/practice-07.pdf) · [Word](docs/reports/practice-07.docx) | Журнал подій та транзакційний аудит |
| [practice-08](https://github.com/abramochkinvl-ops/digital-dean-api-starter/tree/practice-08) · [PDF](docs/reports/practice-08.pdf) · [Word](docs/reports/practice-08.docx) | Ліміт входу, 429 та контрольований дослід |

Для запуску відкритих маршрутів обирайте відповідну ранню версію. Починаючи з №6 вони відключені. У підсумкових тестах tests/legacy05.py містить ізольовану копію реєстрації маршрутів попередньої версії. Тести №6–8 перевіряють захищений app.main. Історичні інструкції див. у docs/history-01-02.md. У №3 використано номер 1 із попереднього README.

## Докази

Виконайте `python -m pytest` у підготовленому середовищі. На стенді пройдено 604 тести. Попередження стосується залежності httpx у тестовому клієнті Starlette. Перевірки Postman для нових робіт вручну не запускалися. У postman є вісім колекцій. Результати вимірювань зберігаються в results. Файл results/verification.json містить тільки синтетичні витяги тестів. Дані №3 виміряні на bd3411c у гілці codex/practices до впорядкування версій. Команда `python -m benchmarks.asymmetric_benchmark` повторно запускає дослід та оновлює CSV і JSON.
