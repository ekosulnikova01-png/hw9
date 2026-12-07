import threading
import time
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError, DBAPIError

DB_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/demo"
engine = create_engine(DB_URL, future=True)

def setup_db():
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS seminar_tickets;"))
        conn.execute(text("""
            CREATE TABLE seminar_tickets (
                id INT PRIMARY KEY, 
                status TEXT, 
                version INT DEFAULT 0
            );
        """))
        conn.execute(text("INSERT INTO seminar_tickets (id, status, version) VALUES (1, 'free', 0);"))
    print("\n[Setup] База данных подготовлена. Билет 1 свободен.")

def book_ticket_pessimistic(ticket_id, user_name):
    print(f"[{user_name}] Пытается забронировать (пессимистично)...")
    try:
        with engine.begin() as conn:
            conn.execute(text("SET LOCAL lock_timeout = '2s';"))
            row = conn.execute(
                text("SELECT status, version FROM seminar_tickets WHERE id = :id FOR UPDATE"),
                {"id": ticket_id}
            ).fetchone()
            
            if not row: return
            status, version = row
            time.sleep(0.2) # Имитация работы
            
            if status != 'free':
                print(f"[{user_name}]  Уже занят! (статус: {status})")
                return
            conn.execute(
                text("UPDATE seminar_tickets SET status = :new_status, version = version + 1 WHERE id = :id"),
                {"new_status": f'booked_by_{user_name}', "id": ticket_id}
            )
            print(f"[{user_name}]  УСПЕХ! Билет забронирован.")
    except OperationalError as e:
        print(f"[{user_name}]  ОШИБКА: Таймаут блокировки или deadlock.")

def book_ticket_optimistic(ticket_id, user_name, max_retries=3):
    print(f"[{user_name}] Пытается забронировать (оптимистично)...")
    for attempt in range(max_retries):
        try:
            with engine.begin() as conn:
                row = conn.execute(
                    text("SELECT status, version FROM seminar_tickets WHERE id = :id"),
                    {"id": ticket_id}
                ).fetchone()
                
                if not row: return
                status, old_version = row
                time.sleep(0.2) # Имитация работы
                
                if status != 'free':
                    print(f"[{user_name}] Уже занят! (статус: {status})")
                    return
                
                res = conn.execute(
                    text("UPDATE seminar_tickets SET status = :new_status, version = version + 1 WHERE id = :id AND version = :old_version"),
                    {"new_status": f'booked_by_{user_name}', "id": ticket_id, "old_version": old_version}
                )
                
                if res.rowcount == 0:
                    print(f"[{user_name}] Конфликт версий (попытка {attempt+1}/{max_retries}). Повтор...")
                    time.sleep(0.1)
                    continue 
                else:
                    print(f"[{user_name}] УСПЕХ! Билет забронирован.")
                    return
        except DBAPIError:
            return
    print(f"[{user_name}] ИСЧЕРПАНЫ ПОПЫТКИ.")

def run_test(func, test_name):
    print(f"\n--- Тест: {test_name} ---")
    setup_db()
    threads = []
    for i in range(1, 6):
        t = threading.Thread(target=func, args=(1, f"User_{i}"))
        threads.append(t)
    for t in threads: t.start()
    for t in threads: t.join()
    
    with engine.connect() as conn:
        final = conn.execute(text("SELECT status, version FROM seminar_tickets WHERE id=1")).fetchone()
        print(f"--> ИТОГ: status='{final[0]}', version={final[1]}")

if __name__ == "__main__":
    run_test(book_ticket_optimistic, "Оптимистичное бронирование (5 потоков)")
    time.sleep(1)
    run_test(book_ticket_pessimistic, "Пессимистичное бронирование (5 потоков)")