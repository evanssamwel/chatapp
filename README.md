# OnlineChat

A simple real-time chat application built with **FastAPI**, **WebSockets**, **PostgreSQL**, and vanilla **HTML/CSS/JS**.

## Getting Started

### 1. Create a virtual environment and install dependencies

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

### 3. Run the development server

```bash
uvicorn app.main:app --reload
```

Then open [http://127.0.0.1:8000](http://127.0.0.1:8000) in your browser.
