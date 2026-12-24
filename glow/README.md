# Glow

Glow управляет RGB-светодиодами. Нужны Linux и Python 3.10 или новее. Для симуляции и работы с Arduino достаточно стандартной библиотеки Python.

## 1. Скачай проект

```bash
git clone https://github.com/Turik06/tppl_Suleymanov.git
cd tppl_Suleymanov/glow
python3 --version
```

Если скачал ZIP с GitHub, распакуй его и открой терминал в папке `glow`, где лежит `main.py`. Остальные команды выполняй из этой папки.

## 2. Напиши программу и проверь её

Создай в папке `glow` файл `demo.glow` и запиши в него такой код.

```glow
leds 1;
set 0 color #FF0000;
set 0 brightness 50%;

repeat 3 {
    on 0;
    wait 500ms;
    off 0;
    wait 500ms;
}
```

Этот пример три раза мигает красным. Номера светодиодов начинаются с нуля. Вместо номера можно написать `all`. Время задаётся в `ms` или `s`, одна пауза может длиться до часа. После `}` у `repeat` точка с запятой не нужна. Комментарии начинаются с `//`.

Запусти файл в консоли.

```bash
python3 main.py demo.glow
```

В терминале появятся состояния светодиода. В конце будет `3000 ms`. Без порта Glow всегда запускает симуляцию. Можно явно указать `--simulate`. Другие программы есть в [examples](examples/).

## 3. Запуск на Arduino

Подключи плату с прошивкой из задания и найди её порт.

```bash
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```

Подставь свой порт в команду.

```bash
python3 main.py examples/single.glow --device /dev/ttyACM0 --baud 115200 --startup-wait 2
```

- `--device` или `--port` — порт платы.
- `--baud` — скорость из прошивки, по умолчанию 115200 бод.
- `--startup-wait` — ожидание запуска платы в секундах, по умолчанию 2. Если плата долго запускается, попробуй 3.
- `--device-leds` — число цветов в кадре, по умолчанию 8.

## Проверка с эмулятором без платы

Нужны `socat` и `uv`. Открой три терминала в папке `glow`.

**Терминал 1.** Запусти одну команду `socat`. Она создаст сразу два связанных порта. Оставь её работать в этом терминале.

```bash
socat -d -d -v "PTY,raw,echo=0,link=/tmp/glow-sim-$UID" "PTY,raw,echo=0,link=/tmp/glow-run-$UID"
```

**Терминал 2.** Запусти эмулятор на порту `/tmp/glow-sim-$UID`. `uv` сам загрузит `pyserial`.

```bash
uv run --no-project --with pyserial python -u materials/simulator.py "/tmp/glow-sim-$UID"
```

**Терминал 3.** Дождись `Send: READY` во втором терминале и запусти Glow на порту `/tmp/glow-run-$UID`.

```bash
python3 main.py examples/single.glow --device "/tmp/glow-run-$UID" --baud 115200 --startup-wait 2
```

В первом терминале будут четыре кадра и четыре ответа `OK`. Остановить эмулятор и `socat` можно через Ctrl+C.

## Тесты

```bash
python3 -m unittest discover -s tests
```

Если установлен `coverage`, покрытие можно посмотреть так.

```bash
python3 -m coverage run --branch --source=interpreter,main -m unittest discover -s tests
python3 -m coverage report
```
