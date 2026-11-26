"""jadwal.py - penjadwalan giliran air: pembuatan otomatis, deteksi bentrok, lihat/ubah/batalkan."""
from datetime import datetime, timedelta

from koneksi import ambil, jalankan, jalankan_banyak
from util import (bersihkan, input_int, input_tanggal, input_waktu, jeda, judul,
                  konfirmasi, tampil_menu, tampil_tabel)

SELESAI = "j.tanggal_mulai + j.durasi_jam * INTERVAL '1 hour'"

SQL_JADWAL = f"""
SELECT j.id_jadwal AS id, s.nama_saluran AS saluran, p.id_petak AS petak,
       pt.nama AS petani, m.nama_musim AS musim,
       to_char(j.tanggal_mulai, 'YYYY-MM-DD HH24:MI') AS mulai,
       to_char({SELESAI}, 'YYYY-MM-DD HH24:MI') AS selesai,
       j.durasi_jam AS jam, j.status
FROM jadwal_giliran j
JOIN petak_sawah p  ON p.id_petak     = j.id_petak
JOIN pengguna pt    ON pt.id_pengguna = p.id_pengguna
JOIN saluran s      ON s.id_saluran   = p.id_saluran
JOIN musim_tanam m  ON m.id_musim     = j.id_musim
"""



def gabung_waktu(tanggal, waktu):
    """Menggabungkan tanggal dan jam menjadi datetime (menerima date/time maupun teks)."""
    if isinstance(tanggal, str):
        tanggal = datetime.strptime(tanggal, '%Y-%m-%d').date()
    elif isinstance(tanggal, datetime):
        tanggal = tanggal.date()
    if isinstance(waktu, str):
        waktu = datetime.strptime(waktu, '%H:%M').time()
    elif isinstance(waktu, datetime):
        waktu = waktu.time()
    return datetime.combine(tanggal, waktu)


def hitung_durasi(daftar_luas, total_jam):
    """Membagi total_jam ke tiap petak secara proporsional terhadap luasnya.

    durasi = (luas_petak / total_luas) x total_jam, dibulatkan ke bilangan bulat.
    Selisih akibat pembulatan ditambahkan ke petak terakhir.
    """
    if not daftar_luas or any(luas <= 0 for luas in daftar_luas):
        raise ValueError('Luas petak harus lebih dari 0.')
    if total_jam < len(daftar_luas):
        raise ValueError('Total jam harus minimal sebanyak jumlah petak.')

    total_luas = sum(daftar_luas)
    durasi = [int(luas / total_luas * total_jam + 0.5) for luas in daftar_luas]
    durasi[-1] += total_jam - sum(durasi)
    if any(d < 1 for d in durasi):
        raise ValueError('Total jam terlalu kecil, ada petak yang mendapat kurang dari 1 jam.')
    return durasi


def cek_bentrok(id_saluran, mulai, selesai, abaikan_id=None):
    """Mengembalikan jadwal aktif pada saluran yang sama yang waktunya tumpang tindih.

    Dua interval bentrok jika mulai_A < selesai_B dan mulai_B < selesai_A.
    """
    sql = f"""
        SELECT j.id_jadwal, j.id_petak, j.tanggal_mulai, {SELESAI} AS selesai
        FROM jadwal_giliran j
        JOIN petak_sawah p ON p.id_petak = j.id_petak
        WHERE p.id_saluran = %s AND j.status <> 'batal'
          AND j.tanggal_mulai < %s AND {SELESAI} > %s
    """
    params = [id_saluran, selesai, mulai]
    if abaikan_id is not None:
        sql += ' AND j.id_jadwal <> %s'
        params.append(abaikan_id)
    return ambil(sql + ' ORDER BY j.tanggal_mulai', params)


def tampil_jadwal(where='', params=None):
    kolom, baris = ambil(f'{SQL_JADWAL} {where} ORDER BY j.tanggal_mulai, j.id_jadwal', params)
    tampil_tabel(kolom, baris, '(belum ada jadwal)')


def tampil_saluran():
    kolom, baris = ambil('SELECT id_saluran AS id, nama_saluran, debit_air FROM saluran ORDER BY id_saluran')
    tampil_tabel(kolom, baris)


def tampil_musim():
    kolom, baris = ambil('SELECT id_musim AS id, nama_musim, tgl_mulai, tgl_selesai FROM musim_tanam ORDER BY id_musim')
    tampil_tabel(kolom, baris)


def buat_jadwal_otomatis():
    bersihkan()
    judul('BUAT JADWAL GILIRAN OTOMATIS')
    print('Saluran:')
    tampil_saluran()
    id_saluran = input_int('\nID saluran', minimal=1)
    _, petak = ambil('SELECT id_petak, luas_ha FROM petak_sawah WHERE id_saluran = %s ORDER BY id_petak',
                     (id_saluran,))
    if not petak:
        print('Saluran tidak ditemukan atau belum memiliki petak sawah.')
        return

    print('\nMusim tanam:')
    tampil_musim()
    id_musim = input_int('\nID musim tanam', minimal=1)
    _, ada = ambil('SELECT 1 FROM musim_tanam WHERE id_musim = %s', (id_musim,))
    if not ada:
        print('Musim tanam tidak ditemukan.')
        return

    total_jam = input_int('Total jam air untuk saluran ini', minimal=len(petak))
    mulai = gabung_waktu(input_tanggal('Tanggal mulai'), input_waktu('Jam mulai'))

    try:
        durasi = hitung_durasi([float(luas) for _, luas in petak], total_jam)
    except ValueError as err:
        print(f'Gagal: {err}')
        return

    daftar = []
    awal = mulai
    for (id_petak, _), jam in zip(petak, durasi):
        daftar.append((id_petak, id_musim, awal, jam))
        awal = awal + timedelta(hours=jam)

    _, bentrok = cek_bentrok(id_saluran, mulai, awal)
    if bentrok:
        print('\nJadwal bentrok dengan jadwal yang sudah ada:')
        for b in bentrok:
            print(f'  jadwal #{b[0]} petak {b[1]}: {b[2]:%Y-%m-%d %H:%M} s/d {b[3]:%Y-%m-%d %H:%M}')
        return

    print('\nRencana jadwal:')
    tampil_tabel(['Petak', 'Mulai', 'Durasi (jam)'],
                 [(d[0], f'{d[2]:%Y-%m-%d %H:%M}', d[3]) for d in daftar])
    if konfirmasi('Simpan jadwal ini'):
        jalankan_banyak('INSERT INTO jadwal_giliran (id_petak, id_musim, tanggal_mulai, durasi_jam) '
                        'VALUES (%s, %s, %s, %s)', daftar)
        print('Jadwal berhasil dibuat.')


