from datetime import date
import os
import mysql.connector
from mysql.connector import Error


BOARDER_STATUSES = ("Active", "Moved Out", "On leave")


class StorageError(Exception):
    pass


def connect_to_mysql():
    try:
        connection = mysql.connector.connect(
            host=os.getenv("MYSQL_HOST", "127.0.0.1"),
            port=int(os.getenv("MYSQL_PORT", "3306")),
            user=os.getenv("MYSQL_USER", "root"),
            password=os.getenv("MYSQL_PASSWORD", ""),
            database=os.getenv("MYSQL_DATABASE", "boarding_house_db"),
            connection_timeout=5,
        )
        if connection.is_connected():
            return connection
    except Error as error:
        raise RuntimeError(f"MySQL connection error: {error}") from error
    return None


def initialize():
    conn = connect_to_mysql()
    if conn is None:
        raise StorageError("Unable to connect to MySQL.")
    cur = conn.cursor()
    try:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS rooms (
                id INT AUTO_INCREMENT PRIMARY KEY,
                room_number VARCHAR(20) NOT NULL UNIQUE,
                capacity INT NOT NULL,
                monthly_rate DECIMAL(10, 2) NOT NULL
            )
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS boarders (
                id INT AUTO_INCREMENT PRIMARY KEY,
                name VARCHAR(100) NOT NULL,
                contact VARCHAR(30) NOT NULL,
                room_id INT NULL,
                move_in_date DATE NOT NULL,
                status ENUM('Active', 'Moved Out', 'On leave') DEFAULT 'Active',
                FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE SET NULL
            )
        """)
        cur.execute("""
            ALTER TABLE boarders
            MODIFY COLUMN status ENUM('Active', 'Moved Out', 'On leave') DEFAULT 'Active'
        """)
        cur.execute("""
            CREATE TABLE IF NOT EXISTS bills (
                id INT AUTO_INCREMENT PRIMARY KEY,
                boarder_id INT NOT NULL,
                billing_month VARCHAR(25) NOT NULL,
                rent_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                electric_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                water_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                extra_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                amount_paid DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
                status ENUM('Unpaid', 'Partial', 'Paid') DEFAULT 'Unpaid',
                FOREIGN KEY (boarder_id) REFERENCES boarders(id) ON DELETE CASCADE
            )
        """)
        conn.commit()
    finally:
        cur.close()
        conn.close()


def _num(val, label, allow_zero=True):
    try:
        n = float(val)
    except (TypeError, ValueError):
        raise StorageError(f"{label} must be a valid number.")
    if allow_zero and n < 0:
        raise StorageError(f"{label} cannot be negative.")
    if not allow_zero and n <= 0:
        raise StorageError(f"{label} must be greater than zero.")
    return round(n, 2)


def validate(entity, values, record=None):
    if entity == "rooms":
        room_number = (values.get("room_number") or "").strip()
        if not room_number:
            raise StorageError("Room number is required.")
        capacity = int(_num(values.get("capacity"), "Capacity", allow_zero=False))
        monthly_rate = _num(values.get("monthly_rate"), "Monthly rate", allow_zero=True)
        return {"room_number": room_number, "capacity": capacity, "monthly_rate": monthly_rate}

    if entity == "boarders":
        name = (values.get("name") or "").strip()
        contact = (values.get("contact") or "").strip()
        if not name:
            raise StorageError("Boarder name is required.")
        if not contact:
            raise StorageError("Contact number is required.")
        room_id = values.get("room_id")
        room_id = int(room_id) if room_id not in (None, "", "Unassigned") else None
        move_in = (values.get("move_in_date") or date.today().isoformat()).strip()
        status = values.get("status") or "Active"
        if status not in BOARDER_STATUSES:
            raise StorageError("Invalid boarder status.")
        return {
            "name": name,
            "contact": contact,
            "room_id": room_id,
            "move_in_date": move_in,
            "status": status,
        }

    if entity == "bills":
        boarder_id = values.get("boarder_id")
        if not boarder_id:
            raise StorageError("Please select a boarder.")
        boarder_id = int(boarder_id)
        billing_month = (values.get("billing_month") or "").strip()
        if not billing_month:
            raise StorageError("Billing month is required.")
        electric = _num(values.get("electric_fee"), "Electric fee")
        water = _num(values.get("water_fee"), "Water fee")
        extra = _num(values.get("extra_fee"), "Extra fee")
        paid = _num(values.get("amount_paid"), "Amount paid")

        conn = connect_to_mysql()
        cur = conn.cursor(dictionary=True)
        try:
            cur.execute("""
                SELECT COALESCE(r.monthly_rate, 0) AS rate
                FROM boarders b
                LEFT JOIN rooms r ON b.room_id = r.id
                WHERE b.id = %s
            """, (boarder_id,))
            row = cur.fetchone()
        finally:
            cur.close()
            conn.close()

        rent = float(row["rate"]) if row else 0.0
        if record and "rent_amount" in values and values["rent_amount"] is not None:
            rent = _num(values["rent_amount"], "Rent amount")

        total = round(rent + electric + water + extra, 2)
        status = "Paid" if paid >= total and total > 0 else ("Partial" if paid > 0 else "Unpaid")
        return {
            "boarder_id": boarder_id,
            "billing_month": billing_month,
            "rent_amount": rent,
            "electric_fee": electric,
            "water_fee": water,
            "extra_fee": extra,
            "total_amount": total,
            "amount_paid": paid,
            "status": status,
        }

    raise StorageError(f"Unknown entity: {entity}")


def snapshot():
    conn = connect_to_mysql()
    if conn is None:
        raise StorageError("Unable to connect to MySQL.")
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("""
            SELECT r.id, r.room_number, r.capacity, r.monthly_rate,
                   COUNT(b.id) AS occupied
            FROM rooms r
            LEFT JOIN boarders b ON r.id = b.room_id AND b.status = 'Active'
            GROUP BY r.id
            ORDER BY r.id
        """)
        rooms = []
        for r in cur.fetchall():
            cap = int(r["capacity"])
            occ = int(r["occupied"])
            rate = float(r["monthly_rate"])
            rooms.append({
                "id": r["id"],
                "room_number": r["room_number"],
                "capacity": cap,
                "occupied": occ,
                "availability": "Full" if occ >= cap else f"{cap - occ} open",
                "monthly_rate": rate,
                "rate_display": f"PHP {rate:,.2f}",
            })

        cur.execute("""
            SELECT b.id, b.name, b.contact, b.room_id, b.move_in_date, b.status,
                   r.room_number
            FROM boarders b
            LEFT JOIN rooms r ON b.room_id = r.id
            ORDER BY b.id
        """)
        boarders = []
        for b in cur.fetchall():
            room_label = f"Room {b['room_number']}" if b["room_number"] else None
            boarders.append({
                "id": b["id"],
                "name": b["name"],
                "contact": b["contact"],
                "room_id": b["room_id"],
                "room_label": room_label,
                "move_in_date": str(b["move_in_date"]),
                "status": b["status"],
            })

        cur.execute("""
            SELECT bl.id, bl.boarder_id, bl.billing_month, bl.rent_amount,
                   bl.electric_fee, bl.water_fee, bl.extra_fee,
                   bl.total_amount, bl.amount_paid, bl.status,
                   b.name AS boarder_name, r.room_number
            FROM bills bl
            JOIN boarders b ON bl.boarder_id = b.id
            LEFT JOIN rooms r ON b.room_id = r.id
            ORDER BY bl.id DESC
        """)
        bills = []
        for bl in cur.fetchall():
            total = float(bl["total_amount"])
            paid = float(bl["amount_paid"])
            bal = max(round(total - paid, 2), 0.0)
            bills.append({
                "id": bl["id"],
                "boarder_id": bl["boarder_id"],
                "boarder_name": bl["boarder_name"],
                "room_label": f"Room {bl['room_number']}" if bl["room_number"] else "—",
                "billing_month": bl["billing_month"],
                "rent_amount": float(bl["rent_amount"]),
                "electric_fee": float(bl["electric_fee"]),
                "water_fee": float(bl["water_fee"]),
                "extra_fee": float(bl["extra_fee"]),
                "total_amount": total,
                "amount_paid": paid,
                "balance_amount": bal,
                "total_display": f"PHP {total:,.2f}",
                "paid_display": f"PHP {paid:,.2f}",
                "balance_display": f"PHP {bal:,.2f}",
                "status": bl["status"],
            })

        return {"rooms": rooms, "boarders": boarders, "bills": bills}
    finally:
        cur.close()
        conn.close()


def save(entity, values, record_id=None):
    conn = connect_to_mysql()
    if conn is None:
        raise StorageError("Unable to connect to MySQL.")
    cur = conn.cursor()
    try:
        if entity == "rooms":
            if record_id is None:
                cur.execute(
                    "INSERT INTO rooms (room_number, capacity, monthly_rate) VALUES (%s, %s, %s)",
                    (values["room_number"], values["capacity"], values["monthly_rate"]),
                )
            else:
                cur.execute(
                    "UPDATE rooms SET room_number=%s, capacity=%s, monthly_rate=%s WHERE id=%s",
                    (values["room_number"], values["capacity"], values["monthly_rate"], record_id),
                )
        elif entity == "boarders":
            if record_id is None:
                cur.execute(
                    "INSERT INTO boarders (name, contact, room_id, move_in_date, status) VALUES (%s, %s, %s, %s, %s)",
                    (values["name"], values["contact"], values["room_id"], values["move_in_date"], values["status"]),
                )
            else:
                cur.execute(
                    "UPDATE boarders SET name=%s, contact=%s, room_id=%s, move_in_date=%s, status=%s WHERE id=%s",
                    (values["name"], values["contact"], values["room_id"], values["move_in_date"], values["status"], record_id),
                )
        elif entity == "bills":
            if record_id is None:
                cur.execute(
                    """INSERT INTO bills
                       (boarder_id, billing_month, rent_amount, electric_fee, water_fee, extra_fee, total_amount, amount_paid, status)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (values["boarder_id"], values["billing_month"], values["rent_amount"],
                     values["electric_fee"], values["water_fee"], values["extra_fee"],
                     values["total_amount"], values["amount_paid"], values["status"]),
                )
            else:
                cur.execute(
                    """UPDATE bills SET boarder_id=%s, billing_month=%s, rent_amount=%s,
                       electric_fee=%s, water_fee=%s, extra_fee=%s, total_amount=%s, amount_paid=%s, status=%s
                       WHERE id=%s""",
                    (values["boarder_id"], values["billing_month"], values["rent_amount"],
                     values["electric_fee"], values["water_fee"], values["extra_fee"],
                     values["total_amount"], values["amount_paid"], values["status"], record_id),
                )
        conn.commit()
    except Exception as exc:
        raise StorageError(str(exc)) from exc
    finally:
        cur.close()
        conn.close()


def record_payment(bill_id, payment_amount):
    amt = _num(payment_amount, "Payment amount", allow_zero=False)
    conn = connect_to_mysql()
    if conn is None:
        raise StorageError("Unable to connect to MySQL.")
    cur = conn.cursor(dictionary=True)
    try:
        cur.execute("SELECT total_amount, amount_paid FROM bills WHERE id = %s", (bill_id,))
        row = cur.fetchone()
        if not row:
            raise StorageError("Bill not found.")
        total = float(row["total_amount"])
        new_paid = round(float(row["amount_paid"]) + amt, 2)
        status = "Paid" if new_paid >= total else "Partial"
        cur.execute("UPDATE bills SET amount_paid=%s, status=%s WHERE id=%s", (new_paid, status, bill_id))
        conn.commit()
    finally:
        cur.close()
        conn.close()


def delete(entity, record_id):
    if entity not in ("rooms", "boarders", "bills"):
        raise StorageError("Invalid entity.")
    conn = connect_to_mysql()
    if conn is None:
        raise StorageError("Unable to connect to MySQL.")
    cur = conn.cursor()
    try:
        cur.execute(f"DELETE FROM {entity} WHERE id = %s", (record_id,))
        conn.commit()
    finally:
        cur.close()
        conn.close()