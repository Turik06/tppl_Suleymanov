# Интерпретатор Pascal

## Запуск

Из каталога `pascal`:

```bash
python main.py path/to/program.pas
```

## Тесты

Из корня репозитория:

```bash
python -m unittest discover -s pascal/tests
```

## Покрытие

Из корня репозитория:

```bash
python -m coverage run --rcfile=pascal/.coveragerc -m unittest discover -s pascal/tests
python -m coverage combine --rcfile=pascal/.coveragerc
python -m coverage report --rcfile=pascal/.coveragerc -m
```
