"""
Simulate user conversations to test every intent of the RAG pipeline.

- Logs in as a user through the real API (backend must be running on port 8000)
- Sends 2 Indonesian questions per intent, each in its own chat session
  (so they are saved in the database and visible in that user's chat history)
- Reads the parsed intent from intent_debug.log and checks it against the expected intent
- Writes a report: simulation_report_<timestamp>.md and .csv

Usage (backend folder, venv active, backend running):
  python simulate_chats.py --username user1 --password user1
"""
import argparse
import ast
import csv
import os
import sys
import time
from datetime import datetime

import requests

API = "http://localhost:8000"
HERE = os.path.dirname(os.path.abspath(__file__))
INTENT_LOG = os.path.join(HERE, "intent_debug.log")

TEST_CASES = [
    ("count", "Berapa jumlah gempa di Aceh pada tahun 2023?"),
    ("count", "Provinsi mana yang paling sering mengalami gempa?"),
    ("average", "Berapa rata-rata magnitudo gempa di Sulawesi Tengah tahun 2022?"),
    ("average", "Berapa rata-rata kedalaman gempa di Papua?"),
    ("max", "Di mana gempa terbesar yang pernah tercatat di Indonesia?"),
    ("max", "Berapa kedalaman gempa paling dalam di Maluku?"),
    ("min", "Berapa magnitudo gempa terkecil di Jawa Timur tahun 2024?"),
    ("min", "Berapa kedalaman gempa paling dangkal di Bali?"),
    ("list", "Sebutkan 5 gempa terbesar di Sumatera Barat"),
    ("list", "Tampilkan 3 gempa terbaru di Nusa Tenggara Timur"),
    ("trend", "Bagaimana tren jumlah gempa per tahun di Jawa Barat dalam 10 tahun terakhir?"),
    ("trend", "Bagaimana frekuensi gempa per bulan di Indonesia tahun 2024?"),
    ("general", "Beri tahu aku tentang gempa di Papua Barat"),
    ("general", "Bagaimana kondisi gempa di Sulawesi Utara?"),
    ("knowledge", "Apa itu gempa megathrust?"),
    ("knowledge", "Apa yang harus dilakukan saat terjadi gempa?"),
]


def log_size() -> int:
    return os.path.getsize(INTENT_LOG) if os.path.exists(INTENT_LOG) else 0


def parsed_intent_since(offset: int) -> dict | None:
    """Return the last PARSED intent written to intent_debug.log after `offset` bytes."""
    if not os.path.exists(INTENT_LOG):
        return None
    with open(INTENT_LOG, "rb") as f:
        f.seek(offset)
        new = f.read().decode("utf-8", errors="replace")
    parsed = [l[len("PARSED: "):] for l in new.splitlines() if l.startswith("PARSED: ")]
    if not parsed:
        return None
    try:
        return ast.literal_eval(parsed[-1])
    except Exception:
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--username", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--delay", type=float, default=3.0, help="seconds between questions (Groq rate limit)")
    args = ap.parse_args()

    r = requests.post(f"{API}/auth/login", json={"username": args.username, "password": args.password}, timeout=15)
    if r.status_code != 200:
        sys.exit(f"[ERROR] Login failed ({r.status_code}): {r.text}")
    user = r.json()
    print(f"[LOGIN] {user['username']} (role={user['role']})\n")

    results = []
    for i, (expected, question) in enumerate(TEST_CASES, 1):
        offset = log_size()
        t0 = time.time()
        row = {"no": i, "expected_intent": expected, "question": question}
        try:
            resp = requests.post(f"{API}/chat", json={"query": question, "user_id": user["user_id"]}, timeout=300)
            resp.raise_for_status()
            d = resp.json()
            intent = parsed_intent_since(offset)
            got = intent.get("intent") if intent else "(fallback/unknown)"
            row.update(
                actual_intent=got,
                match="OK" if got == expected else "MISMATCH",
                filters=(intent or {}).get("filters"),
                group_by=(intent or {}).get("group_by"),
                sql=d.get("sql_query"),
                data_count=d.get("data_count"),
                validated=d.get("validated"),
                answer=d.get("answer", ""),
                session_id=d.get("session_id"),
            )
        except Exception as e:
            row.update(actual_intent="ERROR", match="ERROR", answer=str(e))
        row["seconds"] = round(time.time() - t0, 1)
        results.append(row)
        print(f"[{i:2d}/{len(TEST_CASES)}] {row['match']:8s} expected={expected:9s} got={row['actual_intent']:10s} "
              f"{row['seconds']:5.1f}s  {question}", flush=True)
        time.sleep(args.delay)

    ok = sum(r["match"] == "OK" for r in results)
    print(f"\n[RESULT] {ok}/{len(results)} intents matched")

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(HERE, f"simulation_results_{stamp}.csv")
    md_path = os.path.join(HERE, f"simulation_report_{stamp}.md")
    cols = ["no", "expected_intent", "actual_intent", "match", "question", "filters", "group_by",
            "sql", "data_count", "validated", "seconds", "session_id", "answer"]
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(results)

    with open(md_path, "w", encoding="utf-8") as f:
        f.write(f"# Simulasi Tanya-Jawab per Intent\n\n")
        f.write(f"- User: `{user['username']}`\n- Waktu: {datetime.now():%Y-%m-%d %H:%M}\n")
        f.write(f"- Intent cocok: **{ok}/{len(results)}**\n\n")
        f.write("| No | Intent diharapkan | Intent hasil | Status | Pertanyaan | Waktu (s) |\n|---|---|---|---|---|---|\n")
        for r in results:
            f.write(f"| {r['no']} | {r['expected_intent']} | {r['actual_intent']} | {r['match']} | {r['question']} | {r['seconds']} |\n")
        for r in results:
            f.write(f"\n---\n\n## {r['no']}. [{r['expected_intent']}] {r['question']}\n\n")
            f.write(f"- Intent hasil: `{r['actual_intent']}` ({r['match']})\n")
            if r.get("filters") is not None:
                f.write(f"- Filter: `{r['filters']}` | group_by: `{r.get('group_by')}`\n")
            if r.get("sql"):
                f.write(f"- SQL: `{r['sql']}`\n- Baris data: {r.get('data_count')} | Tervalidasi: {r.get('validated')}\n")
            f.write(f"\n**Jawaban:**\n\n{r.get('answer', '')}\n")
    print(f"[SAVED] {md_path}\n[SAVED] {csv_path}")


if __name__ == "__main__":
    main()
