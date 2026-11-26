"""koneksi.py - koneksi dan fungsi bantu akses database PostgreSQL."""
from contextlib import closing

import psycopg2

DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'dbname': 'projekan algo x basda',
    'user': 'postgres',
    'password': '04020505', 
}

def koneksi():
    """Membuat koneksi baru ke database."""
    return psycopg2.connect(**DB_CONFIG)


def ambil(sql, params=None):
    """Menjalankan SELECT. Mengembalikan (daftar_kolom, daftar_baris)."""
    with closing(koneksi()) as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        kolom = [d[0] for d in cur.description]
        return kolom, cur.fetchall()


def jalankan(sql, params=None):
    """Menjalankan INSERT/UPDATE/DELETE. Mengembalikan jumlah baris terpengaruh."""
    conn = koneksi()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            jumlah = cur.rowcount
        conn.commit()
        return jumlah
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def jalankan_banyak(sql, daftar_params):
    """Menjalankan satu perintah untuk banyak data dalam satu transaksi."""
    conn = koneksi()
    try:
        with conn.cursor() as cur:
            cur.executemany(sql, daftar_params)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def id_kosong(tabel, pk, jumlah=1):
    """Mengembalikan `jumlah` ID terkecil yang belum dipakai (mengisi celah dulu)."""
    _, baris = ambil(
        f"SELECT g FROM generate_series(1, (SELECT COALESCE(MAX({pk}), 0) + %s FROM {tabel})) g "
        f"WHERE NOT EXISTS (SELECT 1 FROM {tabel} WHERE {pk} = g) ORDER BY g LIMIT %s",
        (jumlah, jumlah))
    return [r[0] for r in baris]


def sinkron_sequence(tabel, pk):
    """Set ulang sequence supaya ID otomatis berikutnya = MAX + 1 (atau 1 jika tabel kosong)."""
    ambil(f"SELECT setval(pg_get_serial_sequence('{tabel}', '{pk}'), "
          f"COALESCE((SELECT MAX({pk}) FROM {tabel}), 0) + 1, false)")