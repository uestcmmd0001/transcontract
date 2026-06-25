FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

COPY requirements.txt ./requirements.txt
COPY .env ./.env

RUN pip install --no-cache-dir \
        -r requirements.txt \
        -i https://pypi.tuna.tsinghua.edu.cn/simple

COPY translator_app ./translator_app
COPY cli.py ./cli.py
COPY run_api.py ./run_api.py
COPY 炼铁与储运专业词汇_整理版.xlsx ./炼铁与储运专业词汇_整理版.xlsx

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "translator_app.api:app", "--host", "0.0.0.0", "--port", "8000"]
