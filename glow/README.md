# Glow

Glow управляет RGB-светодиодами. Для запуска нужен Linux и Python 3.10 или новее. Все команды ниже выполняются из папки `glow`.

## Запуск без платы

```bash
python main.py examples/single.glow
```

В терминале появятся состояния светодиода и время программы. Для этого примера получится 500 мс. Другие программы есть в [examples](examples/).

## Как написать программу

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

Сохрани программу в файле `.glow` и передай его путь в `main.py`.

## Запуск с платой

```bash
python main.py examples/single.glow --port /dev/ttyUSB0
```

Подставь порт своей платы. По умолчанию Glow отправляет восемь цветов на скорости 115200 бод. Если плата принимает другое число цветов, укажи его через `--device-leds`.

## Проверка с эмулятором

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
python main.py examples/single.glow --port "/tmp/glow-run-$UID"
```

В первом терминале будут четыре кадра и четыре ответа `OK`. Остановить эмулятор и `socat` можно через Ctrl+C. Если `pyserial` уже установлен, эмулятор можно запустить обычным `python`.

## Тесты

```bash
python -m unittest discover -s tests
```

Если установлен `coverage`, покрытие можно посмотреть так.

```bash
python -m coverage run --branch --source=interpreter,main -m unittest discover -s tests
python -m coverage report
```
