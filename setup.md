# Python Project Setup – Template

Deze instructies helpen je om een nieuw Python-project klaar te maken voor **linting, type checking, formatting en tests** met Python 3.12.

---

## 1️⃣ Maak een nieuwe virtualenv

```bash
python3.12 -m venv venv
source venv/bin/activate  # Linux / macOS
# .\venv\Scripts\activate  # Windows
```

---

## 2️⃣ Installeer runtime dependencies

Maak een `requirements.txt` aan voor je project-specifieke libraries, bijvoorbeeld:

```txt
requests>=2.31.0
beautifulsoup4>=4.12.2
python-dotenv>=1.1.0
```

Installeer ze:

```bash
pip install -r requirements.txt
```

> Let op: Black, Ruff en Mypy hoeven hier niet in, die komen via pre-commit.

---

## 3️⃣ Installeer pre-commit en pytest

```bash
pip install pre-commit pytest
```

---

## 4️⃣ Voeg configuratiebestanden toe

### pyproject.toml

* Voor Black, Ruff en Mypy

### .pre-commit-config.yaml

* Voor linting, formatting, type checking en tests
* Zie voorbeeld in centrale template (of kopieer vanaf je andere projecten)

> Tip: `.pre-commit-config.yaml` is hetzelfde voor alle nieuwe projecten.

---

## 5️⃣ Activeer pre-commit hooks

```bash
pre-commit install
pre-commit run --all-files  # controleer alles bij eerste setup
```

* Dit maakt geïsoleerde environments voor **Ruff, Black en Mypy**.
* Mypy gebruikt automatisch `types-requests` als dependency in pre-commit.

---

## 6️⃣ Test je project

* Zorg dat je testmap aanwezig is, bijvoorbeeld `tests/`
* Test draaien:

```bash
pytest tests
```

* Pre-commit hook kan dit ook doen als `local` hook is ingesteld.

---

## 7️⃣ Optioneel: Bitbucket / CI

* Gebruik de centrale **Bitbucket pipeline template**:

```yaml
image: python:3.12

definitions:
  caches:
    pip: ~/.cache/pip
    pre-commit: ~/.cache/pre-commit

pipelines:
  default:
    - step:
        name: Lint, Type & Test
        caches:
          - pip
          - pre-commit
        script:
          - pip install -r requirements.txt
          - pip install pre-commit pytest
          - pre-commit run --all-files
          - pytest tests
```

* Hiermee wordt alles automatisch gecontroleerd en getest in CI.

---

## ✅ Tips

1. Zet `.venv/` of `venv/` in `.gitignore`
2. Voeg `pyproject.toml` en `.pre-commit-config.yaml` toe aan je repo
3. Update `requirements.txt` per project
4. Voer `pre-commit run --all-files` bij de eerste commit om alles consistent te maken