def lihat_jadwal():
    opsi = [('1', 'Semua jadwal'), ('2', 'Per saluran'), ('3', 'Per pengguna (petani)')]
    pilihan = tampil_menu('LIHAT JADWAL', opsi)
    if pilihan == '1':
        tampil_jadwal()
    elif pilihan == '2':
        tampil_saluran()
        tampil_jadwal('WHERE s.id_saluran = %s', (input_int('ID saluran', minimal=1),))
    elif pilihan == '3':
        tampil_jadwal('WHERE pt.id_pengguna = %s', (input_int('ID pengguna (petani)', minimal=1),))
    elif pilihan != '0':
        print('Pilihan tidak valid.')


def jadwal_saya(id_pengguna):
    bersihkan()
    judul('JADWAL GILIRAN SAYA')
    tampil_jadwal('WHERE pt.id_pengguna = %s', (id_pengguna,))


def ubah_jadwal():
    bersihkan()
    judul('UBAH WAKTU JADWAL')
    tampil_jadwal("WHERE j.status <> 'batal'")
    id_jadwal = input_int('\nID jadwal (0 = batal)', minimal=0)
    if id_jadwal == 0:
        return
    _, baris = ambil('SELECT p.id_saluran, j.durasi_jam FROM jadwal_giliran j '
                     'JOIN petak_sawah p ON p.id_petak = j.id_petak WHERE j.id_jadwal = %s', (id_jadwal,))
    if not baris:
        print('Jadwal tidak ditemukan.')
        return
    id_saluran, durasi = baris[0]
    mulai = gabung_waktu(input_tanggal('Tanggal mulai baru'), input_waktu('Jam mulai baru'))
    _, bentrok = cek_bentrok(id_saluran, mulai, mulai + timedelta(hours=durasi), abaikan_id=id_jadwal)
    if bentrok:
        print('Waktu baru bentrok dengan jadwal lain, perubahan dibatalkan.')
        return
    if konfirmasi('Simpan perubahan'):
        jalankan('UPDATE jadwal_giliran SET tanggal_mulai = %s WHERE id_jadwal = %s', (mulai, id_jadwal))
        print('Jadwal berhasil diubah.')


def batalkan_jadwal():
    bersihkan()
    judul('BATALKAN JADWAL')
    tampil_jadwal("WHERE j.status <> 'batal'")
    id_jadwal = input_int('\nID jadwal (0 = batal)', minimal=0)
    if id_jadwal == 0:
        return
    if konfirmasi('Batalkan jadwal ini'):
        jumlah = jalankan("UPDATE jadwal_giliran SET status = 'batal' "
                          "WHERE id_jadwal = %s AND status <> 'batal'", (id_jadwal,))
        print('Jadwal dibatalkan.' if jumlah else 'ID tidak ditemukan atau sudah dibatalkan.')


def menu_jadwal():
    opsi = [('1', 'Buat jadwal otomatis'), ('2', 'Lihat jadwal'),
            ('3', 'Ubah jadwal'), ('4', 'Batalkan jadwal')]
    while True:
        pilihan = tampil_menu('PENJADWALAN GILIRAN AIR', opsi)
        if pilihan == '1':
            buat_jadwal_otomatis()
        elif pilihan == '2':
            lihat_jadwal()
        elif pilihan == '3':
            ubah_jadwal()
        elif pilihan == '4':
            batalkan_jadwal()
        elif pilihan == '0':
            return
        else:
            print('Pilihan tidak valid.')
        jeda()
        

def jadwal_hari_ini():
    """Tampilkan jadwal yang berlangsung atau dimulai hari ini."""
    hari_ini = datetime.now().date()
    besok = hari_ini + timedelta(days=1)
    tampil_jadwal(
        f"WHERE j.tanggal_mulai < %s AND {SELESAI} > %s",
        (besok, hari_ini),
    )


def jadwal_per_saluran():
    """Pilih saluran, lalu tampilkan jadwalnya."""
    tampil_saluran()
    id_saluran = input_int("ID saluran", minimal=1)
    tampil_jadwal(
        "WHERE s.id_saluran = %s",
        (id_saluran,),
    )


def update_status():
    """Ubah status sebuah jadwal."""
    tampil_jadwal()
    id_jadwal = input_int("ID jadwal", minimal=1)
    status_baru = input("Status baru: ").strip()

    if not status_baru:
        print("Status tidak boleh kosong.")
        return

    jumlah = jalankan(
        "UPDATE jadwal_giliran SET status = %s WHERE id_jadwal = %s",
        (status_baru, id_jadwal),
    )
    print("Status jadwal berhasil diubah." if jumlah else "ID jadwal tidak ditemukan.")