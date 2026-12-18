# Glow

Glow управляет RGB-светодиодами. Нужен ноутбук с Linux и Python 3.10 или новее.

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

В терминале появятся состояния светодиода. В конце будет `3000 ms`. Другие программы есть в [examples](examples/).

## 3. Подключи плату по USB

Подключи плату к этому же ноутбуку USB-кабелем с передачей данных. На плате должна быть прошивка из задания. Чтобы найти порт, выполни команду до подключения и ещё раз после.

```bash
ls /dev/ttyACM* /dev/ttyUSB* 2>/dev/null
```

Если появился `/dev/ttyACM0`, запусти свою программу так.

```bash
python3 main.py demo.glow --port /dev/ttyACM0
```

Подставь порт своей платы. Первый светодиод должен мигнуть красным три раза. По умолчанию Glow отправляет восемь цветов на скорости 115200 бод. Если плата принимает другое число цветов, укажи его через `--device-leds`.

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
python3 main.py examples/single.glow --port "/tmp/glow-run-$UID"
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
