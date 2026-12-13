# Лабораторная: уровни изоляции транзакций (ДЗ 4, пункт 3)

Скрипты на Python моделируют аномалии транзакций (dirty read, non-repeatable read, phantom read)
и показывают, как уровни изоляции их устраняют. Python работает с БД через JDBC при помощи
[JPype1](https://jpype.readthedocs.io/); Java-кода в проекте нет.

В сценариях H2 две отдельные JDBC-транзакции T1 и T2 (`DriverManager.getConnection`,
`setAutoCommit(false)`, явный `setTransactionIsolation`) работают в своих Python-потоках.
Порядок шагов задаётся `threading.Event` с ограниченными таймаутами, блокировки в H2
ограничены `LOCK_TIMEOUT` в JDBC URL. Для каждого сценария создаётся новая in-memory БД.
Сценарий проверяет реально прочитанные значения и итоговое закоммиченное состояние. При
любой ошибке или таймауте обе транзакции откатываются, соединения закрываются, а процесс
завершается с ненулевым кодом; ненулевой код будет и тогда, когда закрытие соединений после
сценария не уложилось в таймаут. При старте лаборатория проверяет версию загруженного H2 и
завершается с ошибкой, если она не начинается с `2.5.252`.

Каждый запуск пишет JSONL-журнал: одна строка на событие (`scenario`, `tx`, `step`, `sql`,
`value`, `isolation`, `t_ms` — монотонное время от начала сценария, `thread`). Первое событие
каждого сценария `engine` содержит фактическую версию H2. Если SQL-оператор транзакции падает,
в журнал пишется событие `<шаг> failed` с текстом ошибки. Визуализатор строит по журналу
шесть таймлайнов H2 и два таймлайна Derby.

## Почему H2

[H2](https://h2database.com) — SQL-база данных, написанная на Java (используется строго
версия 2.5.252, jar берётся из Maven Central и при сборке образа проверяется по `.sha1` из
Maven и по SHA-256, зафиксированному в `Dockerfile` (`H2_SHA256`)).
Она выбрана, потому что честно реализует READ UNCOMMITTED и позволяет показать dirty read.
В PostgreSQL этого сделать нельзя: там READ UNCOMMITTED работает как READ COMMITTED.

## Phantom read: H2 и Derby

На H2 2.5.252 повторный `SELECT COUNT(*)` в транзакции REPEATABLE READ после вставки и
коммита строки другой транзакцией возвращает то же число: **1 → 1** (закоммиченное значение
при этом уже 2). REPEATABLE READ в H2 построен на MVCC и читает из снимка, сделанного на всю
транзакцию, поэтому новые строки, закоммиченные другой транзакцией, не видны. Стандарт SQL
разрешает phantom read на REPEATABLE READ, но не требует его. Сценарий 5 не подделывает
результат: он проверяет наблюдаемое 1 → 1 и помечает итог как
`phantom not reproduced on H2 <версия>`, подставляя фактически загруженную версию. Фантом
при этом можно увидеть на READ COMMITTED (там тот же запрос даёт 1 → 2), но это не входит
в шесть сценариев H2.

Чтобы воспроизвести именно phantom read на REPEATABLE READ, добавлен
[`derby_phantoms.py`](isolation_lab/derby_phantoms.py) с Apache Derby 10.17.1.0.
Два отдельных JDBC-соединения выполняют перекрывающиеся транзакции T1 и T2;
вызовы идут последовательно в одном Python-потоке, поэтому порядок воспроизводим.
На REPEATABLE READ T2 вставляет и коммитит новую строку, а повторный запрос T1
видит **1 → 2**. На SERIALIZABLE блокировка диапазона не даёт T2 вставить строку:
через секунду Derby возвращает `40XL1`, T2 откатывается, T1 снова читает **1**.
После коммита T1 повторная вставка в новой транзакции T2 проходит, итоговый count — 2.
Индекс по `category` и блокировки строк заданы явно. Версия Derby и SHA-256 обоих
jar зафиксированы в Dockerfile; фактическая версия записывается в журнал.

Таким образом, пункты 1–4 задания показывают сценарии H2, пункты 5–6 — Derby.
Сценарии 5–6 H2 оставлены для сравнения поведения двух СУБД.

## Запуск

```bash
cd hw4/isolation_lab
docker build --build-arg PYTHON_VERSION=3.13 -t isolation-lab:3.13 .
docker build --build-arg PYTHON_VERSION=3.14 -t isolation-lab:3.14 .

docker run --rm -v "$PWD/logs:/lab/logs" isolation-lab:3.13 \
  python -m isolation_lab --journal logs/run1.jsonl

docker run --rm -v "$PWD/logs:/lab/logs" isolation-lab:3.13 \
  python -m isolation_lab.derby_phantoms --journal logs/derby1.jsonl

docker run --rm -v "$PWD/logs:/lab/logs" -v "$PWD/images:/lab/images" isolation-lab:3.13 \
  python -m isolation_lab.visualizer logs/run1.jsonl images

docker run --rm -v "$PWD/logs:/lab/logs" -v "$PWD/images:/lab/images" isolation-lab:3.13 \
  python -m isolation_lab.visualizer logs/derby1.jsonl images

docker run --rm isolation-lab:3.13 python -m unittest discover -s tests -t . -v
```

Юнит-тесты журнала и визуализатора запускаются и на хосте без Java
(`pip install -r requirements.txt && python -m unittest discover -s tests -t .`),
тесты с H2 и Derby при этом пропускаются.

Образ: `python:${PYTHON_VERSION}-slim` + JRE Eclipse Temurin 21 из `eclipse-temurin:21-jre`
(оба официальных образа мультиархитектурные: amd64 и arm64).

## Результаты

Журналы трёх запусков: [`logs/run1.jsonl`](logs/run1.jsonl), [`logs/run2.jsonl`](logs/run2.jsonl),
[`logs/run3.jsonl`](logs/run3.jsonl). Во всех трёх запусках значения одинаковые.
Журналы Derby: [`logs/derby1.jsonl`](logs/derby1.jsonl),
[`logs/derby2.jsonl`](logs/derby2.jsonl), [`logs/derby3.jsonl`](logs/derby3.jsonl).

| # | Сценарий | Уровень | Что делает T2 | Чтения T1 | Закоммичено в конце | Итог |
|---|----------|---------|---------------|-----------|---------------------|------|
| 1 | dirty read | READ UNCOMMITTED | `UPDATE 100→200`, затем `ROLLBACK` | 100 → **200** → 100 | 100 | dirty read есть |
| 2 | no dirty read | READ COMMITTED | `UPDATE 100→200`, затем `ROLLBACK` | 100 → 100 → 100 | 100 | dirty read нет |
| 3 | non-repeatable read | READ COMMITTED | `UPDATE 100→300`, `COMMIT` | 100 → **300** | 300 | non-repeatable read есть |
| 4 | no non-repeatable read | REPEATABLE READ | `UPDATE 100→300`, `COMMIT` | 100 → 100 | 300 | non-repeatable read нет |
| 5 | phantom read | REPEATABLE READ | `INSERT` строки, `COMMIT` | count 1 → 1 | 2 | phantom не воспроизводится на H2 2.5.252 |
| 6 | no phantom read | SERIALIZABLE | `INSERT` строки, `COMMIT` | count 1 → 1 | 2 | phantom нет |
| 7 | phantom read (Derby) | REPEATABLE READ | `INSERT` строки, `COMMIT` | count 1 → **2** | 2 | phantom есть |
| 8 | no phantom read (Derby) | SERIALIZABLE | вставка блокируется; повтор после коммита T1 | count 1 → 1 | 2 | phantom нет |

На SERIALIZABLE H2 2.5.252 не блокирует вставку T2 и не откатывает T1: T1 просто читает
из своего снимка.

### 1. Dirty read (READ UNCOMMITTED)
![01](images/01_dirty_read.png)

### 2. Нет dirty read (READ COMMITTED)
![02](images/02_no_dirty_read.png)

### 3. Non-repeatable read (READ COMMITTED)
![03](images/03_non_repeatable_read.png)

### 4. Нет non-repeatable read (REPEATABLE READ)
![04](images/04_no_non_repeatable_read.png)

### 5. Phantom read (REPEATABLE READ): не воспроизводится на H2 2.5.252
![05](images/05_phantom_read.png)

### 6. Нет phantom read (SERIALIZABLE)
![06](images/06_no_phantom_read.png)

### 7. Phantom read на Derby (REPEATABLE READ)
![07](images/07_derby_phantom.png)

### 8. Нет phantom read на Derby (SERIALIZABLE)
![08](images/08_derby_no_phantom.png)
